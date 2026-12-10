# NASJ Wellness AI — Lightweight MLP Activity Recognition (Phase 3C)

## 1. Overview & Architecture

Phase 3C trains compact ReLU Multilayer Perceptrons (`sklearn.neural_network.MLPClassifier`, Adam optimizer, multiclass softmax) on `wisdm/v0.1.0` (`109,967` train / `25,576` validation windows). All candidates stay under `10,000` trainable parameters (`1,316`–`7,636` params).

- **No internal row-level early stopping**: `early_stopping=False` so scikit-learn never leaks overlapping windows from the same participant into an internal validation split.
- **Training-only standardization**: `fit_standardizer` computes per-feature `mean` and `scale` strictly on `train` (safe `scale = 1.0` for zero-variance features) and saves them in `scaler_parameters.json` and `network_parameters.npz`.

## 2. Candidate Search & Class Imbalance

10 bounded candidates in `configs/wellness/activity_mlp.yaml` compare:
- Architectures: `[16]`, `[32]`, `[32, 16]`, `[64, 32]`, `[64, 32, 16]` on 77 features, plus `[32, 16]` on 68 core features.
- Imbalance: unweighted vs `sample_weight` balanced inverse-frequency weights computed strictly from training labels.
- L2 regularization (`alpha`: `0.0001` vs `0.001`) and multi-seed sensitivity (`seeds = 42, 7, 123`) on selected winners.

## 3. Portable Reference Inference & Artifact Packaging

`numpy_mlp_forward` implements the exact `standardize -> ReLU dense -> softmax` forward pass using numeric-only `network_parameters.npz` (`allow_pickle=False`) and verifies parity (`max_abs_prob_diff <= 1e-5`) against `MLPClassifier`. In future embedded export, standardization `(x - mean) / scale` can be folded directly into the first dense layer's weights and biases.

## 4. Reproduction Command

```bash
cd ai-backend
uv run --extra wellness --extra mlops --extra training \
  python -m nasj_ai.wellness.tinyml.mlp_training \
  --config configs/wellness/activity_mlp.yaml \
  --dataset data/processed/wellness/activity/wisdm/v0.1.0
```
