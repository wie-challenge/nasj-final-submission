# NASJ Wellness AI — Dataset Engineering Guide (Phase 1)

This document describes the dataset architecture, public research dataset adaptation, synthetic test fixtures, validation rules, and CLI workflows for NASJ Wellness AI.

## 1. Dataset Selection Rationale & Sources

1. **Activity Recognition (TinyML prototype) — WISDM**:
   - **Source**: UCI Machine Learning Repository #507 — *WISDM Smartphone and Smartwatch Activity and Biometrics Dataset* (<https://archive.ics.uci.edu/dataset/507/wisdm+smartphone+and+smartwatch+activity+and+biometrics+dataset>).
   - **License**: CC BY 4.0.
   - **Attribution**: Gary M. Weiss, Kenichi Yoneda, and Thaier Hayajneh, *"Smartphone and Smartwatch-Based Biometrics Using Activities of Daily Living"*, IEEE Access, 2019.
   - **Scope**: Only smartwatch accelerometer and gyroscope recordings (`raw/watch/accel`, `raw/watch/gyro`) are imported. Smartphone recordings and biometric identification features are excluded.

2. **Physiological Time-Series Research (Kumo prototype) — PPG-DaLiA**:
   - **Source**: UCI Machine Learning Repository #495 — *PPG-DaLiA* (<https://archive.ics.uci.edu/dataset/495/ppg%20dalia>).
   - **License**: CC BY 4.0.
   - **Scope**: Wrist BVP/PPG, wrist accelerometer, and wrist EDA are extracted; chest ECG, chest respiration, and skin temperature are excluded from operational model features. Reference ECG-derived heart rate is retained only in separate evaluation annotations.

3. **Deferred Benchmark — BandX**:
   - Deferred to a later milestone as an independent cross-device MPU6050 benchmark.

4. **Synthetic Fixtures**:
   - Retained in `nasj_ai.wellness.datasets.generators` for offline CI tests, missing-data/disconnection scenarios, and controlled numerical anomaly injection.

## 2. Storage Organization

- `data/sources/` — Versioned YAML metadata (`wisdm.yaml`, `ppg_dalia.yaml`) with official URLs, licenses, attribution, and original units.
- `data/raw/` (Git-ignored) — Unmodified downloaded archives (`archive/`) and safely extracted files (`extracted/`).
- `data/processed/wellness/` (Git-ignored) — Immutable versioned Parquet releases (`activity/<source>/<version>/`, `physiological/<source>/<version>/`) with `manifest.json`, `quality_report.json`, `participant_splits.json`, and `preprocessing_config.json`.

## 3. WISDM Adaptation, Synchronization, and Label Mapping

- **Units**: Raw smartwatch accelerometer (`m/s^2`) is normalized to `g` (`/ 9.80665`), gyroscope (`rad/s`) to `deg/s` (`* 180 / pi`), and nanosecond timestamps to relative `ms`.
- **Synchronization**: Accelerometer and gyroscope streams share a common nanosecond clock in 907/912 segments (`0.000 ms` median offset). Continuous segments (gaps `<= 250 ms`) are resampled onto a uniform `20 Hz` grid; accel-only or unsynchronized segments are discarded and recorded in `quality_report.json`.
- **Participant-Independent Splitting & Windowing**: 51 participants (`wisdm_1600`..`wisdm_1650`) are split deterministically (`35 train / 8 validation / 8 test`) *before* sliding-window generation (`2.0 s` windows, `50%` overlap -> `40 x 6` shape).
- **Development Taxonomy**:
  - `A` (walking) -> `walking`
  - `D` (sitting), `E` (standing) -> `stationary_proxy`
  - `F` (typing), `Q` (writing), `S` (folding) -> `manual_work_proxy`
  - All other 12 activities -> `other`

## 4. PPG-DaLiA Preprocessing & Controlled Anomaly Injection

- **Operational Features vs. Annotations**: Wrist motion energy, EDA (`microsiemens`), and PPG-derived heart-rate estimates (or raw PPG summary when HR estimation is deferred/unreliable) are kept strictly separate from `reference_hr_bpm`, `activity_code`, `is_synthetic_modification`, and anomaly labels.
- **Controlled Anomaly Injection**: Separate derived copies of selected sequences inject `sudden_change`, `sustained_change`, `gradual_drift`, `isolated_spike`, `flatline`, `missing_interval`, `motion_artifact`, and `sensor_disconnection`, while keeping original and derived sequences in the same participant split (`reference` / `calibration` / `evaluation`).

## 5. Known Domain Differences & Limitations

- **WISDM manual-work activities are proxies, not actual Tunisian artisan work** (e.g., weaving, embroidery, pottery).
- **Stationary wrist measurements (`stationary_proxy`) do not prove that a wearer is resting.**
- **Hardware mismatch**: WISDM (LG G Watch) and PPG-DaLiA (Empatica E4 / RespiBAN) use different sensors than the planned ESP32-S3 / MAX30102 / MPU6050 NASJ bracelet.
- **Synthetic numerical anomalies are not medical events** and must never be presented as diagnoses, fatigue, or emergencies.
- **Real NASJ recordings** (under separate, voluntary research consent) are required for target-domain validation.

## 6. CLI Commands

Run from `ai-backend/` (requires `uv sync --locked --all-extras`):

```bash
# Download & extract
uv run --extra wellness python -m nasj_ai.wellness.datasets download --source wisdm
uv run --extra wellness python -m nasj_ai.wellness.datasets download --source ppg-dalia

# Inspect raw extracted files
uv run --extra wellness python -m nasj_ai.wellness.datasets inspect --source wisdm
uv run --extra wellness python -m nasj_ai.wellness.datasets inspect --source ppg-dalia

# Import & validate public releases
uv run --extra wellness python -m nasj_ai.wellness.datasets import --source wisdm --config configs/wellness/wisdm.yaml --version v0.1.0 --seed 42
uv run --extra wellness python -m nasj_ai.wellness.datasets import --source ppg-dalia --config configs/wellness/ppg_dalia.yaml --version v0.1.0 --seed 42

# Generate offline synthetic datasets
uv run --extra wellness python -m nasj_ai.wellness.datasets generate --config configs/wellness/synthetic.yaml --output data/processed/wellness/synthetic --version v0.1.0 --seed 42

# Validate, verify checksums, and summarize
uv run --extra wellness python -m nasj_ai.wellness.datasets validate --path data/processed/wellness/activity/wisdm/v0.1.0
uv run --extra wellness python -m nasj_ai.wellness.datasets verify --path data/processed/wellness/activity/wisdm/v0.1.0
uv run --extra wellness python -m nasj_ai.wellness.datasets summary --path data/processed/wellness/activity/wisdm/v0.1.0
```
