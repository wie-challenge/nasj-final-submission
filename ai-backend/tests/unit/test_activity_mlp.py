import numpy as np
import pytest
from pydantic import ValidationError

from nasj_ai.wellness.tinyml.mlp import (
    MLPCandidateConfig,
    apply_standardizer,
    compute_balanced_sample_weights,
    compute_mlp_complexity,
    fit_standardizer,
    train_mlp,
    verify_portable_parity,
)


def test_mlp_config_and_standardizer_zero_variance() -> None:
    cand = MLPCandidateConfig(run_name="test-mlp", hidden_layer_sizes=[32, 16], max_iter=30)
    assert cand.hidden_layer_sizes == [32, 16]

    with pytest.raises(ValidationError):
        MLPCandidateConfig(run_name="bad", hidden_layer_sizes=[], max_iter=30)

    X = np.array([[1.0, 5.0], [3.0, 5.0], [5.0, 5.0]], dtype=np.float64)
    mean, scale = fit_standardizer(X)
    assert scale[1] == 1.0  # Zero-variance column handled safely
    scaled = apply_standardizer(X, mean, scale)
    assert np.all(np.isfinite(scaled))
    assert np.allclose(scaled[:, 1], 0.0)


def test_mlp_deterministic_training_sample_weights_and_portable_parity() -> None:
    rng = np.random.default_rng(42)
    X_raw = rng.normal(loc=2.0, scale=1.5, size=(60, 12))
    y = ["walking"] * 10 + ["manual_work_proxy"] * 15 + ["stationary_proxy"] * 10 + ["other"] * 25
    sw, counts, weights = compute_balanced_sample_weights(y)
    assert counts["walking"] == 10
    assert weights["walking"] > weights["other"]

    mean, scale = fit_standardizer(X_raw)
    X_scaled = apply_standardizer(X_raw, mean, scale)

    cand = MLPCandidateConfig(
        run_name="det-mlp",
        hidden_layer_sizes=[16, 8],
        max_iter=40,
        batch_size=16,
    )
    clf1, _ = train_mlp(X_scaled, y, cand, seed=42, sample_weight=sw)
    clf2, _ = train_mlp(X_scaled, y, cand, seed=42, sample_weight=sw)
    assert list(clf1.predict(X_scaled)) == list(clf2.predict(X_scaled))

    comp = compute_mlp_complexity(clf1, serialized_bytes=1024, X_val_scaled=X_scaled)
    # 12*16+16 + 16*8+8 + 8*4+4 = 208 + 136 + 36 = 380
    assert comp["trainable_parameters"] == 380

    parity = verify_portable_parity(clf1, X_raw, mean=mean, scale=scale)
    assert parity["passed"] is True
    assert parity["prediction_agreement"] == 1.0
