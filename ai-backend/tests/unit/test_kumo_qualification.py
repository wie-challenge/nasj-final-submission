from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from nasj_ai.core.config import Settings
from nasj_ai.mlops import kumo_qualification as k05
from nasj_ai.mlops import registry_gate
from nasj_ai.mlops.qualification import (
    Criterion,
    EvaluationDataRules,
    QualificationEvidence,
    QualificationPolicy,
    evaluate_qualification,
)
from nasj_ai.research.archive import Rejected, create_private
from nasj_ai.research.kumo_catalog import BATCH, CANDIDATE
from nasj_ai.research.kumo_history import MODELS, RECEIPT_ID, RECEIPT_SHA, digest
from nasj_ai.research.kumo_package import ARCHIVE, FROZEN
from nasj_ai.research.kumo_store import encode
from nasj_ai.wellness.tinyml import artifacts

HASH = "1" * 64
NOW = datetime(2026, 12, 8, tzinfo=UTC)


def policy() -> QualificationPolicy:
    return QualificationPolicy(
        policy_id=k05.POLICY_ID,
        model_family="test",
        intended_use="physiological_research",
        status="proposed",
        data_rules=EvaluationDataRules(
            consumed_evaluation_sets=("consumed-internal", "consumed-external"), min_participants=1
        ),
        criteria=tuple(
            Criterion(
                criterion_id=f"{cpu}_{metric}",
                metric_path=f"{cpu}.{metric}",
                comparator="<=",
                threshold=threshold,
                rationale="Synthetic fixture",
            )
            for cpu in ("cpu_one_thread", "cpu_two_threads")
            for metric, threshold in (("mean_latency_ms", 5_000), ("peak_process_rss_mib", 512))
        ),
    )


@pytest.fixture
def fields() -> dict[str, Any]:
    policy_obj = policy()
    cpu = {
        "mean_latency_ms": "7000.125",
        "p95_latency_ms": "7300",
        "max_latency_ms": "7500",
        "peak_process_rss_mib": "900",
        "peak_gpu_allocated_mib": None,
        "measured_windows": 8,
    }
    gpu = {**cpu, "mean_latency_ms": "50", "peak_process_rss_mib": "300"}
    resources = k05.Resources.model_validate_json(
        encode(
            {
                "environment": "kaggle",
                "cpu_one_thread": cpu,
                "cpu_two_threads": cpu,
                "t4": gpu,
                "cpu_gpu_flag_agreement_pct": ["87.5", "87.5"],
                "agreement_windows": [8, 8],
                "scoring_interval_ms": 5000,
                "process_memory_limit_mib": 512,
                "end_to_end_request_latency_measured": False,
                "concurrent_capacity_measured": False,
                "diagnostic_criteria": [],
            }
        )
    )
    resources = resources.model_copy(
        update={"diagnostic_criteria": k05.diagnostic_criteria(policy_obj, resources)}
    )
    score = {name: "0.8" if name == "rolling_median_30s" else "0.5" for name in MODELS}
    dimensions = {
        key: get_args(field.annotation)[0] for key, field in k05.Dimensions.model_fields.items()
    }
    return {
        "schema_version": "nasj.research-qualification/1",
        "candidate": CANDIDATE,
        "candidate_version": "1.0.0",
        "production_eligibility": k05.DENIED,
        "lineage": {
            "archive_sha256": FROZEN.hashes[ARCHIVE],
            "receipt_identity": RECEIPT_ID,
            "receipt_sha256": RECEIPT_SHA,
            "batch_identity": BATCH,
            "descriptor_identity": k05.DESCRIPTOR_ID,
            "descriptor_sha256": k05.DESCRIPTOR_SHA,
            "checkpoint_sha256": FROZEN.checkpoint,
            "thresholds_sha256": FROZEN.thresholds,
            "canonical_historical_run": "1" * 32,
            "evidence_sha256": {"source.json": HASH},
        },
        "policy": policy_obj.model_dump(mode="json"),
        "policy_sha256": policy_obj.digest(),
        "dimensions": dimensions,
        "resources": resources.model_dump(mode="json"),
        "scientific_evidence": {
            "pretrained_validation_mae": "0.5",
            "fine_tuned_validation_mae": "0.1",
            "internal_point_f1": score,
            "external_point_f1": score,
            "best_internal_point_f1": "rolling_median_30s",
            "best_external_point_f1": "rolling_median_30s",
            "internal_partition_consumed": True,
            "external_partition_consumed": True,
            "candidate_reference_intervals_clinically_normal": False,
            "natural_flags_are_clinical_accuracy": False,
            "motion_ablation_exploratory": True,
        },
        "device_blockers": ["Fixture lacks qualified EDA"],
        "release_denial_reasons": ["manifest_invalid", "manifest_invalid"],
        "permitted_research_operations": ["audit"],
        "prohibited_production_operations": ["activation"],
        "limitations": ["synthetic"],
        "git_head": "1" * 40,
        "implementation_sha256": HASH,
    }


