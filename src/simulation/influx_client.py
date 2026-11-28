# Autores: Eduardo Fino (2025256902), Nicolas Zuza (2025100986)

import json
from pathlib import Path
from influxdb_client import InfluxDBClient


def find_settings_path() -> Path:
    current = Path(__file__).resolve().parent
    for folder in [current, *current.parents]:
        candidate = folder / "config" / "settings.json"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("❌ Ficheiro config/settings.json não encontrado.")


def load_settings() -> dict:
    settings_path = find_settings_path()
    with open(settings_path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_influx_client() -> InfluxDBClient:
    settings = load_settings()
    influx_cfg = settings["influxdb"]
    return InfluxDBClient(
        url=influx_cfg["url"],
        token=influx_cfg["token"],
        org=influx_cfg["org"],
    )


def test_connection():
    try:
        client = get_influx_client()
        if client.ping():
            print("✅ Ligação ao InfluxDB Cloud bem-sucedida!")
        else:
            print("⚠️ O InfluxDB respondeu, mas o estado de saúde é incerto.")
        client.close()
    except Exception as e:
        print(f"❌ Erro ao ligar ao InfluxDB: {e}")


if __name__ == "__main__":
    test_connection()