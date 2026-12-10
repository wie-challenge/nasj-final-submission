"""Lightweight MLP training, training-only standardization, complexity, and NumPy parity."""

from __future__ import annotations

import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from pydantic import Field
from sklearn.neural_network import MLPClassifier

from nasj_ai.schemas.common import StrictModel


class MLPCandidateConfig(StrictModel):
    """Architecture and training hyperparameters for one compact MLP candidate."""

    run_name: str = Field(min_length=1, max_length=128)
    hidden_layer_sizes: list[int] = Field(min_length=1, max_length=5)
    learning_rate_init: float = Field(default=0.001, gt=0.0, le=0.1)
    batch_size: int = Field(default=256, ge=16, le=4096)
    alpha: float = Field(default=0.0001, ge=0.0, le=1.0)
    max_iter: int = Field(default=120, ge=10, le=500)
    use_sample_weight: bool = True
    include_temporal_features: bool = True


class MLPTrainingConfig(StrictModel):
    """Full configuration for Phase 3C bounded MLP training."""

    experiment_name: str = Field(default="nasj/wellness/activity-recognition", min_length=1)
    tracking_uri: str = Field(default="http://127.0.0.1:5000", min_length=5)
    seed: int = Field(default=42, ge=0)
    sensitivity_seeds: list[int] = Field(default_factory=lambda: [7, 123])
    sampling_frequency_hz: float = Field(default=20.0, gt=0.0, le=1000.0)
    window_length: int = Field(default=40, ge=2, le=2000)
    artifact_output_dir: str = Field(default="models/artifacts/wellness/activity/mlp", min_length=1)
    artifact_version: str = Field(default="v0.1.0", min_length=1, max_length=32)
    confidence_thresholds: list[float] = Field(min_length=1)
    compact_max_params: int = Field(default=3500, ge=100)
    candidates: list[MLPCandidateConfig] = Field(min_length=1)


def load_mlp_training_config(path: Path) -> MLPTrainingConfig:
    """Load MLPTrainingConfig from YAML."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return MLPTrainingConfig.model_validate(raw)


def fit_standardizer(X_train: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fit mean and std strictly on training features, handling zero-variance safely."""
    if not np.all(np.isfinite(X_train)):
        raise ValueError("X_train contains nonfinite values")
    mean = np.mean(X_train, axis=0, dtype=np.float64)
    std = np.std(X_train, axis=0, dtype=np.float64)
    scale = np.where(std > 1e-12, std, 1.0)
    return mean, scale


