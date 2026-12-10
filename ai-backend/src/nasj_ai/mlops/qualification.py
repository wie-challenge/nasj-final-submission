"""Model qualification policies and verdicts (M04), separate from approval and deployment.

Order of events this module enforces:

1. A policy (criteria, thresholds, evaluation-data rules) is written and accepted by a reviewer.
   Its canonical digest freezes it. Thresholds left ``null`` keep it a proposal.
2. Only then is new, independent evaluation data accessed. The evidence records when, and which
   policy digest it was evaluated under.
3. ``evaluate_qualification`` compares the evaluation report with the policy. Any missing or
   non-finite metric fails its criterion. Datasets already consumed by an earlier evaluation
   cannot qualify a model.

A ``qualified`` verdict is not an approval. Approval is a separate, signed human decision
(``nasj_ai.mlops.release``), and deployment is a separate activation step.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from typing import Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from nasj_ai.schemas.common import Identifier, StrictModel

Comparator = Literal[">=", "<="]
CriterionStatus = Literal["pass", "fail", "missing"]


class Criterion(StrictModel):
    criterion_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_]+$")
    metric_path: str = Field(min_length=1, max_length=200, description="Dotted path in report")
    comparator: Comparator
    threshold: float | None = Field(description="None while the reviewer has not decided")
    rationale: str = Field(min_length=1, max_length=500)


class EvaluationDataRules(StrictModel):
    subject_level_separation: Literal[True] = True
    session_leakage_checked: Literal[True] = True
    consumed_evaluation_sets: tuple[str, ...] = Field(
        description="Dataset ids whose held-out split was already used; they cannot qualify"
    )
    min_participants: int = Field(ge=1)


class QualificationPolicy(StrictModel):
    schema_version: Literal["nasj.qualification-policy/1"] = "nasj.qualification-policy/1"
    policy_id: str = Field(min_length=1, max_length=128)
    model_family: str = Field(min_length=1, max_length=128)
    intended_use: str = Field(min_length=1, max_length=128)
    status: Literal["proposed", "accepted"]
    accepted_by: Identifier | None = None
    accepted_at: AwareDatetime | None = None
    criteria: tuple[Criterion, ...] = Field(min_length=1)
    data_rules: EvaluationDataRules

    @model_validator(mode="after")
    def _accepted_policies_are_complete(self) -> Self:
        ids = [c.criterion_id for c in self.criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("criterion_id values must be unique")
        if self.status == "accepted":
            undecided = [c.criterion_id for c in self.criteria if c.threshold is None]
            if undecided:
                raise ValueError(f"Accepted policy has undecided thresholds: {undecided}")
            if self.accepted_by is None or self.accepted_at is None:
                raise ValueError("Accepted policy needs accepted_by and accepted_at")
        return self

    def digest(self) -> str:
        payload = json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class QualificationEvidence(StrictModel):
    policy_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_name: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=32)
    model_artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evaluation_dataset_id: str = Field(min_length=1, max_length=128)
    evaluation_participants: int = Field(ge=0)
    evaluation_data_first_accessed_at: AwareDatetime
    evaluation_run_id: str = Field(min_length=1, max_length=64)
    report: dict[str, object]


class CriterionResult(StrictModel):
    criterion_id: str
    status: CriterionStatus
    observed: float | None
    comparator: Comparator
    threshold: float | None


class QualificationVerdict(StrictModel):
    qualified: bool
    policy_id: str
    policy_digest: str
    model_name: str
    model_version: str
    model_artifact_sha256: str
    results: tuple[CriterionResult, ...]
    problems: tuple[str, ...]
    human_approval_required: Literal[True] = True


def _lookup(report: Mapping[str, object], path: str) -> float | None:
    node: object = report
    for part in path.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    if isinstance(node, bool) or not isinstance(node, int | float):
        return None
    value = float(node)
    return value if math.isfinite(value) else None


def evaluate_criteria(
    policy: QualificationPolicy, report: Mapping[str, object]
) -> tuple[CriterionResult, ...]:
    """Compare observations without asserting eligibility or independent evaluation."""
    results: list[CriterionResult] = []
    for criterion in policy.criteria:
        observed = _lookup(report, criterion.metric_path)
        status: CriterionStatus
        if observed is None or criterion.threshold is None:
            status = "missing"
        elif criterion.comparator == ">=":
            status = "pass" if observed >= criterion.threshold else "fail"
        else:
            status = "pass" if observed <= criterion.threshold else "fail"
        results.append(
            CriterionResult(
                criterion_id=criterion.criterion_id,
                status=status,
                observed=observed,
                comparator=criterion.comparator,
                threshold=criterion.threshold,
            )
        )
    return tuple(results)


def evaluate_qualification(
    policy: QualificationPolicy, evidence: QualificationEvidence
) -> QualificationVerdict:
    problems: list[str] = []
    digest = policy.digest()
    if policy.status != "accepted":
        problems.append("policy is not accepted by a reviewer")
    if evidence.policy_digest != digest:
        problems.append("evidence was produced under a different policy version")
    if policy.accepted_at is not None and (
        evidence.evaluation_data_first_accessed_at <= policy.accepted_at
    ):
        problems.append("evaluation data was accessed before the policy was frozen")
    if evidence.evaluation_dataset_id in policy.data_rules.consumed_evaluation_sets:
        problems.append("evaluation dataset was already consumed; it is not independent")
    if evidence.evaluation_participants < policy.data_rules.min_participants:
        problems.append(
            f"{evidence.evaluation_participants} participants < "
            f"{policy.data_rules.min_participants} required"
        )

    results = evaluate_criteria(policy, evidence.report)
    qualified = not problems and all(r.status == "pass" for r in results)
    return QualificationVerdict(
        qualified=qualified,
        policy_id=policy.policy_id,
        policy_digest=digest,
        model_name=evidence.model_name,
        model_version=evidence.model_version,
        model_artifact_sha256=evidence.model_artifact_sha256,
        results=results,
        problems=tuple(problems),
    )


# ----------------------------------------------------------------- metrics not computed elsewhere


def temporal_flip_rate(predictions: Sequence[str], session_ids: Sequence[str]) -> float | None:
    """Share of consecutive window pairs, within the same session, whose label changes."""
    if len(predictions) != len(session_ids):
        raise ValueError("predictions and session_ids must have the same length")
    pairs = flips = 0
    for i in range(1, len(predictions)):
        if session_ids[i] != session_ids[i - 1]:
            continue
        pairs += 1
        flips += predictions[i] != predictions[i - 1]
    return flips / pairs if pairs else None


def abstention_metrics(
    confidences: Sequence[float],
    predictions: Sequence[str],
    labels: Sequence[str],
    *,
    threshold: float,
) -> dict[str, float | None]:
    """Abstention rate and accuracy on the windows the model does not abstain from."""
    if not len(confidences) == len(predictions) == len(labels):
        raise ValueError("confidences, predictions and labels must have the same length")
    if not confidences:
        return {"abstention_rate": None, "selective_accuracy": None, "coverage": None}
    kept = [
        (p, y) for c, p, y in zip(confidences, predictions, labels, strict=True) if c >= threshold
    ]
    total = len(confidences)
    return {
        "abstention_rate": 1.0 - len(kept) / total,
        "coverage": len(kept) / total,
        "selective_accuracy": (sum(p == y for p, y in kept) / len(kept)) if kept else None,
    }
