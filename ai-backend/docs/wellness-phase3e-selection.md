# NASJ Wellness AI — Phase 3E: Comparative Model Selection & Final Held-Out Evaluation

> **Qualification Scope**: The selected model (`activity-mlp-compact-l2-v1`, packaged at `models/artifacts/wellness/activity/selected/v0.2.0`) is qualified **at most for WISDM-based prototype research**. It is **not** validated for real Tunisian artisan activity recognition, physical ESP32-S3 / MPU6050 hardware, or real-world rest-reminder effectiveness.

## 1. Why Phase 3D (1D-CNN) Was Deferred

Compact MLP candidates (`77 -> 32 -> 16 -> 4`, `3,092` parameters, `12.37 KB` FP32 / `~3.25 KB` INT8+INT32) already achieved strong validation balanced accuracy (`0.8255`) and manual-work recall (`0.7977`) with deterministic feature extraction and sub-millisecond host inference. Developing a 1D-CNN before exhausting comparative selection and held-out qualification of the frozen RF and MLP candidates would add architectural complexity without an established need.

## 2. Dataset Integrity & Entry Gates

- **Original release**: `wisdm_watch_activity:v0.1.0:bca9d92a95d0` (`data/processed/wellness/activity/wisdm/v0.1.0/`).
  - Splits: `train` (35 participants, 109,967 windows), `validation` (8 participants, 25,576 windows), `test` (8 participants, 25,630 windows).
  - Zero participant overlap across splits; `40 x 6` shape at `20 Hz` (`accel_x_g, accel_y_g, accel_z_g, gyro_x_dps, gyro_y_dps, gyro_z_dps`).
  - **Metadata Integrity Gap Resolved**: `v0.1.0/manifest.json` only listed `train.parquet`, `validation.parquet`, and `test.parquet` in `file_checksums`, omitting the 4 JSON metadata files (`label_mapping.json`, `participant_splits.json`, `preprocessing_config.json`, `quality_report.json`).
  - **Immutable Successor Published**: `wisdm_watch_activity:v0.1.1:44bc79d8629e` (`data/processed/wellness/activity/wisdm/v0.1.1/`) includes all 7 file SHA-256 checksums without altering any underlying logical samples, labels, or participant assignments (`v0.1.0` was left unmodified, and prior experiments remain valid).
- **Pre-test MLflow Lineage**: All 23 prior runs in `nasj/wellness/activity-recognition` were verified to have zero `test/*` metrics or `allow_test=true` parameters.

## 3. Candidate Artifact Recovery & Verification

- **Candidate A (`activity-rf-balanced-v1`, `81790959d89d4774b12d15cee9104bb8`)**: Recovered from `models/artifacts/wellness/activity/random_forest/v0.1.0-best-overall`.
- **Candidate B (`activity-rf-tiny-25-v1`, `664b0a15713a4e738d3638092de1e0bf`)**: Recovered from `models/artifacts/wellness/activity/random_forest/v0.1.0-best-compact`.
- **Candidate C (`activity-mlp-compact-unweighted-v1`, `7ad60494f3ad40409e364d6d41993866`)**: Recovered from `models/artifacts/wellness/activity/mlp/v0.1.0-best-overall` (note: `v0.1.0-best-compact` was an identical copy of Candidate C).
- **Candidate D (`activity-mlp-compact-l2-v1`, original `bae187cc14c74d0fab4f36d285ac783f`)**: Not packaged previously; reproduced with exact original config (`[32, 16]`, `alpha=0.001`, `use_sample_weight=True`, `seed=42`). Logged as MLflow run `c8874ab95fde4692b72408235b34fdd1` (`activity-mlp-compact-l2-v1-repro`), matching original validation macro F1 (`0.748455`) and balanced accuracy (`0.825524`) bit-for-bit.
- **Candidate E (`activity-mlp-minimal-v1`, original `3a25dbd745ab4e2ba77246a9428b974b`)**: Not packaged previously; reproduced with exact original config (`[16]`, `alpha=0.0001`, `use_sample_weight=True`, `seed=42`). Logged as MLflow run `8f082ac5b4f34056beb5dcb1e47c04b8` (`activity-mlp-minimal-v1-repro`), matching original validation macro F1 (`0.731625`) and balanced accuracy (`0.816784`) bit-for-bit.

## 4. Revised Application-Oriented Selection Policy (Frozen Before Test Access)

