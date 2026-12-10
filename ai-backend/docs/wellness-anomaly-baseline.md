# NASJ Wellness AI — Phase 4A: Statistical Time-Series Anomaly Detection

> **Research Scope**: All anomaly detectors in Phase 4A are **research-only** (`research_only_unapproved`) on `ppg_dalia/v0.1.2`. Flags on unmodified public recordings are background flags, not medical diagnoses, stress, or fatigue indicators.

## 1. Approved Dataset & Feature Allowlist

- **Dataset**: `ppg_dalia_physiological:v0.1.2:b19d82711290` (UCI #495, CC BY 4.0, 1 Hz causal normalization, ACC in `g` without division by 64).
- **Splits**: `reference` (9 participants, 74,436 rows), `calibration` (3 participants, 27,508 rows), `evaluation` (3 participants, 31,770 rows — **strictly reserved for Phase 4C**).
- **Approved Features**: `motion_energy` (`g_rms_deviation`) and `eda_us` (`µS`).
- **Excluded**: `heart_rate_est_bpm` (17.30 BPM MAE), `reference_hr_bpm`, `ppg_bvp_rms`, identifiers, and annotations.

## 2. Causal Preprocessing, Quality Handling & Detectors

- **Quality States**: `valid`, `missing_data`, `nonfinite`, `invalid_timestamp`, `sensor_disconnection`, `flatline`, `unsupported_channel_combination`, `insufficient_history`.
- **Causality**: All online detectors score observation `t` strictly using state from `[t - W, t - 1]` *before* updating state with `t`, resetting at sequence boundaries and timestamp gaps (`dt != 1000 ms`).
- **Detectors**:
  - `rolling_zscore`: Causal rolling mean and population std (`W in {30, 60, 120}s`, `max`/`mean` agg).
  - `rolling_mad`: Causal rolling median and scaled MAD (`1.4826 * MAD`).
  - `ewma_residual`: Causal EWMA mean & variance (`alpha in {0.05, 0.1, 0.2}`).
  - `multivariate_mahalanobis`: Regularized covariance (`cov_reg=1e-3`) fitted strictly on `reference` participants.

## 3. Phase 4B Preparation — NVIDIA Kumo Anomaly Requirements

From official NVIDIA documentation (`https://docs.nvidia.com/sdgm/structured-data-models/models/kumo-anomaly` and `https://huggingface.co/nvidia/Kumo-Anomaly`):

- **Model**: `nvidia/Kumo-Anomaly` (foundation time-series anomaly detector; verify exact checkpoint revision, license terms, and SDK version in Phase 4B).
- **Environment**: Python `>=3.10`, PyTorch with CUDA GPU recommended (CPU fallback latency/memory to be benchmarked; do **not** assume Felcloud VPS has a CUDA GPU).
- **Input / Context**: Supports multivariate/univariate continuous time series; verify supported context lengths, minimum channels, missing-data/NaN handling, and per-series normalization requirements in Phase 4B.
- **Evaluation Compatibility**: Common `DetectorScoreOutput` (`per_channel_scores`, `combined_score`, `score_available`, `execution_mode`) supports both `causal_online` and `retrospective_batch` modes so Kumo can be evaluated fairly without forcing it into a streaming contract before SDK verification.
- **Note**: Kumo SDK and weights were **not** installed or downloaded in Phase 4A.

## 4. Reproducible Command

```bash
uv run --extra wellness --extra mlops \
  python -m nasj_ai.wellness.anomaly.experiment \
  --config configs/wellness/anomaly_baseline.yaml \
  --dataset data/processed/wellness/physiological/ppg_dalia/v0.1.2
```
