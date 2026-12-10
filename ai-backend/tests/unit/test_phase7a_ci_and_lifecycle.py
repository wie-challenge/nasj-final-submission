"""Unit tests for Phase 7A model lifecycle states, approval gate, and artifact integrity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from nasj_ai.mlops.registry import (
    ApprovalRequest,
    ModelLifecycleStatus,
    ModelRollbackMetadata,
    assert_model_approved_for_deployment,
)


def test_lifecycle_states_and_rollback_metadata() -> None:
    allowed: tuple[ModelLifecycleStatus, ...] = (
        "candidate",
        "evaluated",
        "rejected",
        "approved",
        "retired",
    )
    assert len(allowed) == 5

    rollback = ModelRollbackMetadata(
        model_name="nasj-wellness-activity-classifier",
        model_version="v0.2.0",
        previous_approved_version=None,
        feature_schema_version="1.0.0",
        runtime_compatibility={"python": "3.12", "cpp_std": "c++17"},
        rollback_reason="Initial prototype baseline",
    )
    req = ApprovalRequest(
        model_name="nasj-wellness-activity-classifier",
        model_version="v0.2.0",
        run_id="58747bf9b8614792bd3c7cc83feb56ed",
        dataset_version="v0.1.1",
        dataset_lineage_reproducible=True,
        git_dirty=False,
        evaluation_completed=True,
        required_metrics={"macro_f1": 0.65},
        model_artifact_checksum="448694938df498a2754c23a1621cfec089fe41ef043c6776107d57948faed9c3",
        evaluation_report_path="models/artifacts/wellness/activity/selected/v0.2.0/test_report.json",
        known_limitations=["WISDM ADL proxy only"],
        runtime_compatible=True,
        human_approved=True,
        approver_id="mlops-lead-01",
        source_git_revision="0a552c8",
        feature_schema_version="1.0.0",
        rollback_metadata=rollback,
    )
    assert req.rollback_metadata is not None
    assert req.rollback_metadata.feature_schema_version == "1.0.0"


def test_unapproved_models_cannot_be_promoted_for_deployment() -> None:
    unapproved = (
        "development_only_unapproved",
        "candidate",
        "evaluated",
        "rejected",
        "retired",
    )
    for bad_status in unapproved:
        with pytest.raises(PermissionError):
            assert_model_approved_for_deployment({"approval_status": bad_status})

    with pytest.raises(PermissionError):
        assert_model_approved_for_deployment(
            {"approval_status": "approved", "lifecycle_status": "retired"}
        )

    assert_model_approved_for_deployment(
        {"approval_status": "approved", "lifecycle_status": "approved"}
    )


def test_local_selected_model_manifest_and_iot_fp32_checksum_when_present() -> None:
    bundle = Path("models/artifacts/wellness/activity/selected/v0.2.0/manifest.json")
    iot_fp32 = Path("../iot/embedded/models/model_fp32.hpp")
    if not bundle.is_file() or not iot_fp32.is_file():
        pytest.skip("Local git-ignored model artifacts or sibling iot/ checkout not present")

    manifest = json.loads(bundle.read_text(encoding="utf-8"))
    assert manifest["approval_status"] == "development_only_unapproved"
    with pytest.raises(PermissionError):
        assert_model_approved_for_deployment(manifest)

    fp32_sha = hashlib.sha256(iot_fp32.read_bytes()).hexdigest()
    assert fp32_sha == "870ffa93aa8869ddde8f3cbc3e6b03efcc92737fe95e403acfea83a42aa52888"
