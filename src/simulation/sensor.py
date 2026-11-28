# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import argparse
import json
import math
import random
import time
from datetime import datetime, timezone
import paho.mqtt.client as mqtt
from influx_client import load_settings


class RoomSimulator:
    def __init__(self, room: str, device_id: str, interval: float):
        self.room = room
        self.device_id = device_id
        self.interval = interval

        self.occupancy = 0
        self.occupancy_ticks_left = random.randint(4, 10)
        self.co2_current = random.uniform(420.0, 500.0)
        self.humidity_current = random.uniform(42.0, 52.0)
        self.voc_current = random.uniform(80.0, 150.0)
        self.step = 0

    def _update_occupancy(self):
        self.occupancy_ticks_left -= 1
        if self.occupancy_ticks_left <= 0:
            self.occupancy = 1 - self.occupancy
            # Mantém o estado de ocupação durante um período mínimo perceptível
            self.occupancy_ticks_left = random.randint(6, 15)

    def _daily_base_temperature(self) -> float:
        # Ciclo contínuo entre ~16°C e ~27°C dentro da faixa permitida [5°C, 40°C]
        phase = (self.step * self.interval) / 180.0
        base = 21.5 + 5.5 * math.sin(phase)
        return max(5.0, min(40.0, base))

    def next_reading(self) -> dict:
        self.step += 1
        self._update_occupancy()

        # Evolução contínua de CO2, humidade e VOC conforme ocupação
        target_co2 = 430.0 + (600.0 * self.occupancy)
        self.co2_current += (target_co2 - self.co2_current) * 0.25 + random.uniform(-15.0, 15.0)

        target_humidity = 45.0 + (8.0 * self.occupancy)
        self.humidity_current += (target_humidity - self.humidity_current) * 0.2 + random.uniform(-0.6, 0.6)

        target_voc = 110.0 + (90.0 * self.occupancy)
        self.voc_current += (target_voc - self.voc_current) * 0.2 + random.uniform(-12.0, 12.0)

        # Temperatura base + efeito de ocupação/CO2 + ruído
        co2_effect = max(0.0, (self.co2_current - 430.0) / 300.0)
        temperature = self._daily_base_temperature() + co2_effect + random.uniform(-0.25, 0.25)

        # Luminosidade com 2 patamares (ocupado vs desocupado) + ruído
        light_base = 450.0 if self.occupancy == 1 else 60.0
        light = max(0.0, light_base + random.uniform(-20.0, 20.0))

        # Anomalias artificiais ocasionais (~5% de probabilidade)
        anomaly = None
        if random.random() < 0.05:
            if random.random() < 0.5:
                temperature += random.uniform(6.0, 10.0)
                anomaly = "TEMP_SPIKE"
            else:
                self.co2_current += random.uniform(700.0, 1100.0)
                anomaly = "CO2_SPIKE"

        payload = {
            "device_id": self.device_id,
            "room": self.room,
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "temperature_c": round(max(5.0, min(40.0, temperature)), 2),
            "humidity_pct": round(max(10.0, min(95.0, self.humidity_current)), 2),
            "co2_ppm": round(max(380.0, self.co2_current), 1),
            "light_lux": round(light, 1),
            "voc_ppb": round(max(10.0, self.voc_current), 1),
            "occupancy_simulated": self.occupancy,
        }
        return payload, anomaly


def main():
    settings = load_settings()
    sim_cfg = settings.get("simulation", {})
    mqtt_cfg = settings["mqtt"]

    parser = argparse.ArgumentParser(description="Simulador de sensores ambientais IoT")
    parser.add_argument("--room", type=str, default="classroomA", help="Nome da sala (ex: classroomA)")
    parser.add_argument("--device", type=str, default=None, help="ID do dispositivo")
    parser.add_argument("--interval", "-t", type=float, default=sim_cfg.get("interval_seconds", 5), help="Intervalo t em segundos")
    args = parser.parse_args()

    device_id = args.device or f"{args.room}-Device01"
    topic = f"{settings['group_id']}/{settings['building']}/{args.room}"

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{device_id}-{random.randint(100,999)}")
    client.connect(mqtt_cfg["broker"], mqtt_cfg["port"], mqtt_cfg.get("keepalive", 60))
    client.loop_start()

    simulator = RoomSimulator(room=args.room, device_id=device_id, interval=args.interval)
    print(f"🚀 [{device_id}] A publicar em '{topic}' a cada {args.interval}s...")

    try:
        while True:
            payload, anomaly = simulator.next_reading()
            msg = json.dumps(payload)
            result = client.publish(topic, msg, qos=1)
            result.wait_for_publish()

            tag = f" ⚠️ ANOMALIA ({anomaly})" if anomaly else ""
            print(
                f"📤 [{args.room}] T={payload['temperature_c']}°C | H={payload['humidity_pct']}% | "
                f"CO2={payload['co2_ppm']}ppm | Lux={payload['light_lux']} | VOC={payload['voc_ppb']}ppb | "
                f"Occ={payload['occupancy_simulated']}{tag}"
            )
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print(f"\n🛑 Simulador {device_id} terminado.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()