import json
import threading
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterator

import mysql.connector
from mysql.connector import pooling

from .diagnostics import BearingConfig, SensorSample, compute_diagnostics, parse_bearing_config
from .settings import Settings


class MySqlStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._pool: pooling.MySQLConnectionPool | None = None
        self._pool_lock = threading.Lock()
        self._memory: dict[str, list[SensorSample]] = {}
        self._memory_lock = threading.RLock()

    def _ensure_pool(self) -> pooling.MySQLConnectionPool:
        if self._pool is not None:
            return self._pool
        with self._pool_lock:
            if self._pool is None:
                self._pool = pooling.MySQLConnectionPool(**self.settings.mysql_config)
        return self._pool

    @contextmanager
    def connection(self) -> Iterator[mysql.connector.MySQLConnection]:
        pool = self._ensure_pool()
        conn = pool.get_connection()
        try:
            yield conn
        finally:
            conn.close()

    def status(self) -> dict[str, Any]:
        with self.connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT DATABASE() AS database_name, NOW() AS server_time")
            row = cursor.fetchone() or {}
            return {"connected": True, **serialize_row(row)}

    def ingest_sample(self, sample: SensorSample, source_ip: str | None = None) -> dict[str, Any]:
        with self._memory_lock:
            buffer = self._memory.setdefault(sample.device_uid, [])
            buffer.append(sample)
            if len(buffer) > self.settings.max_memory_samples:
                del buffer[: len(buffer) - self.settings.max_memory_samples]
            diagnostics = compute_diagnostics(
                list(buffer),
                bearing_config=parse_bearing_config(sample.raw_payload) or BearingConfig(),
            )

        with self.connection() as conn:
            try:
                device_id = self._ensure_device(conn, sample, source_ip)
                sensor_reading_id = self._insert_sensor_reading(conn, device_id, sample)
                diagnostic_id = self._insert_diagnostics(conn, device_id, diagnostics)
                self._insert_fft_analysis(conn, device_id, diagnostic_id, diagnostics["fft"])
                self._insert_alerts(conn, device_id, diagnostic_id, diagnostics["alerts"])
                conn.commit()
            except Exception:
                conn.rollback()
                raise

        return {
            "ok": True,
            "message": "Data received and saved to MySQL",
            "device_uid": sample.device_uid,
            "device_id": device_id,
            "sensor_reading_id": sensor_reading_id,
            "diagnostic_id": diagnostic_id,
            "diagnostics": diagnostics,
        }

    def _ensure_device(
        self,
        conn: mysql.connector.MySQLConnection,
        sample: SensorSample,
        source_ip: str | None,
    ) -> int:
        sql = """
            INSERT INTO devices
              (device_uid, device_name, machine_name, mac_address, ip_address, status, first_seen, last_seen)
            VALUES
              (%s, %s, %s, %s, %s, 'ONLINE', NOW(), NOW())
            ON DUPLICATE KEY UPDATE
              id = LAST_INSERT_ID(id),
              ip_address = VALUES(ip_address),
              status = 'ONLINE',
              last_seen = NOW()
        """
        values = (
            sample.device_uid,
            sample.raw_payload.get("device_name"),
            sample.raw_payload.get("machine_name"),
            sample.raw_payload.get("mac"),
            source_ip,
        )
        cursor = conn.cursor()
        cursor.execute(sql, values)
        return int(cursor.lastrowid)

    def _insert_sensor_reading(
        self,
        conn: mysql.connector.MySQLConnection,
        device_id: int,
        sample: SensorSample,
    ) -> int:
        sql = """
            INSERT INTO sensor_readings
              (device_id, recorded_at, temperature_c, current_a,
               accel_x, accel_y, accel_z, accel_magnitude_g,
               gyro_x, gyro_y, gyro_z, gyro_magnitude_dps,
               raw_payload)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        values = (
            device_id,
            sample.recorded_at,
            sample.temperature_c,
            sample.current_a,
            sample.accel_x,
            sample.accel_y,
            sample.accel_z,
            sample.accel_magnitude_g,
            sample.gyro_x,
            sample.gyro_y,
            sample.gyro_z,
            sample.gyro_magnitude_dps,
            json.dumps(sample.raw_payload, separators=(",", ":"), default=str),
        )
        cursor = conn.cursor()
        cursor.execute(sql, values)
        return int(cursor.lastrowid)

    def _insert_diagnostics(
        self,
        conn: mysql.connector.MySQLConnection,
        device_id: int,
        diagnostics: dict[str, Any],
    ) -> int:
        m = diagnostics["metrics"]
        sql = """
            INSERT INTO diagnostic_snapshots
              (device_id, recorded_at, sample_count, sample_rate_hz,
               health_score, machine_state,
               temp_current_c, temp_average_c, temp_min_c, temp_max_c, temp_trend_c_per_min, temp_z_score,
               current_a, current_average_a, current_rms_a, current_peak_a, current_crest_factor, current_volatility_a, current_z_score,
               vibration_magnitude_g, vibration_rms_g, vibration_peak_g, vibration_peak_to_peak_g, vibration_crest_factor,
               vibration_kurtosis, vibration_jerk_rms_g_per_s, spectral_entropy, bearing_match_score,
               gyro_magnitude_dps, gyro_average_dps, gyro_rms_dps, gyro_drift_dps_per_min)
            VALUES
              (%s, NOW(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
               %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        values = (
            device_id,
            m["sample_count"],
            m["sample_rate_hz"],
            m["health_score"],
            m["machine_state"],
            m["temp_current_c"],
            m["temp_average_c"],
            m["temp_min_c"],
            m["temp_max_c"],
            m["temp_trend_c_per_min"],
            m["temp_z_score"],
            m["current_a"],
            m["current_average_a"],
            m["current_rms_a"],
            m["current_peak_a"],
            m["current_crest_factor"],
            m["current_volatility_a"],
            m["current_z_score"],
            m["vibration_magnitude_g"],
            m["vibration_rms_g"],
            m["vibration_peak_g"],
            m["vibration_peak_to_peak_g"],
            m["vibration_crest_factor"],
            m["vibration_kurtosis"],
            m["vibration_jerk_rms_g_per_s"],
            m["spectral_entropy"],
            m["bearing_match_score"],
            m["gyro_magnitude_dps"],
            m["gyro_average_dps"],
            m["gyro_rms_dps"],
            m["gyro_drift_dps_per_min"],
        )
        cursor = conn.cursor()
        cursor.execute(sql, values)
        return int(cursor.lastrowid)

    def _insert_fft_analysis(
        self,
        conn: mysql.connector.MySQLConnection,
        device_id: int,
        diagnostic_id: int,
        fft: dict[str, Any],
    ) -> int:
        sql = """
            INSERT INTO fft_analysis
              (device_id, diagnostic_id, recorded_at,
               dominant_frequency_hz, dominant_amplitude, spectral_centroid_hz, spectral_bandwidth_hz, spectral_entropy,
               shaft_frequency_hz, bearing_ftf_hz, bearing_bpfo_hz, bearing_bpfi_hz, bearing_bsf_hz,
               bearing_match_score, bearing_matches_json,
               band_low_0_10, band_mid_10_40, band_high_40_120, band_ultra_120_plus, bins_json)
            VALUES (%s, %s, NOW(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        values = (
            device_id,
            diagnostic_id,
            fft["dominant_frequency_hz"],
            fft["dominant_amplitude"],
            fft["spectral_centroid_hz"],
            fft["spectral_bandwidth_hz"],
            fft["spectral_entropy"],
            fft["shaft_frequency_hz"],
            fft["bearing_ftf_hz"],
            fft["bearing_bpfo_hz"],
            fft["bearing_bpfi_hz"],
            fft["bearing_bsf_hz"],
            fft["bearing_match_score"],
            json.dumps(fft.get("bearing_matches_json", []), separators=(",", ":"), default=str),
            fft["band_low_0_10"],
            fft["band_mid_10_40"],
            fft["band_high_40_120"],
            fft["band_ultra_120_plus"],
            json.dumps(fft["bins"], separators=(",", ":"), default=str),
        )
        cursor = conn.cursor()
        cursor.execute(sql, values)
        return int(cursor.lastrowid)

    def _insert_alerts(
        self,
        conn: mysql.connector.MySQLConnection,
        device_id: int,
        diagnostic_id: int,
        alerts: list[dict[str, str]],
    ) -> None:
        if not alerts:
            return
        sql = """
            INSERT INTO alerts
              (device_id, diagnostic_id, severity, title, message, acknowledged, recorded_at)
            VALUES (%s, %s, %s, %s, %s, 0, NOW())
        """
        cursor = conn.cursor()
        for alert in alerts:
            cursor.execute(
                sql,
                (device_id, diagnostic_id, alert["severity"], alert["title"], alert.get("message", "")),
            )

    def get_devices(self) -> list[dict[str, Any]]:
        query = """
            SELECT
              d.id,
              d.device_uid,
              d.device_name,
              d.machine_name,
              d.location,
              d.mac_address,
              d.ip_address,
              d.firmware_version,
              d.status,
              d.first_seen,
              d.last_seen,
              d.created_at,
              d.updated_at,
              latest.health_score,
              latest.machine_state
            FROM devices d
            LEFT JOIN (
              SELECT ds1.device_id, ds1.health_score, ds1.machine_state
              FROM diagnostic_snapshots ds1
              INNER JOIN (
                SELECT device_id, MAX(id) AS max_id
                FROM diagnostic_snapshots
                GROUP BY device_id
              ) ds2 ON ds1.device_id = ds2.device_id AND ds1.id = ds2.max_id
            ) latest ON latest.device_id = d.id
            ORDER BY d.last_seen DESC
        """
        return self.fetch_all(query)

    def get_sensor_data(self, limit: int = 100, device_uid: str | None = None) -> list[dict[str, Any]]:
        values: list[Any] = []
        where = ""
        if device_uid:
            where = "WHERE d.device_uid = %s"
            values.append(device_uid)
        values.append(bounded_limit(limit))
        return self.fetch_all(
            f"""
            SELECT
              sr.id,
              sr.device_id,
              d.device_uid,
              sr.recorded_at,
              sr.temperature_c,
              sr.current_a,
              sr.accel_x,
              sr.accel_y,
              sr.accel_z,
              sr.accel_magnitude_g,
              sr.gyro_x,
              sr.gyro_y,
              sr.gyro_z,
              sr.gyro_magnitude_dps
            FROM sensor_readings sr
            INNER JOIN devices d ON d.id = sr.device_id
            {where}
            ORDER BY sr.recorded_at DESC, sr.id DESC
            LIMIT %s
            """,
            values,
        )

    def get_diagnostics(self, limit: int = 100, device_uid: str | None = None) -> list[dict[str, Any]]:
        values: list[Any] = []
        where = ""
        if device_uid:
            where = "WHERE d.device_uid = %s"
            values.append(device_uid)
        values.append(bounded_limit(limit))
        return self.fetch_all(
            f"""
            SELECT ds.*, d.device_uid
            FROM diagnostic_snapshots ds
            INNER JOIN devices d ON d.id = ds.device_id
            {where}
            ORDER BY ds.recorded_at DESC, ds.id DESC
            LIMIT %s
            """,
            values,
        )

    def get_fft(self, limit: int = 100, device_uid: str | None = None) -> list[dict[str, Any]]:
        values: list[Any] = []
        where = ""
        if device_uid:
            where = "WHERE d.device_uid = %s"
            values.append(device_uid)
        values.append(bounded_limit(limit))
        return self.fetch_all(
            f"""
            SELECT fa.*, d.device_uid
            FROM fft_analysis fa
            INNER JOIN devices d ON d.id = fa.device_id
            {where}
            ORDER BY fa.recorded_at DESC, fa.id DESC
            LIMIT %s
            """,
            values,
        )

    def get_alerts(self, limit: int = 100, device_uid: str | None = None) -> list[dict[str, Any]]:
        values: list[Any] = []
        where = ""
        if device_uid:
            where = "WHERE d.device_uid = %s"
            values.append(device_uid)
        values.append(bounded_limit(limit))
        return self.fetch_all(
            f"""
            SELECT
              a.id,
              a.device_id,
              d.device_uid,
              a.diagnostic_id,
              a.severity,
              a.title,
              a.message,
              a.acknowledged,
              a.recorded_at
            FROM alerts a
            INNER JOIN devices d ON d.id = a.device_id
            {where}
            ORDER BY a.recorded_at DESC, a.id DESC
            LIMIT %s
            """,
            values,
        )

    def get_latest(self, device_uid: str) -> dict[str, Any]:
        latest_rows = self.fetch_all(
            """
            SELECT sr.*, d.device_uid
            FROM sensor_readings sr
            INNER JOIN devices d ON d.id = sr.device_id
            WHERE d.device_uid = %s
            ORDER BY sr.recorded_at DESC, sr.id DESC
            LIMIT 1
            """,
            [device_uid],
        )
        diagnostic_rows = self.fetch_all(
            """
            SELECT
              ds.*,
              fa.dominant_frequency_hz,
              fa.dominant_amplitude,
              fa.spectral_centroid_hz,
              fa.spectral_bandwidth_hz,
              fa.spectral_entropy,
              fa.shaft_frequency_hz,
              fa.bearing_ftf_hz,
              fa.bearing_bpfo_hz,
              fa.bearing_bpfi_hz,
              fa.bearing_bsf_hz,
              fa.bearing_match_score,
              fa.bearing_matches_json,
              fa.band_low_0_10,
              fa.band_mid_10_40,
              fa.band_high_40_120,
              fa.band_ultra_120_plus,
              fa.bins_json
            FROM diagnostic_snapshots ds
            LEFT JOIN fft_analysis fa ON fa.diagnostic_id = ds.id
            INNER JOIN devices d ON d.id = ds.device_id
            WHERE d.device_uid = %s
            ORDER BY ds.recorded_at DESC, ds.id DESC
            LIMIT 1
            """,
            [device_uid],
        )
        return {"latest": latest_rows[0] if latest_rows else None, "diagnostics": diagnostic_rows[0] if diagnostic_rows else None}

    def get_history(self, device_uid: str, limit: int = 256) -> list[dict[str, Any]]:
        rows = self.fetch_all(
            """
            SELECT sr.*, d.device_uid
            FROM sensor_readings sr
            INNER JOIN devices d ON d.id = sr.device_id
            WHERE d.device_uid = %s
            ORDER BY sr.recorded_at DESC, sr.id DESC
            LIMIT %s
            """,
            [device_uid, bounded_limit(limit)],
        )
        return list(reversed(rows))

    def fetch_all(self, query: str, params: list[Any] | tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        with self.connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(query, tuple(params or []))
            return [serialize_row(row) for row in cursor.fetchall()]


def bounded_limit(value: int | str | None, default: int = 100) -> int:
    try:
        parsed = int(value if value is not None else default)
    except (TypeError, ValueError):
        parsed = default
    return max(1, min(parsed, 1000))


def serialize_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ")
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {key: serialize_value(value) for key, value in row.items()}


def sample_to_dict(sample: SensorSample) -> dict[str, Any]:
    data = asdict(sample)
    data["recorded_at"] = sample.recorded_at.isoformat(sep=" ")
    return data
