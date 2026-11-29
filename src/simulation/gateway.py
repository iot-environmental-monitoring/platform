# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import json
from datetime import datetime, timezone
import paho.mqtt.client as mqtt
from influxdb_client import Point
from influxdb_client.client.write_api import SYNCHRONOUS
from influx_client import get_influx_client, load_settings

REQUIRED_FIELDS = {
    "device_id",
    "room",
    "temperature_c",
    "humidity_pct",
    "co2_ppm",
    "light_lux",
    "voc_ppb",
    "occupancy_simulated",
}

# Limiares de conforto / operação normal (com histerese para desligar)
THRESHOLDS = {
    "temp_min_on": 18.0,
    "temp_min_off": 20.5,
    "temp_max_on": 25.5,
    "temp_max_off": 23.0,
    "co2_max_on": 950.0,
    "co2_max_off": 650.0,
    "voc_max_on": 350.0,
    "voc_max_off": 200.0,
    "humidity_max_on": 70.0,
    "humidity_max_off": 58.0,
}


def clean_and_validate(data: dict) -> dict | None:
    if not REQUIRED_FIELDS.issubset(data.keys()):
        return None
    if any(data[k] is None for k in REQUIRED_FIELDS):
        return None

    try:
        cleaned = {
            "device_id": str(data["device_id"]).strip(),
            "room": str(data["room"]).strip(),
            "temperature_c": float(data["temperature_c"]),
            "humidity_pct": float(data["humidity_pct"]),
            "co2_ppm": float(data["co2_ppm"]),
            "light_lux": float(data["light_lux"]),
            "voc_ppb": float(data["voc_ppb"]),
            "occupancy_simulated": int(data["occupancy_simulated"]),
        }
    except (ValueError, TypeError):
        return None

    # Rejeita leituras fora dos limites físicos plausíveis dos sensores
    if not (-10.0 <= cleaned["temperature_c"] <= 60.0):
        return None
    if not (0.0 <= cleaned["humidity_pct"] <= 100.0):
        return None
    if cleaned["co2_ppm"] < 300.0 or cleaned["light_lux"] < 0.0 or cleaned["voc_ppb"] < 0.0:
        return None

    # Marca flag de anomalia para facilitar alertas e análise
    is_anomaly = int(
        cleaned["temperature_c"] > 29.0
        or cleaned["temperature_c"] < 12.0
        or cleaned["co2_ppm"] > 1300.0
        or cleaned["voc_ppb"] > 500.0
    )
    cleaned["is_anomaly"] = is_anomaly
    return cleaned


def decide_hvac_action(room: str, m: dict, current_mode: str) -> tuple[str, str]:
    t = m["temperature_c"]
    h = m["humidity_pct"]
    co2 = m["co2_ppm"]
    voc = m["voc_ppb"]

    # Prioridade 1: Qualidade do ar crítica (CO2 ou VOC elevados)
    if co2 > THRESHOLDS["co2_max_on"] or voc > THRESHOLDS["voc_max_on"]:
        return "ventilation", f"Qualidade do ar degradada (CO2={co2}ppm, VOC={voc}ppb)"

    # Prioridade 2: Temperatura fora da banda de conforto
    if t < THRESHOLDS["temp_min_on"]:
        return "heat", f"Temperatura baixa ({t}°C < {THRESHOLDS['temp_min_on']}°C)"
    if t > THRESHOLDS["temp_max_on"]:
        return "cool", f"Temperatura elevada ({t}°C > {THRESHOLDS['temp_max_on']}°C)"

    # Prioridade 3: Humidade excessiva
    if h > THRESHOLDS["humidity_max_on"]:
        return "ventilation", f"Humidade elevada ({h}% > {THRESHOLDS['humidity_max_on']}%)"

    # Histerese: manter modo atual até atingir alvo seguro antes de desligar
    if current_mode == "heat" and t < THRESHOLDS["temp_min_off"]:
        return "heat", f"Aquecimento em curso até {THRESHOLDS['temp_min_off']}°C (atual: {t}°C)"
    if current_mode == "cool" and t > THRESHOLDS["temp_max_off"]:
        return "cool", f"Arrefecimento em curso até {THRESHOLDS['temp_max_off']}°C (atual: {t}°C)"
    if current_mode == "ventilation" and (
        co2 > THRESHOLDS["co2_max_off"]
        or voc > THRESHOLDS["voc_max_off"]
        or h > THRESHOLDS["humidity_max_off"]
    ):
        return "ventilation", f"Ventilação em curso até normalizar ar (CO2={co2}ppm, H={h}%)"

    return "off", f"Condições normais (T={t}°C, H={h}%, CO2={co2}ppm)"