Revised from Phase 3B/3C macro-F1-only selection to weight manual-work recall, stationary recall, balanced accuracy, worst-participant F1, false-low-motion rate, prediction coverage, model complexity, and TinyML feasibility.

- **Primary Candidate**: **Candidate D (`activity-mlp-compact-l2-v1`)** — highest validation balanced accuracy (`0.825524`), highest validation motion-proxy balanced accuracy (`0.802135`), strong manual-work recall (`0.797655`) and stationary recall (`0.757725`), strong worst-participant F1 (`0.654387`), low manual-work false-low-motion rate (`0.024150`), and compact size (`3,092` params).
- **Macro-F1 Reference**: Candidate C (`activity-mlp-compact-unweighted-v1`, seed sensitivity across seeds 42/7/123: `0.7791`, `0.7722`, `0.7659`, mean `0.7724`, std `0.0054`).
- **Resource-Constrained Alternative**: Candidate E (`activity-mlp-minimal-v1`, `1,316` params).
- **Confidence-Rejection Policy**: Frozen at `threshold = 0.0` (no-rejection reference) from validation sweep (`0.0` preserves 100% coverage without inflating accepted-only accuracy).
- **Frozen Selection Record**: `models/artifacts/wellness/activity/phase3e_reports/model_selection.json` (SHA-256 `d583111c688c315cb29694fe58e34dacfe6f0e8886d73d9f1b4d9aeff8241c8f`).

## 5. Held-Out Test Results (`wisdm/v0.1.1`, 25,630 windows, 8 participants)

| Candidate | Test Macro F1 | Test Bal Acc | Test Manual-Work Rec | Test Stationary Rec | Worst-Part F1 | Motion-Proj Bal Acc (Full) |
|---|---:|---:|---:|---:|---:|---:|
| Candidate A (RF Overall) | 0.773677 | 0.838534 | 0.862360 | 0.774499 | 0.571903 | 0.827120 |
| Candidate B (RF Compact) | 0.713287 | 0.833752 | 0.855571 | 0.811732 | 0.537846 | 0.852144 |
| Candidate C (MLP Unweighted) | 0.796308 | 0.793646 | 0.852762 | 0.728135 | 0.602456 | 0.773302 |
| **Candidate D (MLP Weighted L2 — Primary)** | **0.734427** | **0.846220** | **0.864934** | **0.852828** | **0.514270** | **0.879012** |
| Candidate E (MLP Minimal) | 0.717733 | 0.843807 | 0.846442 | 0.856691 | 0.553162 | 0.876906 |
| Deterministic (`combined_005g_gyro10`) | N/A | N/A | N/A | N/A | N/A | 0.864264 |

- **Primary Acceptance**: All 6 pre-frozen acceptance/failure criteria passed (`min_test_macro_f1 >= 0.65`, `min_test_balanced_accuracy >= 0.70`, `min_test_manual_work_recall >= 0.65`, `min_test_worst_participant_macro_f1 >= 0.45`, `val->test macro F1 delta = -0.014028`, `manual_work_false_low_motion_rate = 0.062968 <= 0.25`).
- **Participant Bootstrap 95% CI (Candidate D, 8 test participants)**: Macro F1 `[0.652687, 0.813556]`, Balanced Accuracy `[0.785, ...]` (wide due to `N=8` held-out subjects).

## 6. Portable Inference, Packaging & Registry

- **Portable NumPy Parity**: `max_abs_prob_diff = 0.0` across synthetic and real validation fixtures; non-finite inputs raise `ValueError`; zero-variance inputs standardize cleanly.
- **Packaged Bundle**: `models/artifacts/wellness/activity/selected/v0.2.0/` (11 files, `manifest.json` SHA-256 `b4ac69221859cdfcd8476d46d8a5584569d5acc35a2820dc124ad77c66b81e7b`, `pickle_allowed: false`).
- **MLflow Registry**: `nasj-wellness-activity-classifier` v1 (`alias: prototype-candidate`, `nasj.lifecycle: evaluated`, `nasj.approval_status: development_only_unapproved`).

## 7. Remaining Work for Phase 3F (Embedded Optimization)

1. INT8 post-training quantization / QAT verification against `golden_fixtures.json`.
2. TFLite Micro / ESP-DL C++ implementation of 77-feature extraction + MLP inference.
3. Physical ESP32-S3 / MPU6050 flash, RAM, latency, and power benchmarking.
4. Real Tunisian artisan craft data collection and clinical/ergonomic validation of rest-reminder logic.
