"""Model registry conventions, lifecycle metadata, and approval safeguards.

Note: MLflow tags and aliases are descriptive metadata only, not an independent security boundary.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Self

from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient
from pydantic import Field, model_validator

from nasj_ai.mlops.registry_gate import assert_model_approved_for_deployment
from nasj_ai.schemas.common import Identifier, StrictModel

__all__ = [
    "ApprovalRequest",
    "ModelLifecycleStatus",
    "ModelRollbackMetadata",
    "assert_model_approved_for_deployment",
    "register_smoke_test_model",
    "write_artificial_smoke_fixture",
]

REGISTERED_MODEL_NAMES: dict[str, str] = {
    "activity": "nasj-wellness-activity-classifier",
    "anomaly": "nasj-wellness-anomaly-detector",
    "operational": "nasj-business-operational-classifier",
}

SMOKE_TEST_MODEL_NAME = "nasj-mlops-smoke-test-model"
ModelLifecycleStatus = Literal["candidate", "evaluated", "rejected", "approved", "retired"]


class ModelRollbackMetadata(StrictModel):
    """Rollback metadata linking model versions to compatible feature schemas and runtimes."""

    model_name: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=32)
    previous_approved_version: str | None = Field(default=None, max_length=32)
    feature_schema_version: str = Field(min_length=1, max_length=32)
    runtime_compatibility: dict[str, str] = Field(min_length=1)
    rollback_reason: str | None = Field(default=None, max_length=256)


class ApprovalRequest(StrictModel):
    """Contract enforcing required evidence before a model version can be approved."""

    model_name: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=32)
    run_id: str = Field(min_length=1, max_length=64)
    dataset_version: str = Field(min_length=1, max_length=32)
    dataset_lineage_reproducible: bool
    git_dirty: bool
    evaluation_completed: bool
    required_metrics: dict[str, float] = Field(min_length=1)
    model_artifact_checksum: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    evaluation_report_path: str = Field(min_length=1, max_length=256)
    known_limitations: list[str] = Field(min_length=1)
    runtime_compatible: bool
    human_approved: bool
    approver_id: Identifier | None = None
    source_git_revision: str | None = Field(default=None, max_length=64)
    feature_schema_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    rollback_metadata: ModelRollbackMetadata | None = None

    @model_validator(mode="after")
    def validate_approval_policy(self) -> Self:
        if not self.dataset_lineage_reproducible:
            raise ValueError("Approval requires reproducible dataset lineage")
        if self.git_dirty:
            raise ValueError("Runs from a dirty git working tree are ineligible for approval")
        if not self.evaluation_completed:
            raise ValueError("Evaluation must be completed before approval")
        if not self.runtime_compatible:
            raise ValueError("Target runtime compatibility must be verified")
        if not self.human_approved or self.approver_id is None:
            raise ValueError("Explicit human approval and approver_id are required")
        return self


def register_smoke_test_model(
    client: MlflowClient,
    *,
    run_id: str,
    artifact_subpath: str,
    dataset_version: str,
    artifact_checksum: str,
) -> str:
    """Register an artificial smoke-test fixture under the isolated smoke-test namespace."""
    try:
        client.get_registered_model(SMOKE_TEST_MODEL_NAME)
    except MlflowException:
        client.create_registered_model(
            SMOKE_TEST_MODEL_NAME,
            description="Artificial smoke-test fixture only; not a trained NASJ model.",
        )

    source = f"runs:/{run_id}/{artifact_subpath}"
    mv = client.create_model_version(
        name=SMOKE_TEST_MODEL_NAME,
        source=source,
        run_id=run_id,
        tags={
            "nasj.lifecycle": "candidate",
            "nasj.dataset_version": dataset_version,
            "nasj.artifact_checksum": artifact_checksum,
            "nasj.approval_status": "not_approved_smoke_fixture",
            "nasj.known_limitations": "Artificial smoke-test fixture; not a trained model.",
        },
    )
    client.set_registered_model_alias(SMOKE_TEST_MODEL_NAME, "smoke-test", mv.version)
    return str(mv.version)


def write_artificial_smoke_fixture(path: Path) -> Path:
    """Write a clearly labeled artificial fixture file for registry verification."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '{"fixture_type": "artificial_smoke_test_only", "is_trained_model": false}\n',
        encoding="utf-8",
    )
    return path