def main():
    settings = load_settings()
    mqtt_cfg = settings["mqtt"]
    influx_cfg = settings["influxdb"]
    group_id = settings["group_id"]
    building = settings["building"]

    sensor_topic = f"{group_id}/{building}/+"
    hvac_status_topic = f"{group_id}/{building}/+/hvac_status"

    influx = get_influx_client()
    write_api = influx.write_api(write_options=SYNCHRONOUS)
    bucket = influx_cfg["bucket"]
    org = influx_cfg["org"]

    room_hvac_modes: dict[str, str] = {}

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            print(f"✅ Gateway completo ligado ao broker MQTT ({mqtt_cfg['broker']})")
            client.subscribe([(sensor_topic, 1), (hvac_status_topic, 1)])
            print(f"📡 Subscrito a '{sensor_topic}' e '{hvac_status_topic}'")
        else:
            print(f"❌ Erro de ligação MQTT: {reason_code}")

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except json.JSONDecodeError:
            print(f"⚠️ JSON inválido em {msg.topic}")
            return

        # 1. Mensagens de estado/custo vindas do módulo HVAC
        if msg.topic.endswith("/hvac_status"):
            room = str(payload.get("room", "unknown"))
            point = (
                Point("hvac_events")
                .tag("room", room)
                .tag("hvac_mode", str(payload.get("hvac_mode", "off")))
                .field("is_active", int(payload.get("is_active", 0)))
                .field("active_minutes", float(payload.get("active_minutes", 0.0)))
                .field("cost_eur", float(payload.get("cost_eur", 0.0)))
                .field("simulated_temp_c", float(payload.get("simulated_temp_c", 0.0)))
                .field("simulated_co2_ppm", float(payload.get("simulated_co2_ppm", 0.0)))
            )
            write_api.write(bucket=bucket, org=org, record=point)
            return

        # 2. Mensagens dos sensores ambientais
        cleaned = clean_and_validate(payload)
        if not cleaned:
            print(f"⚠️ Leitura descartada na limpeza: {payload}")
            return

        room = cleaned["room"]
        prev_mode = room_hvac_modes.get(room, "off")
        desired_mode, reason = decide_hvac_action(room, cleaned, prev_mode)

        # Envia ordem JSON ao HVAC sempre que muda de estado ou está ativo
        if desired_mode != prev_mode or desired_mode != "off":
            hvac_topic = f"{group_id}/{building}/{room}/hvac"
            cmd = {
                "room": room,
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "action": desired_mode,
                "reason": reason,
                "trigger_metrics": {
                    "temperature_c": cleaned["temperature_c"],
                    "humidity_pct": cleaned["humidity_pct"],
                    "co2_ppm": cleaned["co2_ppm"],
                    "voc_ppb": cleaned["voc_ppb"],
                },
            }
            client.publish(hvac_topic, json.dumps(cmd), qos=1)
            room_hvac_modes[room] = desired_mode

        point = (
            Point("environment_metrics")
            .tag("room", room)
            .tag("device_id", cleaned["device_id"])
            .field("temperature_c", cleaned["temperature_c"])
            .field("humidity_pct", cleaned["humidity_pct"])
            .field("co2_ppm", cleaned["co2_ppm"])
            .field("light_lux", cleaned["light_lux"])
            .field("voc_ppb", cleaned["voc_ppb"])
            .field("occupancy_simulated", cleaned["occupancy_simulated"])
            .field("is_anomaly", cleaned["is_anomaly"])
            .field("hvac_active", 0 if desired_mode == "off" else 1)
        )

        try:
            write_api.write(bucket=bucket, org=org, record=point)
            flag = " 🚨ANOMALIA" if cleaned["is_anomaly"] else ""
            print(
                f"💾 [{room}] T={cleaned['temperature_c']}°C | H={cleaned['humidity_pct']}% | "
                f"CO2={cleaned['co2_ppm']}ppm | HVAC={desired_mode.upper()}{flag}"
            )
        except Exception as e:
            print(f"❌ Erro ao gravar no InfluxDB: {e}")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="dei-iot-gateway-final")
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(mqtt_cfg["broker"], mqtt_cfg["port"], mqtt_cfg.get("keepalive", 60))
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\n🛑 Gateway terminado.")
    finally:
        client.disconnect()
        influx.close()


if __name__ == "__main__":
    main()