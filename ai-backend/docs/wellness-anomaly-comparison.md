# NASJ Wellness AI — Phase 4C: Final Comparative Anomaly Evaluation & Research Qualification

> **Research Scope**: All anomaly detectors evaluated in Phase 4C are **research-only** (`research_only_unapproved`) on `ppg_dalia/v0.1.2`. Neither Rolling MAD nor NVIDIA Kumo-Anomaly is approved for production deployment, medical diagnosis, or wearer-facing alerts.

## 1. Frozen Evaluation Policy & Context Alignment

- **Frozen Before Test Access**: `models/artifacts/wellness/anomaly/comparison/v0.1.0_frozen_policy.json` was generated and hashed strictly before accessing `evaluation.parquet`.
- **Primary Benchmark**: Strict 4-type numerical deviations (`sudden_change`, `sustained_change`, `gradual_drift`, `isolated_spike`), evaluated separately from sensor artifacts (`motion_artifact`, `flatline`, `sensor_disconnection`), missing-data intervals (`missing_interval`), and unmodified original recordings.
- **Event Protocol**: `merge_gap = 5 s`, `post_onset_tolerance = 10 s`, strict one-to-one post-onset overlap (pre-onset flags excluded).
- **Context Policies**:
  - Causal statistical (`zscore_w120_mean`, `mad_w120_mean`): continuous `120 s` causal trailing window, reset on gaps.
  - Matched-context retrospective statistical (`retrospective_centered_mad`): centered `120 s` window `[t - 60, t + 60]` excluding `t`.
  - Kumo (`kumo_anomaly`, `nsample=5`, `seed=42`): non-overlapping `300`-row chunks (`min_segment_length=100`), splitting at invalid intervals.
- **Compute Budget**: Statistical detectors evaluated on **100%** of `evaluation` (`31,770` rows); Kumo evaluated on **100%** of the `24` controlled derivatives (`4,320` rows) plus a predeclared `1,800`-row (`600`/participant) unmodified original subset (`6,120` common-support rows total).

## 2. Security & Runtime Isolation

- Verified that `final_model.pth` (`e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5`) supports `torch.load(..., weights_only=True)`, although upstream `sdk/inference_ad.py` hardcodes `weights_only=False`.
- `phase4c.py` executes `kumo_worker.py` in an isolated subprocess with stripped environment variables (no DB URLs, credentials, or secrets).

## 3. Reproducible Commands

```bash
cd ai-backend
# 1. Expanded 3-participant calibration & freeze policy (before test access)
uv run --extra wellness --extra mlops python -m nasj_ai.wellness.anomaly.phase4c calibrate-expanded

# 2. Authorized final held-out evaluation
uv run --extra wellness --extra mlops python -m nasj_ai.wellness.anomaly.phase4c evaluate-final --allow-evaluation
```