def identified(fields: dict[str, Any]) -> bytes:
    return encode({**fields, "decision_identity": digest(encode(fields))})


@pytest.mark.parametrize(
    ("area", "key", "value"),
    [
        ("lineage", "checkpoint_sha256", HASH),
        ("lineage", "thresholds_sha256", HASH),
        ("lineage", "descriptor_identity", HASH),
        ("lineage", "evidence_sha256", {}),
        ("dimensions", "production_activation", "PASS"),
        ("dimensions", "clinical_validation", "UNKNOWN"),
        ("dimensions", "production_hardware_qualification", "PASS"),
        ("policy", "schema_version", "nasj.qualification-policy/9"),
        ("resources", "diagnostic_criteria", ()),
    ],
)
def test_rejects_conflicts(fields: dict[str, Any], area: str, key: str, value: Any) -> None:
    fields[area][key] = value
    with pytest.raises(ValidationError):
        k05.Decision.model_validate_json(identified(fields))


def test_decision_publication_and_cpu_failures(fields: dict[str, Any], tmp_path: Path) -> None:
    expected = identified(fields)
    decision = k05.Decision.model_validate_json(expected)
    assert decision.production_eligibility == k05.DENIED
    assert decision.resources.t4.mean_latency_ms < decision.resources.scoring_interval_ms
    assert [r.status for r in decision.resources.diagnostic_criteria] == ["fail"] * 4
    assert decision.dimensions.production_hardware_qualification == "NOT_PERFORMED"
    with create_private(tmp_path / k05.STAGING) as incomplete:
        incomplete.write(b"partial")
    assert k05.publish(tmp_path, expected) == ("EVALUATED", True)
    assert k05.publish(tmp_path, expected) == ("ALREADY_EVALUATED", False)
    published = tmp_path / k05.FILENAME
    raw = published.read_bytes()
    published.write_bytes(raw.replace(b'"synthetic"', b'"tampered"'))
    with pytest.raises(ValidationError, match="digest mismatch"):
        k05.verify_published(published, expected)
    published.write_bytes(raw)
    fields["limitations"] = ["changed"]
    with pytest.raises(Rejected, match="differs"):
        k05.verify_published(published, identified(fields))


@pytest.mark.parametrize("cohort", ["consumed-internal", "consumed-external", "fresh"])
def test_reviewed_m04_still_rejects_stale_or_consumed_evidence(cohort: str) -> None:
    proposed = policy()
    reviewed = QualificationPolicy.model_validate(
        {
            **proposed.model_dump(),
            "status": "accepted",
            "accepted_at": NOW,
            "accepted_by": "fixture",
        }
    )
    passing = {"mean_latency_ms": 50, "peak_process_rss_mib": 100}
    evidence = QualificationEvidence(
        policy_digest=reviewed.digest(),
        model_name=CANDIDATE,
        model_version="1.0.0",
        model_artifact_sha256=FROZEN.checkpoint,
        evaluation_dataset_id=cohort,
        evaluation_participants=1,
        evaluation_data_first_accessed_at=NOW - timedelta(days=1),
        evaluation_run_id="synthetic",
        report={"cpu_one_thread": passing, "cpu_two_threads": passing},
    )
    verdict = evaluate_qualification(reviewed, evidence)
    assert not verdict.qualified
    assert any("before the policy" in problem for problem in verdict.problems)
    if cohort != "fresh":
        assert any("consumed" in problem for problem in verdict.problems)


def test_renamed_joblib_and_environment_override_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = b"synthetic research checkpoint"
    (tmp_path / "model.joblib").write_bytes(raw)
    monkeypatch.setattr(registry_gate, "RESEARCH_ARTIFACT_SHA256", {digest(raw)})
    forbidden = Mock(side_effect=AssertionError("unexpected deserialization"))
    monkeypatch.setattr("joblib.load", forbidden)
    manifest = Mock(
        spec=artifacts.ModelArtifactManifest, file_checksums={"model.joblib": digest(raw)}
    )
    with pytest.raises(PermissionError, match="Research-only"):
        artifacts._load_checked_joblib(tmp_path, manifest)
    forbidden.assert_not_called()
    monkeypatch.setenv("NASJ_AI_SERVICE_API_KEY", "x" * 32)
    monkeypatch.setenv("NASJ_AI_MODEL_PATH", str(tmp_path / "model.joblib"))
    monkeypatch.setenv("NASJ_AI_ACTIVE_MODEL", CANDIDATE)
    config = Settings()
    assert config.chat_model == ""
    assert "model_path" not in config.model_dump() and "active_model" not in config.model_dump()
