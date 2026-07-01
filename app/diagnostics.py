import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class SensorSample:
    device_uid: str
    recorded_at: datetime
    ts: int
    temperature_c: float
    current_a: float
    accel_x: float
    accel_y: float
    accel_z: float
    accel_magnitude_g: float
    gyro_x: float
    gyro_y: float
    gyro_z: float
    gyro_magnitude_dps: float
    raw_payload: dict[str, Any]


def n(value: Any, fallback: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if math.isfinite(parsed) else fallback


def round_number(value: float, digits: int = 3) -> float:
    return round(value, digits) if math.isfinite(value) else 0.0


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    avg = mean(values)
    return math.sqrt(sum((value - avg) ** 2 for value in values) / (len(values) - 1))


def rms(values: list[float]) -> float:
    return math.sqrt(sum(value * value for value in values) / len(values)) if values else 0.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    sorted_values = sorted(values)
    idx = (len(sorted_values) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_values[lo]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (idx - lo)


def median(values: list[float]) -> float:
    return percentile(values, 0.5)


def mad(values: list[float]) -> float:
    if not values:
        return 0.0
    med = median(values)
    return median([abs(value - med) for value in values])


def robust_z_score(value: float, values: list[float]) -> float:
    median_abs_deviation = mad(values)
    if not median_abs_deviation:
        return 0.0
    return 0.6745 * (value - median(values)) / median_abs_deviation


def slope_per_minute(points: list[SensorSample], key: str) -> float:
    if len(points) < 3:
        return 0.0
    t0 = points[0].ts
    xs = [(point.ts - t0) / 60000 for point in points]
    ys = [getattr(point, key) for point in points]
    x_bar = mean(xs)
    y_bar = mean(ys)
    denom = sum((x - x_bar) ** 2 for x in xs)
    if not denom:
        return 0.0
    numer = sum((x - x_bar) * (ys[index] - y_bar) for index, x in enumerate(xs))
    return numer / denom


def sample_rate_hz(samples: list[SensorSample]) -> float:
    if len(samples) < 4:
        return 0.0
    deltas = []
    for index in range(1, len(samples)):
        delta = samples[index].ts - samples[index - 1].ts
        if 0 < delta < 10000:
            deltas.append(delta)
    return 1000 / median(deltas) if deltas else 0.0


def nearest_power_of_two(value: int) -> int:
    return 2 ** math.floor(math.log2(max(1, value)))


def spectral_entropy(bins: list[dict[str, float]]) -> float:
    if not bins:
        return 0.0
    power = [max(0.0, float(bin_item.get("amplitude", 0.0)) ** 2) for bin_item in bins]
    total = sum(power)
    if total <= 0:
        return 0.0
    entropy = 0.0
    for value in power:
        if value > 0:
            probability = value / total
            entropy -= probability * math.log2(probability)
    return round_number(entropy, 6)


@dataclass(frozen=True)
class BearingConfig:
    shaft_rpm: float = 1800.0
    ball_count: int = 8
    ball_diameter_mm: float = 7.94
    pitch_diameter_mm: float = 39.0
    contact_angle_deg: float = 0.0


def parse_bearing_config(body: dict[str, Any] | None) -> BearingConfig | None:
    if not isinstance(body, dict):
        return None
    bearing = body.get("bearing")
    if not isinstance(bearing, dict):
        return None

    rpm = n(bearing.get("shaft_rpm", bearing.get("rpm")), 0.0)
    ball_count = int(n(bearing.get("ball_count", bearing.get("n")), 0.0))
    ball_diameter = n(bearing.get("ball_diameter_mm", bearing.get("ball_diameter")), 0.0)
    pitch_diameter = n(bearing.get("pitch_diameter_mm", bearing.get("pitch_diameter")), 0.0)
    contact_angle = n(bearing.get("contact_angle_deg", bearing.get("contact_angle")), 0.0)

    if rpm <= 0 or ball_count <= 0 or ball_diameter <= 0 or pitch_diameter <= 0:
        return None
    return BearingConfig(
        shaft_rpm=rpm,
        ball_count=ball_count,
        ball_diameter_mm=ball_diameter,
        pitch_diameter_mm=pitch_diameter,
        contact_angle_deg=contact_angle,
    )


def compute_bearing_frequencies(config: BearingConfig) -> dict[str, float]:
    shaft_hz = config.shaft_rpm / 60.0
    ratio = config.ball_diameter_mm / config.pitch_diameter_mm
    contact = math.radians(config.contact_angle_deg)
    cosine = math.cos(contact)
    bd_cos = ratio * cosine

    ftf = 0.5 * shaft_hz * (1.0 - bd_cos)
    bpfo = 0.5 * config.ball_count * shaft_hz * (1.0 - bd_cos)
    bpfi = 0.5 * config.ball_count * shaft_hz * (1.0 + bd_cos)
    bsf = (config.pitch_diameter_mm / (2.0 * config.ball_diameter_mm)) * shaft_hz * (1.0 - bd_cos * bd_cos)

    return {
        "shaft_frequency_hz": round_number(shaft_hz, 4),
        "bearing_ftf_hz": round_number(ftf, 4),
        "bearing_bpfo_hz": round_number(bpfo, 4),
        "bearing_bpfi_hz": round_number(bpfi, 4),
        "bearing_bsf_hz": round_number(bsf, 4),
    }


def match_bearing_peaks(
    bins: list[dict[str, float]],
    bearing: dict[str, float],
    tolerance_hz: float = 2.0,
) -> dict[str, Any]:
    if not bins or not bearing:
        return {"bearing_matches_json": [], "bearing_match_score": 0.0}

    targets = [
        ("shaft", bearing.get("shaft_frequency_hz", 0.0)),
        ("ftf", bearing.get("bearing_ftf_hz", 0.0)),
        ("bpfo", bearing.get("bearing_bpfo_hz", 0.0)),
        ("bpfi", bearing.get("bearing_bpfi_hz", 0.0)),
        ("bsf", bearing.get("bearing_bsf_hz", 0.0)),
    ]
    matches: list[dict[str, Any]] = []
    for label, target_hz in targets:
        if target_hz <= 0:
            continue
        best = None
        best_delta = math.inf
        for bin_item in bins:
            frequency = float(bin_item.get("frequency_hz", 0.0))
            delta = abs(frequency - target_hz)
            if delta < best_delta:
                best_delta = delta
                best = bin_item
        if best and best_delta <= tolerance_hz:
            matches.append(
                {
                    "label": label,
                    "target_hz": round_number(target_hz, 4),
                    "matched_hz": round_number(float(best.get("frequency_hz", 0.0)), 4),
                    "amplitude": round_number(float(best.get("amplitude", 0.0)), 8),
                    "delta_hz": round_number(best_delta, 4),
                }
            )

    score = round_number(len(matches) / max(1, len([item for item in targets if item[1] > 0])), 4)
    return {"bearing_matches_json": matches, "bearing_match_score": score}


def dft_spectrum(signal: list[float], fs: float) -> dict[str, Any]:
    size = min(nearest_power_of_two(len(signal)), 256)
    empty = {
        "bins": [],
        "dominant_frequency_hz": 0.0,
        "dominant_amplitude": 0.0,
        "spectral_centroid_hz": 0.0,
        "spectral_bandwidth_hz": 0.0,
        "spectral_entropy": 0.0,
        "band_low_0_10": 0.0,
        "band_mid_10_40": 0.0,
        "band_high_40_120": 0.0,
        "band_ultra_120_plus": 0.0,
        "shaft_frequency_hz": 0.0,
        "bearing_ftf_hz": 0.0,
        "bearing_bpfo_hz": 0.0,
        "bearing_bpfi_hz": 0.0,
        "bearing_bsf_hz": 0.0,
        "bearing_matches_json": [],
        "bearing_match_score": 0.0,
    }
    if size < 16 or fs <= 0:
        return empty

    recent = signal[-size:]
    dc = mean(recent)
    windowed = []
    for index, value in enumerate(recent):
        hann = 0.5 * (1 - math.cos((2 * math.pi * index) / (size - 1)))
        windowed.append((value - dc) * hann)

    bins = []
    for k in range(1, math.floor(size / 2) + 1):
        re = 0.0
        im = 0.0
        for t, value in enumerate(windowed):
            angle = (2 * math.pi * k * t) / size
            re += value * math.cos(angle)
            im -= value * math.sin(angle)
        frequency = (k * fs) / size
        amplitude = (2 / size) * math.sqrt(re * re + im * im)
        bins.append(
            {
                "frequency_hz": round_number(frequency, 4),
                "amplitude": round_number(amplitude, 8),
            }
        )

    total_amp = sum(bin_item["amplitude"] for bin_item in bins) or 1.0
    centroid = sum(bin_item["frequency_hz"] * bin_item["amplitude"] for bin_item in bins) / total_amp
    bandwidth = math.sqrt(
        sum(((bin_item["frequency_hz"] - centroid) ** 2) * bin_item["amplitude"] for bin_item in bins)
        / total_amp
    )
    dominant = max(bins, key=lambda bin_item: bin_item["amplitude"], default={"frequency_hz": 0.0, "amplitude": 0.0})

    def band_energy(lo: float, hi: float) -> float:
        return sum(
            bin_item["amplitude"] * bin_item["amplitude"]
            for bin_item in bins
            if lo <= bin_item["frequency_hz"] < hi
        )

    return {
        "bins": bins,
        "dominant_frequency_hz": round_number(dominant["frequency_hz"], 4),
        "dominant_amplitude": round_number(dominant["amplitude"], 8),
        "spectral_centroid_hz": round_number(centroid, 4),
        "spectral_bandwidth_hz": round_number(bandwidth, 4),
        "spectral_entropy": spectral_entropy(bins),
        "band_low_0_10": round_number(band_energy(0, 10), 8),
        "band_mid_10_40": round_number(band_energy(10, 40), 8),
        "band_high_40_120": round_number(band_energy(40, 120), 8),
        "band_ultra_120_plus": round_number(band_energy(120, math.inf), 8),
        "shaft_frequency_hz": 0.0,
        "bearing_ftf_hz": 0.0,
        "bearing_bpfo_hz": 0.0,
        "bearing_bpfi_hz": 0.0,
        "bearing_bsf_hz": 0.0,
        "bearing_matches_json": [],
        "bearing_match_score": 0.0,
    }


def enrich_fft_with_bearing(
    fft: dict[str, Any],
    bearing_config: BearingConfig | None,
    tolerance_hz: float = 2.0,
) -> dict[str, Any]:
    if not bearing_config:
        return fft
    bearing = compute_bearing_frequencies(bearing_config)
    matches = match_bearing_peaks(fft.get("bins", []), bearing, tolerance_hz=tolerance_hz)
    return {**fft, **bearing, **matches}


def kurtosis(values: list[float]) -> float:
    if len(values) < 4:
        return 0.0
    avg = mean(values)
    deviation = std(values)
    if not deviation:
        return 0.0
    return mean([((value - avg) / deviation) ** 4 for value in values])


def parse_timestamp(value: Any) -> tuple[datetime, int]:
    if value is None:
        now = datetime.now()
        return now, int(now.timestamp() * 1000)

    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1_000_000_000_000 else value
        recorded_at = datetime.fromtimestamp(seconds)
        return recorded_at, int(seconds * 1000)

    if isinstance(value, str):
        try:
            cleaned = value.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(cleaned)
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed, int(parsed.timestamp() * 1000)
        except ValueError:
            pass

    now = datetime.now()
    return now, int(now.timestamp() * 1000)


def normalize_payload(
    body: dict[str, Any],
    default_device_uid: str,
    topic_device_uid: str | None = None,
) -> SensorSample:
    accel = body.get("accel") if isinstance(body.get("accel"), dict) else {}
    gyro = body.get("gyro") if isinstance(body.get("gyro"), dict) else {}
    device_uid = str(
        body.get("deviceUid")
        or body.get("device_uid")
        or body.get("deviceId")
        or body.get("device_id")
        or body.get("mac")
        or topic_device_uid
        or default_device_uid
    )

    recorded_at, ts = parse_timestamp(body.get("timestamp"))
    ax = n(accel.get("x", body.get("accel_x")))
    ay = n(accel.get("y", body.get("accel_y")))
    az = n(accel.get("z", body.get("accel_z")))
    gx = n(gyro.get("x", body.get("gyro_x")))
    gy = n(gyro.get("y", body.get("gyro_y")))
    gz = n(gyro.get("z", body.get("gyro_z")))
    accel_magnitude = math.sqrt(ax * ax + ay * ay + az * az)
    gyro_magnitude = math.sqrt(gx * gx + gy * gy + gz * gz)

    return SensorSample(
        device_uid=device_uid,
        recorded_at=recorded_at,
        ts=ts,
        temperature_c=n(body.get("temperature_c", body.get("temperature"))),
        current_a=n(body.get("current_a", body.get("current"))),
        accel_x=ax,
        accel_y=ay,
        accel_z=az,
        accel_magnitude_g=accel_magnitude,
        gyro_x=gx,
        gyro_y=gy,
        gyro_z=gz,
        gyro_magnitude_dps=gyro_magnitude,
        raw_payload=body,
    )


def build_alerts(metrics: dict[str, float]) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []

    def add(severity: str, title: str, message: str) -> None:
        alerts.append({"severity": severity, "title": title, "message": message})

    if metrics["temp_current_c"] >= 80:
        add("critical", "Probe temperature critical", f"Temperature is {metrics['temp_current_c']} C.")
    elif metrics["temp_current_c"] >= 65:
        add("warning", "Probe temperature elevated", f"Temperature is {metrics['temp_current_c']} C.")

    if metrics["temp_trend_c_per_min"] > 1.5:
        add("warning", "Rapid thermal rise", f"Temperature trend is +{metrics['temp_trend_c_per_min']} C/min.")

    if metrics["current_a"] >= 15:
        add("critical", "Current critical", f"Current is {metrics['current_a']} A.")
    elif metrics["current_a"] >= 10:
        add("warning", "Current elevated", f"Current is {metrics['current_a']} A.")

    if metrics["current_crest_factor"] > 3.5:
        add("warning", "Electrical spike behavior", f"Current crest factor is {metrics['current_crest_factor']}.")

    if metrics["vibration_rms_g"] >= 1.2:
        add("critical", "Vibration RMS critical", f"Vibration RMS is {metrics['vibration_rms_g']} g.")
    elif metrics["vibration_rms_g"] >= 0.7:
        add("warning", "Vibration RMS elevated", f"Vibration RMS is {metrics['vibration_rms_g']} g.")

    if metrics["vibration_kurtosis"] > 5:
        add("warning", "Impulsive vibration waveform", f"Kurtosis is {metrics['vibration_kurtosis']}.")

    if metrics["vibration_crest_factor"] > 4.5:
        add("warning", "Vibration crest factor elevated", f"Crest factor is {metrics['vibration_crest_factor']}.")

    if metrics.get("bearing_match_score", 0.0) >= 0.6:
        add(
            "warning",
            "Bearing frequency alignment",
            f"Spectrum matches {int(metrics['bearing_match_score'] * 100)}% of configured bearing lines.",
        )

    if not alerts:
        add("normal", "System stable", "No active diagnostic alarms from the current threshold set.")
    return alerts


def calculate_health(metrics: dict[str, float], alerts: list[dict[str, str]]) -> dict[str, Any]:
    score = 100.0
    score -= min(25, max(0, metrics["temp_current_c"] - 45) * 0.8)
    score -= min(20, max(0, metrics["temp_trend_c_per_min"]) * 5)
    score -= min(20, max(0, metrics["current_a"] - 7) * 2.2)
    score -= min(25, max(0, metrics["vibration_rms_g"] - 0.35) * 25)
    score -= min(10, max(0, metrics["vibration_kurtosis"] - 3) * 2)

    for alert in alerts:
        if alert["severity"] == "critical":
            score -= 12
        if alert["severity"] == "warning":
            score -= 6

    bounded_score = max(0, min(100, round(score)))
    machine_state = "OPTIMAL"
    if bounded_score < 50:
        machine_state = "CRITICAL"
    elif bounded_score < 70:
        machine_state = "DEGRADED"
    elif bounded_score < 85:
        machine_state = "WATCH"
    return {"health_score": bounded_score, "machine_state": machine_state}


def compute_diagnostics(
    samples: list[SensorSample],
    bearing_config: BearingConfig | None = None,
) -> dict[str, Any]:
    recent = samples[-256:]
    last = recent[-1]
    temps = [sample.temperature_c for sample in recent]
    currents = [sample.current_a for sample in recent]
    accel_mag = [sample.accel_magnitude_g for sample in recent]
    gyro_mag = [sample.gyro_magnitude_dps for sample in recent]
    accel_avg = mean(accel_mag)
    vibration_signal = [value - accel_avg for value in accel_mag]

    jerk = []
    for index in range(1, len(recent)):
        dt = (recent[index].ts - recent[index - 1].ts) / 1000
        if dt > 0:
            jerk.append((recent[index].accel_magnitude_g - recent[index - 1].accel_magnitude_g) / dt)

    fs = sample_rate_hz(recent)
    fft = enrich_fft_with_bearing(dft_spectrum(vibration_signal, fs), bearing_config)
    current_rms = rms(currents)
    current_peak = max([*currents, 0])
    vibration_rms = rms(vibration_signal)
    vibration_peak = max([abs(value) for value in vibration_signal], default=0.0)
    direct_vibration_rms = n(last.raw_payload.get("vibration_rms_g"), vibration_rms)
    direct_vibration_peak = n(last.raw_payload.get("vibration_peak_g"), vibration_peak)
    direct_gyro_rms = n(last.raw_payload.get("gyro_rms_dps"), rms(gyro_mag))

    metrics = {
        "sample_count": len(recent),
        "sample_rate_hz": round_number(fs, 4),
        "temp_current_c": round_number(last.temperature_c, 4),
        "temp_average_c": round_number(mean(temps), 4),
        "temp_min_c": round_number(min(temps), 4),
        "temp_max_c": round_number(max(temps), 4),
        "temp_trend_c_per_min": round_number(slope_per_minute(recent, "temperature_c"), 6),
        "temp_z_score": round_number(robust_z_score(last.temperature_c, temps), 4),
        "current_a": round_number(last.current_a, 6),
        "current_average_a": round_number(mean(currents), 6),
        "current_rms_a": round_number(current_rms, 6),
        "current_peak_a": round_number(current_peak, 6),
        "current_crest_factor": round_number(current_peak / current_rms if current_rms else 0.0, 6),
        "current_volatility_a": round_number(std(currents), 6),
        "current_z_score": round_number(robust_z_score(last.current_a, currents), 4),
        "vibration_magnitude_g": round_number(last.accel_magnitude_g, 6),
        "vibration_rms_g": round_number(direct_vibration_rms, 6),
        "vibration_peak_g": round_number(direct_vibration_peak, 6),
        "vibration_peak_to_peak_g": round_number(max(vibration_signal) - min(vibration_signal), 6),
        "vibration_crest_factor": round_number(
            direct_vibration_peak / direct_vibration_rms if direct_vibration_rms else 0.0,
            6,
        ),
        "vibration_kurtosis": round_number(kurtosis(vibration_signal), 6),
        "vibration_jerk_rms_g_per_s": round_number(rms(jerk), 6),
        "spectral_entropy": round_number(float(fft.get("spectral_entropy", 0.0)), 6),
        "bearing_match_score": round_number(float(fft.get("bearing_match_score", 0.0)), 4),
        "gyro_magnitude_dps": round_number(last.gyro_magnitude_dps, 6),
        "gyro_average_dps": round_number(mean(gyro_mag), 6),
        "gyro_rms_dps": round_number(direct_gyro_rms, 6),
        "gyro_drift_dps_per_min": round_number(slope_per_minute(recent, "gyro_magnitude_dps"), 6),
    }

    alerts = build_alerts(metrics)
    health = calculate_health(metrics, alerts)
    return {"metrics": {**metrics, **health}, "fft": fft, "alerts": alerts}
