#!/usr/bin/env python3
"""End-to-end verification for MQTT, MySQL, FastAPI, and React integration."""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import MySqlStore
from app.settings import settings

API_BASE = f"http://127.0.0.1:{settings.port}"
DEVICE_UID = "VERIFY-STACK-001"


def http_json(method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{API_BASE}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            text = response.read().decode("utf-8")
            try:
                return response.status, json.loads(text)
            except json.JSONDecodeError:
                return response.status, text
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(text)
        except json.JSONDecodeError:
            return exc.code, text


def check(name: str, ok: bool, detail: str) -> bool:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}: {detail}")
    return ok


def main() -> int:
    results: list[bool] = []

    status, health = http_json("GET", "/health")
    results.append(check("FastAPI health", status == 200 and isinstance(health, dict) and health.get("ok"), str(health)))

    status, index = http_json("GET", "/")
    results.append(
        check(
            "FastAPI serves React",
            status == 200 and isinstance(index, str) and "<!doctype html" in index.lower(),
            f"HTTP {status}, html={'yes' if isinstance(index, str) and '<html' in index.lower() else 'no'}",
        )
    )

    status, db_status = http_json("GET", "/api/db/status")
    db_ok = status == 200 and isinstance(db_status, dict) and db_status.get("connected")
    results.append(check("MySQL connection via API", db_ok, str(db_status)))

    status, mqtt_status = http_json("GET", "/api/mqtt/status")
    mqtt_started = isinstance(mqtt_status, dict) and mqtt_status.get("started")
    mqtt_connected = isinstance(mqtt_status, dict) and mqtt_status.get("connected")
    results.append(check("MQTT subscriber started", mqtt_started, str(mqtt_status)))
    results.append(check("MQTT broker connected", mqtt_connected, str(mqtt_status)))

    payload = {
        "device_uid": DEVICE_UID,
        "machine_name": "Verification Rig",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "temperature": 41.2,
        "current": 6.1,
        "accel": {"x": 0.12, "y": 0.08, "z": 1.01},
        "gyro": {"x": 1.1, "y": 0.9, "z": 0.7},
        "bearing": {
            "shaft_rpm": 1800,
            "ball_count": 8,
            "ball_diameter_mm": 7.94,
            "pitch_diameter_mm": 39.0,
            "contact_angle_deg": 0,
        },
    }
    status, ingest = http_json("POST", "/api/data", payload)
    ingest_ok = status == 200 and isinstance(ingest, dict) and ingest.get("ok")
    results.append(check("React/API ingest path writes", ingest_ok, str(ingest)[:240]))

    status, latest = http_json("GET", f"/api/latest?device_uid={DEVICE_UID}")
    latest_ok = (
        status == 200
        and isinstance(latest, dict)
        and latest.get("latest")
        and latest.get("diagnostics")
        and latest["diagnostics"].get("vibration_rms_g") is not None
        and latest["diagnostics"].get("vibration_crest_factor") is not None
        and latest["diagnostics"].get("vibration_kurtosis") is not None
        and latest["diagnostics"].get("spectral_entropy") is not None
        and latest["diagnostics"].get("bearing_bpfo_hz") is not None
    )
    results.append(check("React talks to FastAPI (latest metrics)", latest_ok, str(latest)[:240]))

    store = MySqlStore(settings)
    rows = store.get_sensor_data(limit=5, device_uid=DEVICE_UID)
    results.append(check("MySQL sensor_readings write", len(rows) > 0, f"{len(rows)} rows"))

    diag_rows = store.get_diagnostics(limit=5, device_uid=DEVICE_UID)
    diag_ok = bool(diag_rows) and diag_rows[0].get("vibration_rms_g") is not None
    results.append(check("MySQL diagnostic_snapshots write", diag_ok, str(diag_rows[0] if diag_rows else {})))

    fft_rows = store.get_fft(limit=5, device_uid=DEVICE_UID)
    fft_ok = bool(fft_rows) and fft_rows[0].get("spectral_entropy") is not None
    results.append(check("MySQL fft_analysis write", fft_ok, str(fft_rows[0] if fft_rows else {})))

    status, publish = http_json(
        "POST",
        "/api/mqtt/publish",
        {
            "device_uid": DEVICE_UID,
            "temperature": 42.0,
            "current": 6.3,
            "accel": {"x": 0.15, "y": 0.09, "z": 1.02},
            "gyro": {"x": 1.0, "y": 0.8, "z": 0.6},
            "bearing": payload["bearing"],
        },
    )
    publish_ok = status in {200, 503} and isinstance(publish, dict)
    results.append(check("MQTT publish endpoint", publish_ok, str(publish)))

    if publish_ok and publish.get("ok"):
        time.sleep(1.5)
        status, mqtt_after = http_json("GET", "/api/mqtt/status")
        mqtt_message = isinstance(mqtt_after, dict) and mqtt_after.get("last_message_at")
        results.append(check("MQTT ingest received message", bool(mqtt_message), str(mqtt_after)))
    else:
        results.append(check("MQTT ingest received message", False, "publish did not succeed"))

    passed = all(results)
    print(f"\nSummary: {sum(results)}/{len(results)} checks passed")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
