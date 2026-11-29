# IoT Environmental Monitoring and Data Analytics Platform

> Project developed for the **Sensing and Actuation Networks and Systems** course (2026–2027) at the **Department of Informatics Engineering (DEI), University of Coimbra**.  
> **Authors:** *Eduardo Fino*, *Nicolas Zuza*

---

## 🏗️ Architecture Overview

This system simulates an IoT-based environmental monitoring and closed-loop HVAC control platform across multiple rooms (`classroomA`, `classroomB`, `lab1`):

- **Sensor Nodes (`sensor.py`)**: Simulate environmental measurements at configurable intervals (`t` seconds), including random noise, daily temperature trends (5 °C–40 °C), minimum occupancy dwell times, variable dependencies, and occasional anomalies (`TEMP_SPIKE`, `CO2_SPIKE`), publishing JSON payloads over **MQTT**.
- **MQTT Broker**: Mosquitto broker at DEI (`10.6.1.10`, port `1883`, accessible via DEI network or DEI VPN), using topics formatted as `[group_id]/[building]/[room]` (e.g., `devteam/DEI/classroomA`) for sensor telemetry, `[group_id]/[building]/[room]/hvac` for actuator commands, and `[group_id]/[building]/[room]/hvac_status` for HVAC state feedback.
- **MQTT Debugger (`debugger.py`)**: Subscribes to `[group_id]/#` and prints all MQTT messages exchanged in real time.
- **Gateway (`gateway.py` & `influx_client.py`)**: Reads sensor messages from MQTT, validates and cleans payloads, flags anomalies, controls room HVAC states with hysteresis, and persists time-series data to **InfluxDB Cloud** (`environment_metrics` and `hvac_events`).
- **HVAC Actuator (`hvac.py`)**: Simulates `heat`, `cool`, and `ventilation` functions per room based on Gateway JSON commands, updating temperature, humidity, CO2, and VOC every 10 seconds and tracking accumulated runtime cost (0.01 €/min).
- **Storage, Visualization & Analytics (`analytics.py`)**: Time-series data stored in **InfluxDB Cloud**, visualised in real time with alerts in **Grafana Cloud**, and analysed with Python (`pandas` and `matplotlib`).

---

## 🚀 Project Structure

    ├── config/
    │   └── settings.json      # MQTT broker, InfluxDB Cloud credentials, group/building, and simulation settings
    ├── sensor.py              # Multi-instance room sensor simulator (MQTT JSON publisher)
    ├── debugger.py            # Live MQTT traffic monitor/debugger
    ├── gateway.py             # MQTT-to-InfluxDB gateway and closed-loop HVAC controller
    ├── influx_client.py       # Settings loader and InfluxDB Cloud client helper
    ├── hvac.py                # Simulated room HVAC actuator and cost tracker
    └── analytics.py           # Historical data descriptive statistics, correlations, and plots

---

## 📊 Monitored Variables & InfluxDB Schema

All sensor readings are published as JSON and stored in InfluxDB Cloud under measurement `environment_metrics` with tags `room` and `device_id`:

| Variable | JSON / InfluxDB Field | Unit / Type |
| :--- | :--- | :--- |
| Temperature | `temperature_c` | °C (float) |
| Humidity | `humidity_pct` | % (float) |
| CO2 | `co2_ppm` | ppm (float) |
| Light intensity | `light_lux` | lux (float) |
| Air quality (VOC) | `voc_ppb` | ppb (float) |
| Occupancy | `occupancy_simulated` | `0` or `1` (int) |
| Anomaly Flag | `is_anomaly` | `0` or `1` (int) |
| HVAC Active Flag | `hvac_active` | `0` or `1` (int) |

HVAC actuator telemetry and accumulated costs are stored under measurement `hvac_events` (tags: `room`, `hvac_mode`; fields: `is_active`, `active_minutes`, `cost_eur`, `simulated_temp_c`, `simulated_co2_ppm`).

---

## ⚙️ Setup & Execution

1. **Install dependencies:**

       pip install paho-mqtt influxdb-client pandas matplotlib

2. **Configure `config/settings.json`:**
   Set `group_id`, `building`, `mqtt` (`10.6.1.10`, port `1883` via DEI network/VPN), and `influxdb` (`url`, `token`, `org`, `bucket`).

3. **Run the live monitoring & HVAC control system (in separate terminals):**

       python debugger.py
       python hvac.py
       python gateway.py
       python sensor.py --room classroomA --device classroomA-Device01 --interval 5
       python sensor.py --room classroomB --device classroomB-Device01 --interval 5
       python sensor.py --room lab1 --device lab1-Device01 --interval 5

4. **Run offline data analytics:**

       python analytics.py

---

## 🛠️ Tech Stack

- **Language:** Python 3
- **Messaging:** MQTT (`paho-mqtt`, Mosquitto broker)
- **Time-Series Database:** InfluxDB Cloud (`influxdb-client`, SQL/Flux)
- **Visualization & Analytics:** Grafana Cloud, `pandas`, `matplotlib`