-- Incremental migration for spectral entropy and bearing frequency metrics.
-- Safe to run on an existing predictive_maintenance database.

USE predictive_maintenance;

ALTER TABLE diagnostic_snapshots
  ADD COLUMN spectral_entropy DOUBLE NULL AFTER vibration_jerk_rms_g_per_s,
  ADD COLUMN bearing_match_score DOUBLE NULL AFTER spectral_entropy;

ALTER TABLE fft_analysis
  ADD COLUMN spectral_entropy DOUBLE NULL AFTER spectral_bandwidth_hz,
  ADD COLUMN shaft_frequency_hz DOUBLE NULL AFTER spectral_entropy,
  ADD COLUMN bearing_ftf_hz DOUBLE NULL AFTER shaft_frequency_hz,
  ADD COLUMN bearing_bpfo_hz DOUBLE NULL AFTER bearing_ftf_hz,
  ADD COLUMN bearing_bpfi_hz DOUBLE NULL AFTER bearing_bpfo_hz,
  ADD COLUMN bearing_bsf_hz DOUBLE NULL AFTER bearing_bpfi_hz,
  ADD COLUMN bearing_match_score DOUBLE NULL AFTER bearing_bsf_hz,
  ADD COLUMN bearing_matches_json JSON NULL AFTER bearing_match_score;
