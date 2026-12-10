"""Qualification policy is frozen before data access; missing metrics never pass."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from nasj_ai.mlops.qualification import (
    QualificationEvidence,
    QualificationPolicy,
    abstention_metrics,
    evaluate_qualification,
    temporal_flip_rate,
)

ACCEPTED_AT = datetime(2026, 12, 1, tzinfo=UTC)
PROPOSAL = Path("configs/wellness/qualification/activity_next_proposed.json")


def _policy(**overrides: Any) -> QualificationPolicy:
    data: dict[str, Any] = {
        "policy_id": "test-policy",
        "model_family": "nasj-wellness-activity-classifier",
        "intended_use": "wearer_motion_classification_for_rest_reminders",
        "status": "accepted",
        "accepted_by": "mlops-lead-01",
        "accepted_at": ACCEPTED_AT,
        "criteria": [
            {
                "criterion_id": "macro_f1",
                "metric_path": "multiclass.macro_f1",
                "comparator": ">=",
                "threshold": 0.6,
                "rationale": "synthetic test threshold",
            },
            {
                "criterion_id": "flip_rate",
                "metric_path": "temporal.flip_rate",
                "comparator": "<=",
                "threshold": 0.2,
                "rationale": "synthetic test threshold",
            },
        ],
        "data_rules": {
            "consumed_evaluation_sets": ["wisdm_watch_activity:v0.1.1:test"],
            "min_participants": 8,
        },
    }
    data.update(overrides)
    return QualificationPolicy.model_validate(data)


def _evidence(policy: QualificationPolicy, **overrides: Any) -> QualificationEvidence:
    data: dict[str, Any] = {
        "policy_digest": policy.digest(),
        "model_name": "nasj-wellness-activity-classifier",
        "model_version": "v0.3.0",
        "model_artifact_sha256": "b" * 64,
        "evaluation_dataset_id": "nasj_bracelet_pilot:v1:test",
        "evaluation_participants": 10,
        "evaluation_data_first_accessed_at": ACCEPTED_AT + timedelta(days=1),
        "evaluation_run_id": "run-123",
        "report": {"multiclass": {"macro_f1": 0.7}, "temporal": {"flip_rate": 0.1}},
    }
    data.update(overrides)
    return QualificationEvidence.model_validate(data)


def test_independent_passing_evaluation_is_qualified_but_still_needs_approval() -> None:
    policy = _policy()
    verdict = evaluate_qualification(policy, _evidence(policy))
    assert verdict.qualified
    assert verdict.human_approval_required is True


def test_failing_and_missing_metrics_do_not_qualify() -> None:
    policy = _policy()
    flips = {"flip_rate": 0.1}
    failing = _evidence(policy, report={"multiclass": {"macro_f1": 0.5}, "temporal": flips})
    missing = _evidence(policy, report={"multiclass": {"macro_f1": 0.9}})
    nan = _evidence(
        policy, report={"multiclass": {"macro_f1": float("nan")}, "temporal": {"flip_rate": 0.1}}
    )
    boolean = _evidence(policy, report={"multiclass": {"macro_f1": True}, "temporal": flips})
    assert [r.status for r in evaluate_qualification(policy, failing).results] == ["fail", "pass"]
    statuses = [r.status for r in evaluate_qualification(policy, missing).results]
    assert statuses == ["pass", "missing"]
    for evidence in (nan, boolean):
        verdict = evaluate_qualification(policy, evidence)
        assert not verdict.qualified and verdict.results[0].status == "missing"


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"evaluation_dataset_id": "wisdm_watch_activity:v0.1.1:test"}, "already consumed"),
        (
            {"evaluation_data_first_accessed_at": ACCEPTED_AT - timedelta(hours=1)},
            "before the policy",
        ),
        ({"evaluation_participants": 3}, "participants"),
        ({"policy_digest": "c" * 64}, "different policy version"),
    ],
)
def test_protocol_violations_block_qualification(overrides: dict[str, Any], problem: str) -> None:
    policy = _policy()
    verdict = evaluate_qualification(policy, _evidence(policy, **overrides))
    assert not verdict.qualified
    assert any(problem in p for p in verdict.problems)


def test_policy_changes_after_evaluation_invalidate_evidence() -> None:
    policy = _policy()
    evidence = _evidence(policy)
    loosened = _policy(
        criteria=[
            {**c.model_dump(), "threshold": 0.1} if c.criterion_id == "macro_f1" else c.model_dump()
            for c in policy.criteria
        ]
    )
    assert not evaluate_qualification(loosened, evidence).qualified


def test_accepted_policy_requires_every_threshold_and_a_reviewer() -> None:
    with pytest.raises(ValueError):
        _policy(accepted_by=None)
    criteria = [c.model_dump() for c in _policy().criteria]
    criteria[0]["threshold"] = None
    with pytest.raises(ValueError):
        _policy(criteria=criteria)


def test_repository_proposal_is_valid_but_cannot_qualify_anything() -> None:
    proposal = QualificationPolicy.model_validate(json.loads(PROPOSAL.read_text(encoding="utf-8")))
    assert proposal.status == "proposed"
    assert all(c.threshold is None for c in proposal.criteria)
    verdict = evaluate_qualification(proposal, _evidence(proposal))
    assert not verdict.qualified
    assert "policy is not accepted by a reviewer" in verdict.problems


def test_temporal_flip_rate_ignores_session_boundaries() -> None:
    preds = ["walking", "walking", "other", "walking", "walking"]
    sessions = ["a", "a", "a", "b", "b"]
    assert temporal_flip_rate(preds, sessions) == pytest.approx(1 / 3)
    assert temporal_flip_rate(["x"], ["a"]) is None


def test_abstention_metrics() -> None:
    result = abstention_metrics(
        [0.9, 0.2, 0.8, 0.95], ["a", "b", "a", "c"], ["a", "a", "b", "c"], threshold=0.5
    )
    assert result["abstention_rate"] == pytest.approx(0.25)
    assert result["selective_accuracy"] == pytest.approx(2 / 3)
    assert abstention_metrics([], [], [], threshold=0.5)["coverage"] is None
