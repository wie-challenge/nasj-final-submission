# NASJ Wellness AI — Random Forest Activity Recognition (Phase 3B)

## 1. Overview

Phase 3B trains and evaluates bounded Random Forest candidates on `wisdm/v0.1.0` (`35` train participants / `109,967` windows; `8` validation participants / `25,576` windows). The held-out test split (`8` participants / `25,630` windows) remains untouched.

## 2. Dependency Isolation & Feature Sets

- `scikit-learn` and `joblib` are isolated in `[project.optional-dependencies] training` in `pyproject.toml`, keeping the core Nasouj wheel free of ML training dependencies.
- **Feature Set A (Core)**: 68 time-domain features (`include_temporal_features=false`).
- **Feature Set B (Core + Temporal)**: 77 features (`include_temporal_features=true`).

## 3. Candidate Search, Imbalance & Selection Policy

- **Class Imbalance**: Compares unweighted (`class_weight=null`) vs `class_weight="balanced"` (applied strictly during training; validation is never rebalanced).
- **Primary Selection Metric**: `validation/macro_f1`.
- **Dual Selection**: Retains (1) **Best Overall** (`best_overall`) and (2) **Best Compact** (`best_compact`, constrained to `total_nodes <= 30,000` and `serialized_joblib_bytes <= 5,000,000`).

## 4. Artifact Packaging & Security

Selected development models are saved atomically under `models/artifacts/wellness/activity/random_forest/<version>/` (Git-ignored) with `model.joblib`, `manifest.json`, `feature_schema.json`, `label_mapping.json`, `training_config.json`, `evaluation_report.json`, and `model_card.md`. Checksums detect corruption only and do not constitute cryptographic authentication; load only trusted pipeline artifacts.

## 5. Reproduction Command

```bash
cd ai-backend
uv run --extra wellness --extra mlops --extra training \
  python -m nasj_ai.wellness.tinyml.training \
  --config configs/wellness/activity_random_forest.yaml \
  --dataset data/processed/wellness/activity/wisdm/v0.1.0
```
