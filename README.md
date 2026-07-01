# IoT Predictive Maintenance Dashboard

FastAPI, React, MySQL, MQTT, and PlatformIO for an ESP32 predictive maintenance dashboard.

## Architecture

- ESP32 firmware: PlatformIO project in `esp32/src/main.cpp`
- Transport: MQTT topic `iot/esp32/<device_uid>/data`
- Backend: FastAPI in `app/main.py`, default port `6000`
- Persistence: MySQL schema in `schema.sql`
- Frontend: React/Vite app in `frontend/`

## 1. Prepare MySQL

Run `schema.sql` in MySQL Workbench. It recreates the `predictive_maintenance` database and the tables used by the API.

## 2. Configure Environment

Copy `.env.example` to `.env` and update the database and MQTT values:

```bash
cp .env.example .env
```

Important defaults:

```text
PORT=6000
MQTT_HOST=localhost
MQTT_PORT=1883
MQTT_TOPICS=iot/esp32/+/data,iot/esp32/data
```

## 3. Install Backend Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 4. Install Frontend Dependencies

```bash
npm install
npm run build
```

The production React build is written to `frontend/dist` and served by FastAPI.

## 5. Start the FastAPI App

```bash
uvicorn app.main:app --host 0.0.0.0 --port 6000
```

Open:

```text
http://localhost:6000
```

Useful endpoints:

```text
http://localhost:6000/health
http://localhost:6000/api/db/status
http://localhost:6000/api/mqtt/status
```

## 6. Run the ESP32 Firmware With PlatformIO

Edit these values in `esp32/src/main.cpp`:

```cpp
const char* wifiSsid = "YOUR_WIFI_SSID";
const char* wifiPassword = "YOUR_WIFI_PASSWORD";
const char* mqttHost = "192.168.1.10";
const char* deviceUid = "ESP32-DEMO-001";
```

Build, upload, and monitor:

```bash
pio run -e esp32dev
pio run -e esp32dev -t upload
pio device monitor
```

## MQTT Test Publisher

After the backend and broker are running:

```bash
python scripts/mock_publisher.py
```

Optional overrides:

```bash
MQTT_HOST=localhost DEVICE_UID=ESP32-MOCK-001 RATE_HZ=10 python scripts/mock_publisher.py
```

## Frontend Development Mode

For React-only development:

```bash
npm run dev
```

Vite runs on `5173` and proxies `/api` requests to FastAPI on `6000`.
# PrescriptiveMaintenance
