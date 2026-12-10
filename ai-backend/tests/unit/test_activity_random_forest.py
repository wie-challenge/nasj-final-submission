import numpy as np
import pytest
from pydantic import ValidationError

from nasj_ai.wellness.tinyml.random_forest import (
    RandomForestCandidateConfig,
    RandomForestTrainingConfig,
    evaluate_common_motion_projection,
    evaluate_confidence_rejection,
    train_random_forest,
)


def test_rf_config_validation() -> None:
    cand = RandomForestCandidateConfig(
        run_name="test-rf",
        n_estimators=10,
        max_depth=5,
        class_weight="balanced",
    )
    cfg = RandomForestTrainingConfig(
        confidence_thresholds=[0.5],
        candidates=[cand],
    )
    assert cfg.n_jobs == 4

    with pytest.raises(ValidationError):
        RandomForestCandidateConfig(run_name="bad", n_estimators=0)


def test_train_rf_determinism_and_class_weights() -> None:
    rng = np.random.default_rng(42)
    X = rng.normal(size=(40, 10))
    y = ["walking"] * 10 + ["manual_work_proxy"] * 10 + ["stationary_proxy"] * 10 + ["other"] * 10
    cand = RandomForestCandidateConfig(
        run_name="det-rf",
        n_estimators=10,
        max_depth=4,
        class_weight="balanced",
    )
    clf1, _ = train_random_forest(X, y, cand, seed=42, n_jobs=1)
    clf2, _ = train_random_forest(X, y, cand, seed=42, n_jobs=1)
    assert list(clf1.predict(X)) == list(clf2.predict(X))


def test_common_motion_projection_handles_abstentions_honestly() -> None:
    y_true = ["walking", "manual_work_proxy", "stationary_proxy", "other"]
    y_pred = ["walking", "other", "stationary_proxy", "walking"]
    proj = evaluate_common_motion_projection(y_true, y_pred)
    # manual_work_proxy predicted as 'other' -> abstention (1/3 eligible)
    assert proj["eligible_total"] == 3
    assert proj["accepted_total"] == 2
    assert proj["abstention_rate"] == pytest.approx(1 / 3, abs=1e-5)
    assert proj["active_motion_recall_full"] == 0.5
    assert proj["active_motion_recall_accepted"] == 1.0
    assert proj["manual_work_abstention_rate"] == 1.0
    assert proj["manual_work_false_low_motion_rate_full"] == 0.0
    assert proj["manual_work_false_low_motion_rate_accepted"] == 0.0
    assert proj["correct_prediction_coverage"] == pytest.approx(2 / 3, abs=1e-5)
    assert proj["other_class_breakdown"]["active_motion"] == 1.0


def test_confidence_rejection_curve() -> None:
    probs = np.array([[0.9, 0.1], [0.55, 0.45]])
    classes = ["walking", "other"]
    y_true = ["walking", "other"]
    res = evaluate_confidence_rejection(probs, classes, y_true, [0.5, 0.8])
    assert res[0]["coverage"] == 1.0
    assert res[1]["coverage"] == 0.5
    assert res[1]["rejection_rate"] == 0.5
