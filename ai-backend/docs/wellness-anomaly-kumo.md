# NASJ Wellness AI — Phase 4B: NVIDIA Kumo-Anomaly Integration

> **Research Scope**: `nvidia/Kumo-Anomaly` is a **pretrained** conditional diffusion foundation model evaluated on `ppg_dalia/v0.1.2` for research only (`research_only_unapproved`). It is **not** fine-tuned on physiological data, **not** deployed to production, and **not** used for wearer-facing alerts.

## 1. Official Source & Provenance

- **SDK**: `https://github.com/NVIDIA/Kumo-TS` (`Kumo-Anomaly`, `kumo-anomaly==1.0.1`, pinned commit `ad459475d1302fc8365e7117e39837a8ecb6a7e3`, Apache 2.0).
- **Checkpoint**: `https://huggingface.co/nvidia/Kumo-Anomaly` (revision `5724bc9d0459c1cc8b114a67288925298ed380c8`, Apache 2.0):
  - `final_model.pth`: `29,600,287` bytes (`2,439,169` parameters, `target_dim=40`, 6 diffusion layers, 128 channels, 8 heads, 500 diffusion steps, DPM-Solver++ 20 steps), SHA-256 `e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5`.
  - `curriculum_medium.yaml`: `2,796` bytes, SHA-256 `55126057a54e61f949d395d1d6e7d635ddb988e3273f4c23e120a3c30d833ffa`.
- **Deserialization Note**: Upstream `sdk/inference_ad.py` calls `torch.load(..., map_location="cpu", weights_only=False)`. To isolate this and avoid `numpy<2` vs `numpy>=2` conflicts with Nasouj, Kumo runs exclusively in `ai-backend/research/kumo/`.

## 2. Isolated Environment & CPU Inference

```bash
cd ai-backend/research/kumo
uv sync --python 3.12
```

- Core `ai-backend/` wheel remains completely independent of `torch` and `kumo-anomaly`.
- Host hardware audit: 12th Gen Intel Core i5-12450H (12 logical CPUs), 15 GiB RAM, NVML driver/library mismatch (`cuda_available: False`), so inference runs on CPU (`torch==2.7.1+cpu`).

## 3. Temporal Context Semantics & Quality Handling

- **Execution Mode**: `retrospective_batch` (NOT `causal_online`). Modifying future observations (`t >= 200`) changed earlier reconstruction MAE scores (`t < 150`) by `0.1238` due to sequence-level scaling and bidirectional Transformer attention over 100-step windows.
- **Missing/Invalid Data**: Upstream `inference_ad.py` replaces `NaN` with `0.0`. `KumoAnomalyAdapter` prevents this by running `assess_sequence_quality(...)` first, splitting sequences at invalid/missing/flatline/disconnected intervals, scoring only contiguous valid segments (`>= 100` rows), and marking excluded points `score_available=False`.

## 4. Reproducible Command

```bash
cd ai-backend
uv run --extra wellness --extra mlops \
  python -m nasj_ai.wellness.anomaly.kumo_experiment \
  --config configs/wellness/anomaly_kumo.yaml \
  --dataset data/processed/wellness/physiological/ppg_dalia/v0.1.2
```

## 5. Calibration and final held-out results are distinct

The frozen Kumo threshold `0.6591` was selected on calibration participants only. The calibration
report records point F1 `0.301170`, strict event recall `0.666667` (8/12), and `56.187` background
flags/hour against the calibration budget of 60/hour. Those values describe threshold selection;
they are not final held-out results.

On the separate final evaluation split, the fixed-threshold Kumo report records strict numerical
point F1 `0.070053`, strict event recall `0.666667` (8/12), and `44.073` background points/hour on
unmodified sequences. The MAD comparator has strict numerical point F1 `0.071563` and event recall
`0.25` (3/12); its flagged rate on the full split must be read from the report's separate full-split
analysis, not inferred from calibration. The final evaluation remains a research comparison and
does not establish suitability for live use.

Machine-readable evidence is under `models/artifacts/wellness/anomaly/comparison/v0.1.0/` when
the ignored local artifacts are available: `calibration_report.json`,
`final_evaluation_report.json`, and `qualification_report.json`. The qualification report retains
its conditional/partial status; this is not an operational approval.
