-- WARNING:
-- This script completely recreates the database.
-- Any old predictive_maintenance database with the same name will be deleted.

DROP DATABASE IF EXISTS predictive_maintenance;

CREATE DATABASE predictive_maintenance
CHARACTER SET utf8mb4
COLLATE utf8mb4_unicode_ci;

USE predictive_maintenance;

CREATE TABLE devices (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    device_uid VARCHAR(100) NOT NULL,
    device_name VARCHAR(150) NULL,
    machine_name VARCHAR(150) NULL,
    location VARCHAR(150) NULL,
    mac_address VARCHAR(50) NULL,
    ip_address VARCHAR(50) NULL,
    firmware_version VARCHAR(50) NULL,
    status ENUM('ONLINE', 'OFFLINE', 'WARNING', 'CRITICAL') NOT NULL DEFAULT 'OFFLINE',
    first_seen DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),
    UNIQUE KEY uq_devices_device_uid (device_uid),
    KEY idx_devices_status (status),
    KEY idx_devices_last_seen (last_seen)
);

CREATE TABLE sensor_readings (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    device_id BIGINT UNSIGNED NOT NULL,
    recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    temperature_c DOUBLE NULL,
    current_a DOUBLE NULL,

    accel_x DOUBLE NULL,
    accel_y DOUBLE NULL,
    accel_z DOUBLE NULL,
    accel_magnitude_g DOUBLE NULL,

    gyro_x DOUBLE NULL,
    gyro_y DOUBLE NULL,
    gyro_z DOUBLE NULL,
    gyro_magnitude_dps DOUBLE NULL,

    raw_payload JSON NULL,

    PRIMARY KEY (id),
    CONSTRAINT fk_sensor_readings_device
        FOREIGN KEY (device_id)
        REFERENCES devices(id)
        ON DELETE CASCADE,

    KEY idx_sensor_device_time (device_id, recorded_at),
    KEY idx_sensor_recorded_at (recorded_at)
);

CREATE TABLE diagnostic_snapshots (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    device_id BIGINT UNSIGNED NOT NULL,
    recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    sample_count INT NULL,
    sample_rate_hz DOUBLE NULL,

    health_score DOUBLE NULL,
    machine_state ENUM('OPTIMAL', 'WATCH', 'DEGRADED', 'CRITICAL') NULL,

    temp_current_c DOUBLE NULL,
    temp_average_c DOUBLE NULL,
    temp_min_c DOUBLE NULL,
    temp_max_c DOUBLE NULL,
    temp_trend_c_per_min DOUBLE NULL,
    temp_z_score DOUBLE NULL,

    current_a DOUBLE NULL,
    current_average_a DOUBLE NULL,
    current_rms_a DOUBLE NULL,
    current_peak_a DOUBLE NULL,
    current_crest_factor DOUBLE NULL,
    current_volatility_a DOUBLE NULL,
    current_z_score DOUBLE NULL,

    vibration_magnitude_g DOUBLE NULL,
    vibration_rms_g DOUBLE NULL,
    vibration_peak_g DOUBLE NULL,
    vibration_peak_to_peak_g DOUBLE NULL,
    vibration_crest_factor DOUBLE NULL,
    vibration_kurtosis DOUBLE NULL,
    vibration_jerk_rms_g_per_s DOUBLE NULL,
    spectral_entropy DOUBLE NULL,
    bearing_match_score DOUBLE NULL,

    gyro_magnitude_dps DOUBLE NULL,
    gyro_average_dps DOUBLE NULL,
    gyro_rms_dps DOUBLE NULL,
    gyro_drift_dps_per_min DOUBLE NULL,

    PRIMARY KEY (id),
    CONSTRAINT fk_diagnostic_snapshots_device
        FOREIGN KEY (device_id)
        REFERENCES devices(id)
        ON DELETE CASCADE,

    KEY idx_diag_device_time (device_id, recorded_at),
    KEY idx_diag_state (machine_state),
    KEY idx_diag_health_score (health_score)
);

CREATE TABLE fft_analysis (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    device_id BIGINT UNSIGNED NOT NULL,
    diagnostic_id BIGINT UNSIGNED NULL,
    recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    dominant_frequency_hz DOUBLE NULL,
    dominant_amplitude DOUBLE NULL,
    spectral_centroid_hz DOUBLE NULL,
    spectral_bandwidth_hz DOUBLE NULL,
    spectral_entropy DOUBLE NULL,

    shaft_frequency_hz DOUBLE NULL,
    bearing_ftf_hz DOUBLE NULL,
    bearing_bpfo_hz DOUBLE NULL,
    bearing_bpfi_hz DOUBLE NULL,
    bearing_bsf_hz DOUBLE NULL,
    bearing_match_score DOUBLE NULL,
    bearing_matches_json JSON NULL,

    band_low_0_10 DOUBLE NULL,
    band_mid_10_40 DOUBLE NULL,
    band_high_40_120 DOUBLE NULL,
    band_ultra_120_plus DOUBLE NULL,

    bins_json JSON NULL,

    PRIMARY KEY (id),

    CONSTRAINT fk_fft_device
        FOREIGN KEY (device_id)
        REFERENCES devices(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_fft_diagnostic
        FOREIGN KEY (diagnostic_id)
        REFERENCES diagnostic_snapshots(id)
        ON DELETE SET NULL,

    KEY idx_fft_device_time (device_id, recorded_at),
    KEY idx_fft_diagnostic (diagnostic_id)
);

CREATE TABLE alerts (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    device_id BIGINT UNSIGNED NOT NULL,
    diagnostic_id BIGINT UNSIGNED NULL,
    recorded_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    severity ENUM('normal', 'info', 'warning', 'critical') NOT NULL DEFAULT 'info',
    title VARCHAR(255) NOT NULL,
    message TEXT NULL,
    acknowledged TINYINT(1) NOT NULL DEFAULT 0,

    PRIMARY KEY (id),

    CONSTRAINT fk_alerts_device
        FOREIGN KEY (device_id)
        REFERENCES devices(id)
        ON DELETE CASCADE,

    CONSTRAINT fk_alerts_diagnostic
        FOREIGN KEY (diagnostic_id)
        REFERENCES diagnostic_snapshots(id)
        ON DELETE SET NULL,

    KEY idx_alerts_device_time (device_id, recorded_at),
    KEY idx_alerts_severity (severity),
    KEY idx_alerts_acknowledged (acknowledged)
);

-- Backend user.
-- Run this as root/admin in MySQL Workbench.
-- Change the password if you want, then use the same password in .env.
CREATE USER IF NOT EXISTS 'iot_user'@'localhost'
IDENTIFIED BY 'ChangeThisPassword123!';

GRANT ALL PRIVILEGES ON predictive_maintenance.*
TO 'iot_user'@'localhost';

FLUSH PRIVILEGES;

-- Verification.
SELECT 'predictive_maintenance database recreated successfully' AS result;

SHOW TABLES;