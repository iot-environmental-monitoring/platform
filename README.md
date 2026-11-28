# IoT Environmental Monitoring and Data Analytics Platform

> Project developed for the **Sensing and Actuation Networks and Systems** course (2026–2027) at the **Department of Informatics Engineering (DEI), University of Coimbra**.  
> **Authors:** *Eduardo Fino*, *Nicolas Zuza*

---

## 🏗️ Architecture Overview

This system simulates an IoT-based environmental monitoring and HVAC control platform across multiple rooms (e.g., `classroomA`, `classroomB`, `lab1`):

- **Sensor Nodes (`sensor.py`)**: Simulate environmental measurements at configurable intervals $t$, including random noise, daily temperature trends ($5\,^\circ\text{C}$–$40\,^\circ\text{C}$), minimum occupancy dwell times, variable dependencies, and occasional anomalies (`TEMP_SPIKE`, `CO2_SPIKE`), publishing JSON payloads over **MQTT**.
- **MQTT Broker**: Mosquitto broker at DEI (`10.6.1.10`, port `1883`, accessible via DEI network or DEI VPN), using topics formatted as `[group_id]/[building]/[room]` (e.g., `devteam/DEI/classroomA`).
- **MQTT Debugger (`debugger.py`)**: Subscribes to `[group_id]/#` and prints all MQTT messages exchanged in real time.
- **Gateway (`gateway.py` & `influx_client.py`)**: Reads sensor messages from MQTT, validates payloads, persists time-series data to **InfluxDB Cloud** (measurement `environment_metrics`), and—in the full second-part version—handles processing and HVAC control commands.
- **HVAC Actuator (`hvac.py`)**: Simulates `heat`, `cool`, and `ventilation` functions per room based on Gateway JSON commands, updating temperature/humidity/air quality and tracking runtime cost ($0.01\text{ €}/\text{min}$).
- **Storage, Visualization & Analytics**: Time-series data stored in **InfluxDB Cloud**, visualised in **Grafana Cloud**, and analysed with Python data science scripts.

---

## 🚀 Project Structure

```text
├── config/
│   └── settings.json      # MQTT broker, InfluxDB Cloud credentials, group/building, and simulation settings
├── sensor.py              # Multi-instance room sensor simulator (MQTT JSON publisher)
├── debugger.py            # Live MQTT traffic monitor/debugger
├── gateway.py             # MQTT-to-InfluxDB gateway (and HVAC controller in Part 2)
├── influx_client.py       # Settings loader and InfluxDB Cloud client helper
└── hvac.py                # Simulated room HVAC controller (Part 2)
```

---

## 📊 Monitored Variables & InfluxDB Schema

All sensor readings are published as JSON and stored in InfluxDB Cloud under measurement `environment_metrics` with tags `room` and `device_id`:

| Variable | JSON / InfluxDB Field | Unit / Type |
| :--- | :--- | :--- |
| Temperature | `temperature_c` | $^\circ\text{C}$ (float) |
| Humidity | `humidity_pct` | $\%$ (float) |
| $\text{CO}_2$ | `co2_ppm` | $\text{ppm}$ (float) |
| Light intensity | `light_lux` | $\text{lux}$ (float) |
| Air quality (VOC) | `voc_ppb` | $\text{ppb}$ (float) |
| Occupancy | `occupancy_simulated` | `0` or `1` (int) |

---

## ⚙️ Setup & Execution (Part 1)

1. **Install dependencies:**
   ```bash
   pip install paho-mqtt influxdb-client
   ```

2. **Configure `config/settings.json`:**
   Set `group_id`, `building`, `mqtt` (`10.6.1.10`, port `1883` via DEI network/VPN), and `influxdb` (`url`, `token`, `org`, `bucket`).

3. **Run the system (in separate terminals):**
   ```bash
   python debugger.py
   python gateway.py
   python sensor.py --room classroomA --device classroomA-Device01 --interval 5
   python sensor.py --room classroomB --device classroomB-Device01 --interval 5
   python sensor.py --room lab1 --device lab1-Device01 --interval 5
   ```

## 🛠️ Tech Stack

- **Language:** Python 3
- **Messaging:** MQTT (`paho-mqtt`, Mosquitto broker)
- **Time-Series Database:** InfluxDB Cloud (`influxdb-client`)
- **Visualization & Analytics:** Grafana Cloud, Python data science libraries