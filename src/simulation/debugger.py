# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import json
from datetime import datetime
import paho.mqtt.client as mqtt
from influx_client import load_settings


def main():
    settings = load_settings()
    mqtt_cfg = settings["mqtt"]
    root_topic = f"{settings['group_id']}/#"

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            print(f"✅ Debugger ligado ao broker {mqtt_cfg['broker']}:{mqtt_cfg['port']}")
            client.subscribe(root_topic)
            print(f"👂 A escutar tópico: {root_topic}\n" + "-" * 60)
        else:
            print(f"❌ Falha na ligação MQTT (código: {reason_code})")

    def on_message(client, userdata, msg):
        now = datetime.now().strftime("%H:%M:%S")
        raw = msg.payload.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
            formatted = json.dumps(parsed, indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            formatted = raw

        print(f"[{now}] 📩 Tópico: {msg.topic}\n{formatted}\n" + "-" * 60)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="dei-iot-debugger")
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(mqtt_cfg["broker"], mqtt_cfg["port"], mqtt_cfg.get("keepalive", 60))
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\n🛑 Debugger terminado.")
        client.disconnect()


if __name__ == "__main__":
    main()