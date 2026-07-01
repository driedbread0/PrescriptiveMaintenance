import json
import math
import os
import random
import time
from datetime import datetime

import paho.mqtt.client as mqtt


MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USERNAME = os.getenv("MQTT_USERNAME", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
DEVICE_UID = os.getenv("DEVICE_UID", "ESP32-MOCK-001")
RATE_HZ = float(os.getenv("RATE_HZ", "10"))
TOPIC = os.getenv("MQTT_TOPIC", f"iot/esp32/{DEVICE_UID}/data")


def noise(scale: float) -> float:
    return (random.random() - 0.5) * scale


def payload_at(t: float) -> dict:
    vibration = 0.3 * math.sin(2 * math.pi * 16 * t) + 0.12 * math.sin(2 * math.pi * 32 * t)
    return {
        "device_uid": DEVICE_UID,
        "machine_name": "Mock Compressor",
        "timestamp": datetime.utcnow().isoformat(),
        "temperature": 43 + 2 * math.sin(t / 12) + noise(0.2),
        "current": 6.7 + 0.9 * math.sin(t / 4) + noise(0.25),
        "accel": {
            "x": vibration + noise(0.03),
            "y": 0.7 * vibration + noise(0.03),
            "z": 1 + 0.4 * vibration + noise(0.02),
        },
        "gyro": {
            "x": 1.5 * math.sin(t / 3) + noise(0.25),
            "y": 1.2 * math.cos(t / 4) + noise(0.25),
            "z": 0.8 * math.sin(t / 5) + noise(0.25),
        },
        "bearing": {
            "shaft_rpm": 1800,
            "ball_count": 8,
            "ball_diameter_mm": 7.94,
            "pitch_diameter_mm": 39.0,
            "contact_angle_deg": 0,
        },
    }


def main() -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{DEVICE_UID}-mock-publisher")
    if MQTT_USERNAME:
        client.username_pw_set(MQTT_USERNAME, MQTT_PASSWORD or None)

    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()

    print(f"Publishing {DEVICE_UID} to mqtt://{MQTT_HOST}:{MQTT_PORT}/{TOPIC} at {RATE_HZ:g} Hz")
    t = 0.0
    interval = 1 / RATE_HZ
    try:
        while True:
            t += interval
            client.publish(TOPIC, json.dumps(payload_at(t), separators=(",", ":")), qos=1)
            time.sleep(interval)
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
