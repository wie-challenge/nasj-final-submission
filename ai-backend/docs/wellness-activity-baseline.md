# NASJ Wellness AI — Activity Recognition Baseline & Feature Engineering (Phase 3A)

## 1. Overview & Architecture

Phase 3A establishes deterministic baselines and a reusable NumPy feature-extraction pipeline (`nasj_ai.wellness.tinyml`) on the verified `wisdm/v0.1.0` dataset (`20 Hz`, `2.0 s` windows, `40 × 6` shape).

- **Split isolation**: `load_activity_split` verifies manifest checksums and blocks `split="test"` by default so the held-out test set (8 participants, 25,630 windows) is never consulted during baseline or threshold selection.
- **Channel order**: `("accel_x_g", "accel_y_g", "accel_z_g", "gyro_x_dps", "gyro_y_dps", "gyro_z_dps")`.

## 2. Feature Schema (`v1.0.0`)

- **Core Time-Domain (68 features, `O(T)` per window)**:
  - 6 axes × 9 statistics (`mean`, `std`, `rms`, `min`, `max`, `range`, `median`, `iqr`, `mad`) = 54 features.
  - 14 magnitude features (`accel_mag_{mean,std,rms,min,max}`, `accel_dev_1g_{mean,rms,max}`, `motion_energy`, `gyro_mag_{mean,std,rms,max,iqr}`).
- **Temporal Features (`include_temporal=True`, +9 features = 77 total)**:
  - `accel_mean_abs_diff`, `gyro_mean_abs_diff`, `accel_jerk_rms_gps`, `gyro_jerk_rms_dpss`, `accel_sma`, `gyro_sma`, `accel_zcr`, `gyro_zcr`, `accel_dev_active_fraction`.
- **Optional FFT Features (`include_fft=False` by default, +6 features)**:
  - `dom_freq_hz`, `spectral_energy`, `spectral_entropy` for `accel_mag` and `gyro_mag`. Kept optional because 2s windows at 20 Hz give coarse 0.5 Hz frequency resolution and higher embedded cost.

## 3. Reference Baselines

- **Baseline A (Majority Class)**: Predicts the most frequent training label (`other`) across all 4 development classes (`walking`, `manual_work_proxy`, `stationary_proxy`, `other`).
- **Baseline B (Simulator Motion Rule)**: Reproduces `iot/simulator` (`abs(||a|| - 1.0) >= 0.1 g`) aggregated over a 2s window (`active_fraction >= 0.20` → `active_motion`, else `low_motion`; nonfinite → `unknown`).
- **Baseline C (Improved Motion Detector)**: Combines acceleration deviation fraction with gyroscope magnitude and accelerometer std, selecting the best candidate on `validation` only.

## 4. Evaluation & Domain Caveats

- **Motion-proxy mapping**: `walking` + `manual_work_proxy` → `active_motion`; `stationary_proxy` → `low_motion`; `other` is evaluated separately.
- **Important caveat**: Low wrist motion (`low_motion`) does **not** prove a woman is resting, and `manual_work_proxy` (typing, writing, folding) does not represent Tunisian artisan crafts.

## 5. Reproduction Command

```bash
cd ai-backend
uv run --extra wellness --extra mlops \
  python -m nasj_ai.wellness.tinyml.experiment \
  --config configs/wellness/activity_baseline.yaml \
  --dataset data/processed/wellness/activity/wisdm/v0.1.0
```
