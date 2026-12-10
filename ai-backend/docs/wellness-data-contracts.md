# Wellness AI Data Contracts (Phase 1)

This document defines the versioned schemas, measurement units, provenance rules, and known assumptions for the NASJ Wellness AI synthetic datasets in `nasj_ai.wellness.contracts`.

## 1. Provenance and Privacy Guarantees

- All Phase 1 datasets are strictly marked `data_provenance="synthetic"` (`data_origin="synthetic"` in manifests).
- Contracts reject non-synthetic origins in Phase 1 so real personal or physiological measurements cannot accidentally enter the synthetic pipeline.
- Wellness data contracts are isolated from Nasouj assistant modules and commercial NestJS/PostgreSQL business tables.
- No medical diagnoses or health conditions are assigned to any synthetic pattern.

## 2. Measurement Units and Engineering Defaults

All units below are **engineering defaults** for synthetic fixtures, not confirmed physical sensor calibrations from the ESP32-S3 / MAX30102 / MPU6050 / GSR hardware:

| Dataset | Field | Unit | Notes |
| --- | --- | --- | --- |
| IMU | `accel_x_g`, `accel_y_g`, `accel_z_g` | `g` | Standard gravity; resting baseline aligns with `iot/simulator` (`[0, 0, 1] g`) |
| IMU | `gyro_x_dps`, `gyro_y_dps`, `gyro_z_dps` | `deg/s` | Degrees per second |
| IMU & Physio | `timestamp_ms` | `ms` | Relative monotonic milliseconds from session start (`>= 0`) |
| IMU & Physio | `sampling_frequency_hz` | `Hz` | Configurable per generator run |
| Physiological | `heart_rate_bpm` | `bpm` | Beats per minute, bounded `(0, 260]` when present |
| Physiological | `motion_energy` | `g_rms_deviation` | Non-negative motion context magnitude deviation |
| Physiological | `gsr_raw` | `arb_unit` | Relative arbitrary units; physical conductance units are not invented |

## 3. Labels, Quality, and Feature Separation

- **Activity labels (`ActivityLabel`)**: `working`, `walking`, `resting`, `unknown`.
- **Label source (`LabelSource`)**: `synthetic_ground_truth`, `verified_human`, `unlabeled`. Model predictions are never permitted as ground-truth labels.
- **Unavailable channels**: Represented explicitly as `None` (and `*_available=False` in physiological samples), never substituted with `0.0`.
- **Feature vs. annotation separation**: `PHYSIOLOGICAL_FEATURE_COLUMNS` excludes `scenario_id`, `anomaly_label`, `anomaly_category`, and `is_anomaly` (`PHYSIOLOGICAL_ANNOTATION_COLUMNS`) to prevent evaluation leakage.

## 4. Known Limitations

- Synthetic IMU and physiological waveforms are engineering fixtures, not validated measurements from Tunisian women artisans.
- Physical IMU, MAX30102, and GSR hardware validation remains pending.
- `iot/simulator` (`wearable-simulator/0.1.0`) uses a fixed 1 Hz magnitude-deviation surrogate (`>= 0.1 g`) for rest reminders; it is not a validated TinyML classifier.