def apply_standardizer(X: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """Standardize features using pre-fitted training mean and scale."""
    if not np.all(np.isfinite(X)):
        raise ValueError("Input features contain nonfinite values")
    return np.asarray((X - mean) / scale, dtype=np.float64)


def compute_balanced_sample_weights(
    y_train: list[str],
) -> tuple[np.ndarray, dict[str, int], dict[str, float]]:
    """Compute inverse-frequency balanced sample weights strictly from training labels."""
    counts = Counter(y_train)
    n_samples = len(y_train)
    n_classes = len(counts)
    class_weights = {cls: n_samples / (n_classes * cnt) for cls, cnt in sorted(counts.items())}
    sample_weights = np.array([class_weights[lbl] for lbl in y_train], dtype=np.float64)
    return (
        sample_weights,
        dict(sorted(counts.items())),
        {k: round(v, 6) for k, v in class_weights.items()},
    )


def train_mlp(
    X_train_scaled: np.ndarray,
    y_train: list[str],
    candidate: MLPCandidateConfig,
    *,
    seed: int,
    sample_weight: np.ndarray | None = None,
) -> tuple[MLPClassifier, float]:
    """Train a deterministic ReLU MLPClassifier without internal row-level validation splits."""
    clf = MLPClassifier(
        hidden_layer_sizes=tuple(candidate.hidden_layer_sizes),
        activation="relu",
        solver="adam",
        alpha=candidate.alpha,
        batch_size=candidate.batch_size,
        learning_rate_init=candidate.learning_rate_init,
        max_iter=candidate.max_iter,
        shuffle=True,
        random_state=seed,
        tol=1e-4,
        early_stopping=False,
        n_iter_no_change=15,
    )
    t0 = time.perf_counter()
    if sample_weight is not None:
        clf.fit(X_train_scaled, y_train, sample_weight=sample_weight)
    else:
        clf.fit(X_train_scaled, y_train)
    duration_s = time.perf_counter() - t0
    return clf, duration_s


def compute_mlp_complexity(
    clf: MLPClassifier,
    *,
    serialized_bytes: int,
    X_val_scaled: np.ndarray,
) -> dict[str, Any]:
    """Compute exact parameter counts, MACs, storage estimates, and host latency."""
    weight_count = int(sum(w.size for w in clf.coefs_))
    bias_count = int(sum(b.size for b in clf.intercepts_))
    total_params = weight_count + bias_count
    macs = int(sum(w.shape[0] * w.shape[1] for w in clf.coefs_))

    t_b0 = time.perf_counter()
    _ = clf.predict(X_val_scaled)
    batch_ms = ((time.perf_counter() - t_b0) * 1000.0) / max(1, len(X_val_scaled))

    sample = X_val_scaled[:1]
    t_s0 = time.perf_counter()
    for _ in range(100):
        _ = clf.predict(sample)
    single_ms = ((time.perf_counter() - t_s0) * 1000.0) / 100.0

    return {
        "n_dense_layers": len(clf.coefs_),
        "hidden_layer_sizes": list(clf.hidden_layer_sizes),
        "weight_count": weight_count,
        "bias_count": bias_count,
        "trainable_parameters": total_params,
        "macs_per_inference": macs,
        "float32_param_bytes": total_params * 4,
        "estimated_int8_weight_plus_int32_bias_bytes": weight_count + bias_count * 4,
        "serialized_joblib_bytes": serialized_bytes,
        "n_iter": int(clf.n_iter_),
        "final_loss": round(float(clf.loss_), 6),
        "batch_inference_ms_per_window": round(batch_ms, 6),
        "single_window_inference_ms": round(single_ms, 6),
    }


def numpy_mlp_forward(
    X_raw: np.ndarray,
    *,
    mean: np.ndarray,
    scale: np.ndarray,
    coefs: list[np.ndarray],
    intercepts: list[np.ndarray],
) -> np.ndarray:
    """Portable NumPy reference forward pass: standardize -> ReLU dense layers -> softmax."""
    h = apply_standardizer(X_raw, mean, scale)
    for w, b in zip(coefs[:-1], intercepts[:-1], strict=True):
        h = np.maximum(0.0, h @ w + b)
    logits = h @ coefs[-1] + intercepts[-1]
    shifted = logits - np.max(logits, axis=1, keepdims=True)
    exp_z = np.exp(shifted)
    return np.asarray(exp_z / np.sum(exp_z, axis=1, keepdims=True), dtype=np.float64)


def verify_portable_parity(
    clf: MLPClassifier,
    X_raw: np.ndarray,
    *,
    mean: np.ndarray,
    scale: np.ndarray,
    max_prob_tol: float = 1e-5,
) -> dict[str, Any]:
    """Verify portable NumPy forward pass matches scikit-learn MLPClassifier probabilities."""
    X_scaled = apply_standardizer(X_raw, mean, scale)
    sk_probs = np.asarray(clf.predict_proba(X_scaled), dtype=np.float64)
    np_probs = numpy_mlp_forward(
        X_raw,
        mean=mean,
        scale=scale,
        coefs=[np.asarray(w, dtype=np.float64) for w in clf.coefs_],
        intercepts=[np.asarray(b, dtype=np.float64) for b in clf.intercepts_],
    )
    max_diff = float(np.max(np.abs(sk_probs - np_probs)))
    sk_pred = np.argmax(sk_probs, axis=1)
    np_pred = np.argmax(np_probs, axis=1)
    disagreements = int(np.sum(sk_pred != np_pred))
    agreement = float(np.mean(sk_pred == np_pred))
    if max_diff > max_prob_tol:
        raise AssertionError(
            f"Portable parity check failed: max_abs_prob_diff={max_diff} > {max_prob_tol}"
        )
    return {
        "samples_checked": int(len(X_raw)),
        "max_abs_prob_diff": max_diff,
        "prediction_agreement": round(agreement, 6),
        "disagreement_count": disagreements,
        "tolerance": max_prob_tol,
        "passed": True,
    }
