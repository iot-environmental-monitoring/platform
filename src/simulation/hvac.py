# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import json
import threading
import time
from datetime import datetime, timezone
import paho.mqtt.client as mqtt
from influx_client import load_settings

COST_PER_MINUTE_EUR = 0.01


class HVACController:
    def __init__(self, client: mqtt.Client, group_id: str, building: str, rooms: list[str]):
        self.client = client
        self.group_id = group_id
        self.building = building
        self.rooms = rooms
        self.lock = threading.Lock()

        self.state = {
            room: {
                "mode": "off",  # off | heat | cool | ventilation
                "temperature_c": 21.0,
                "humidity_pct": 48.0,
                "co2_ppm": 450.0,
                "voc_ppb": 120.0,
                "active_seconds": 0.0,
                "cost_eur": 0.0,
                "last_reason": "Sistema inicializado em espera",
            }
            for room in rooms
        }

    def handle_command(self, room: str, payload: dict):
        if room not in self.state:
            self.state[room] = {
                "mode": "off",
                "temperature_c": 21.0,
                "humidity_pct": 48.0,
                "co2_ppm": 450.0,
                "voc_ppb": 120.0,
                "active_seconds": 0.0,
                "cost_eur": 0.0,
                "last_reason": "",
            }

        action = str(payload.get("action", "off")).lower()
        reason = payload.get("reason", "Sem motivo especificado")
        metrics = payload.get("trigger_metrics", {})

        with self.lock:
            # Sincroniza leituras reais recebidas do sensor quando disponíveis
            if "temperature_c" in metrics:
                self.state[room]["temperature_c"] = float(metrics["temperature_c"])
            if "humidity_pct" in metrics:
                self.state[room]["humidity_pct"] = float(metrics["humidity_pct"])
            if "co2_ppm" in metrics:
                self.state[room]["co2_ppm"] = float(metrics["co2_ppm"])
            if "voc_ppb" in metrics:
                self.state[room]["voc_ppb"] = float(metrics["voc_ppb"])

            prev_mode = self.state[room]["mode"]
            self.state[room]["mode"] = action
            self.state[room]["last_reason"] = reason

        now = datetime.now().strftime("%H:%M:%S")
        print(f"\n[{now}] 🎛️ ORDEM HVAC -> Sala: {room} | Ação: {action.upper()} (anterior: {prev_mode.upper()})")
        print(f"   Motivo: {reason}")
        if metrics:
            print(
                f"   Variáveis gatilho: T={metrics.get('temperature_c')}°C | "
                f"H={metrics.get('humidity_pct')}% | CO2={metrics.get('co2_ppm')}ppm | VOC={metrics.get('voc_ppb')}ppb"
            )
        self._publish_status(room)

    def step_10s(self):
        with self.lock:
            for room, st in self.state.items():
                mode = st["mode"]
                if mode == "off":
                    continue

                # Regra 6.1.1: 0.01 € por minuto => 0.01 / 6 € por cada ciclo de 10s
                st["active_seconds"] += 10.0
                st["cost_eur"] = round((st["active_seconds"] / 60.0) * COST_PER_MINUTE_EUR, 4)

                if mode == "heat":
                    st["temperature_c"] = round(st["temperature_c"] + 1.0, 2)
                    st["humidity_pct"] = round(max(10.0, st["humidity_pct"] - 1.0), 2)
                elif mode == "cool":
                    st["temperature_c"] = round(st["temperature_c"] - 1.0, 2)
                    st["humidity_pct"] = round(max(10.0, st["humidity_pct"] - 1.0), 2)
                elif mode == "ventilation":
                    # Repõe CO2 (400-600 ppm), VOC (<150 ppb) e humidade (40-55%) para valores normais
                    if st["co2_ppm"] > 500.0:
                        st["co2_ppm"] = round(max(450.0, st["co2_ppm"] - 120.0), 1)
                    if st["voc_ppb"] > 130.0:
                        st["voc_ppb"] = round(max(100.0, st["voc_ppb"] - 25.0), 1)
                    if st["humidity_pct"] > 55.0:
                        st["humidity_pct"] = round(max(48.0, st["humidity_pct"] - 2.0), 2)
                    elif st["humidity_pct"] < 40.0:
                        st["humidity_pct"] = round(min(48.0, st["humidity_pct"] + 2.0), 2)

                print(
                    f"⚙️ [HVAC {room} | {mode.upper()}] T={st['temperature_c']}°C | H={st['humidity_pct']}% | "
                    f"CO2={st['co2_ppm']}ppm | VOC={st['voc_ppb']}ppb | Custo={st['cost_eur']:.4f}€"
                )
                self._publish_status(room)

    def _publish_status(self, room: str):
        st = self.state[room]
        status_topic = f"{self.group_id}/{self.building}/{room}/hvac_status"
        msg = {
            "room": room,
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "hvac_mode": st["mode"],
            "is_active": 0 if st["mode"] == "off" else 1,
            "simulated_temp_c": st["temperature_c"],
            "simulated_humidity_pct": st["humidity_pct"],
            "simulated_co2_ppm": st["co2_ppm"],
            "simulated_voc_ppb": st["voc_ppb"],
            "active_minutes": round(st["active_seconds"] / 60.0, 2),
            "cost_eur": st["cost_eur"],
            "reason": st["last_reason"],
        }
        self.client.publish(status_topic, json.dumps(msg), qos=1)


def main():
    settings = load_settings()
    mqtt_cfg = settings["mqtt"]
    rooms = settings.get("simulation", {}).get("rooms", ["classroomA", "classroomB", "lab1"])
    group_id = settings["group_id"]
    building = settings["building"]

    cmd_topic = f"{group_id}/{building}/+/hvac"
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="dei-iot-hvac")
    controller = HVACController(client, group_id, building, rooms)

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code == 0:
            print(f"✅ Módulo HVAC ligado ao broker {mqtt_cfg['broker']}:{mqtt_cfg['port']}")
            c.subscribe(cmd_topic)
            print(f"📡 A aguardar comandos em: {cmd_topic}")
        else:
            print(f"❌ Erro MQTT no HVAC: {reason_code}")

    def on_message(c, userdata, msg):
        try:
            parts = msg.topic.split("/")
            room = parts[2]
            payload = json.loads(msg.payload.decode("utf-8"))
            controller.handle_command(room, payload)
        except Exception as e:
            print(f"⚠️ Erro ao processar comando HVAC: {e}")

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(mqtt_cfg["broker"], mqtt_cfg["port"], mqtt_cfg.get("keepalive", 60))
    client.loop_start()

    try:
        while True:
            time.sleep(10)
            controller.step_10s()
    except KeyboardInterrupt:
        print("\n🛑 Módulo HVAC terminado.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()