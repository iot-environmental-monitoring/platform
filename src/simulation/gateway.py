# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import json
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


def validate_sensor_payload(data: dict) -> bool:
    return REQUIRED_FIELDS.issubset(data.keys())


def main():
    settings = load_settings()
    mqtt_cfg = settings["mqtt"]
    influx_cfg = settings["influxdb"]

    sensor_topic = f"{settings['group_id']}/{settings['building']}/+"
    influx = get_influx_client()
    write_api = influx.write_api(write_options=SYNCHRONOUS)
    bucket = influx_cfg["bucket"]
    org = influx_cfg["org"]

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            print(f"✅ Gateway ligado ao broker MQTT ({mqtt_cfg['broker']})")
            client.subscribe(sensor_topic)
            print(f"📡 Subscrito a: {sensor_topic}")
        else:
            print(f"❌ Erro de ligação MQTT: {reason_code}")

    def on_message(client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except json.JSONDecodeError:
            print(f"⚠️ Mensagem inválida ignorada em {msg.topic}")
            return

        if not validate_sensor_payload(payload):
            print(f"⚠️ Campos em falta na mensagem: {payload}")
            return

        point = (
            Point("environment_metrics")
            .tag("room", str(payload["room"]))
            .tag("device_id", str(payload["device_id"]))
            .field("temperature_c", float(payload["temperature_c"]))
            .field("humidity_pct", float(payload["humidity_pct"]))
            .field("co2_ppm", float(payload["co2_ppm"]))
            .field("light_lux", float(payload["light_lux"]))
            .field("voc_ppb", float(payload["voc_ppb"]))
            .field("occupancy_simulated", int(payload["occupancy_simulated"]))
        )

        try:
            write_api.write(bucket=bucket, org=org, record=point)
            print(
                f"💾 [InfluxDB] {payload['room']} ({payload['device_id']}) -> "
                f"T={payload['temperature_c']}°C | CO2={payload['co2_ppm']}ppm | Occ={payload['occupancy_simulated']}"
            )
        except Exception as e:
            print(f"❌ Erro ao gravar no InfluxDB: {e}")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="dei-iot-gateway-v1")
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