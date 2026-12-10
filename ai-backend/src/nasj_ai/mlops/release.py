"""Immutable model release packages and signature-bound human approval (M04/M05).

A release package is a directory containing the model files, a ``release.json`` manifest and,
once a human reviewer has approved it, an ``approval.json`` record. The approval is an Ed25519
signature over a canonical digest of the whole manifest, so editing any field of the manifest
(approval status, checksums, intended use, class ordering, ...) after approval invalidates it.

Trust does not come from the package. Approver public keys, their validity windows and the list
of revoked release digests live in an operator-controlled trust store that is deployed
separately from model artifacts. A package can therefore never approve itself.

This module deliberately has no MLflow, NumPy or PyTorch dependency so that every runtime
(Python wellness worker, export tooling for C++ and ESP32-S3) can call the same verifier at the
point where a model is activated.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Final, Literal, Self

from pydantic import AwareDatetime, Field, field_validator, model_validator

from nasj_ai.mlops.registry_gate import RESEARCH_MODEL_NAMES, is_research_artifact_sha256
from nasj_ai.schemas.common import Identifier, StrictModel

RELEASE_SCHEMA: Final = "nasj.model-release/1"
APPROVAL_SCHEMA: Final = "nasj.model-approval/1"
TRUST_SCHEMA: Final = "nasj.model-trust/1"
MANIFEST_FILENAME = "release.json"
APPROVAL_FILENAME = "approval.json"
_CONTROL_FILES = frozenset({MANIFEST_FILENAME, APPROVAL_FILENAME})

Sha256 = str
RuntimeTarget = Literal["python", "portable_cpp", "esp32s3_firmware"]
LifecycleStatus = Literal["candidate", "evaluated", "rejected", "approved", "retired"]
FileRole = Literal[
    "model_weights",
    "model_header",
    "normalization",
    "feature_schema",
    "class_map",
    "evaluation_report",
    "model_card",
    "other",
]

_SHA256_PATTERN = r"^[0-9a-f]{64}$"


class ReleaseVerificationError(Exception):
    """Raised when a release package must not be activated. ``code`` is stable for monitoring."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


def canonical_json(value: object) -> bytes:
    """Deterministic JSON encoding used for digests and signatures."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def sha256_bytes(data: bytes) -> Sha256:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> Sha256:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative_path(value: str) -> str:
    candidate = PurePosixPath(value)
    if (
        not value
        or candidate.is_absolute()
        or ".." in candidate.parts
        or "\\" in value
        or value != candidate.as_posix()
    ):
        raise ValueError(f"Release file path must be a normalized relative path: {value!r}")
    if candidate.name in _CONTROL_FILES:
        raise ValueError(f"{candidate.name} is reserved for release control data")
    return value


# --------------------------------------------------------------------------- manifest


class ReleaseFile(StrictModel):
    path: str = Field(min_length=1, max_length=200)
    sha256: Sha256 = Field(pattern=_SHA256_PATTERN)
    role: FileRole

    @field_validator("path")
    @classmethod
    def _validate_path(cls, value: str) -> str:
        return _safe_relative_path(value)


class DatasetLineage(StrictModel):
    dataset_id: str = Field(min_length=1, max_length=128)
    release: str = Field(min_length=1, max_length=32)
    manifest_sha256: Sha256 = Field(pattern=_SHA256_PATTERN)
    split_ids: tuple[str, ...] = Field(min_length=1)


class FeatureSchema(StrictModel):
    version: str = Field(min_length=1, max_length=32)
    feature_count: int = Field(ge=1, le=4096)
    sha256: Sha256 = Field(pattern=_SHA256_PATTERN)


class Preprocessing(StrictModel):
    version: str = Field(min_length=1, max_length=32)
    sampling_hz: float = Field(gt=0, le=10_000)
    window_seconds: float = Field(gt=0, le=3600)
    parameters_sha256: Sha256 = Field(pattern=_SHA256_PATTERN)


class EvaluationReference(StrictModel):
    report_path: str = Field(min_length=1, max_length=200)
    report_sha256: Sha256 = Field(pattern=_SHA256_PATTERN)
    evaluation_run_id: str = Field(min_length=1, max_length=64)
    protocol_id: str = Field(min_length=1, max_length=128)
    metrics: dict[str, float] = Field(min_length=1)

    @field_validator("report_path")
    @classmethod
    def _validate_path(cls, value: str) -> str:
        return _safe_relative_path(value)


class RollbackReference(StrictModel):
    model_version: str = Field(min_length=1, max_length=32)
    release_digest: Sha256 = Field(pattern=_SHA256_PATTERN)


class ReleaseManifest(StrictModel):
    """Everything a runtime needs to load a model exactly as it was evaluated and approved."""

    schema_version: Literal["nasj.model-release/1"] = RELEASE_SCHEMA
    model_name: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    model_version: str = Field(min_length=1, max_length=32)
    lifecycle_status: LifecycleStatus
    intended_use: str = Field(min_length=1, max_length=128, pattern=r"^[a-z0-9_]+$")
    prohibited_uses: tuple[str, ...] = Field(min_length=1)
    files: tuple[ReleaseFile, ...] = Field(min_length=1)
    class_ordering: tuple[str, ...] = Field(min_length=1)
    feature_schema: FeatureSchema
    preprocessing: Preprocessing
    runtime_compatibility: dict[RuntimeTarget, str] = Field(min_length=1)
    dataset_lineage: DatasetLineage
    evaluation: EvaluationReference
    training_run_id: str = Field(min_length=1, max_length=64)
    source_git_revision: str = Field(pattern=r"^[0-9a-f]{7,40}$")
    known_limitations: tuple[str, ...] = Field(min_length=1)
    rollback_to: RollbackReference | None = None

    @model_validator(mode="after")
    def _validate_consistency(self) -> Self:
        paths = [entry.path for entry in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError("Release file paths must be unique")
        if len(self.class_ordering) != len(set(self.class_ordering)):
            raise ValueError("class_ordering must not contain duplicates")
        report = [f for f in self.files if f.path == self.evaluation.report_path]
        if len(report) != 1 or report[0].sha256 != self.evaluation.report_sha256:
            raise ValueError("evaluation.report_path must be a listed file with matching sha256")
        if not any(f.role in {"model_weights", "model_header"} for f in self.files):
            raise ValueError("A release must contain at least one model weights or header file")
        return self

    def digest(self) -> Sha256:
        """Canonical identity of the release; this is what a human approves."""
        return sha256_bytes(canonical_json(self.model_dump(mode="json")))


def build_release_manifest(package_dir: Path, **fields: Any) -> ReleaseManifest:
    """Build a manifest from files already in ``package_dir`` (checksums are computed here).

    ``fields["files"]`` is a sequence of ``(relative_path, role)`` pairs.
    """
    entries: list[ReleaseFile] = []
    for rel_path, role in fields.pop("files"):
        target = package_dir / _safe_relative_path(rel_path)
        if not target.is_file() or target.is_symlink():
            raise FileNotFoundError(f"Release file missing or not a regular file: {rel_path}")
        entries.append(ReleaseFile(path=rel_path, sha256=sha256_file(target), role=role))
    return ReleaseManifest(files=tuple(entries), **fields)


def write_release_manifest(package_dir: Path, manifest: ReleaseManifest) -> Path:
    path = package_dir / MANIFEST_FILENAME
    if path.exists():
        raise FileExistsError(f"{path} already exists; release manifests are immutable")
    path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


# --------------------------------------------------------------------------- approval


class ApprovalRecord(StrictModel):
    """A reviewer's signed decision about one exact release digest."""

    schema_version: Literal["nasj.model-approval/1"] = APPROVAL_SCHEMA
    decision: Literal["approved"]
    release_digest: Sha256 = Field(pattern=_SHA256_PATTERN)
    model_name: str = Field(min_length=1, max_length=128)
    model_version: str = Field(min_length=1, max_length=32)
    intended_use: str = Field(min_length=1, max_length=128)
    runtime_targets: tuple[RuntimeTarget, ...] = Field(min_length=1)
    approver_id: Identifier
    key_id: Identifier
    approved_at: AwareDatetime
    expires_at: AwareDatetime | None = None
    review_notes: str = Field(default="", max_length=2000)
    signature: str = Field(min_length=1, max_length=256)

    def signed_payload(self) -> bytes:
        return canonical_json(self.model_dump(mode="json", exclude={"signature"}))


class TrustedApprover(StrictModel):
    key_id: Identifier
    approver_id: Identifier
    public_key: str = Field(min_length=1, max_length=128, description="Raw Ed25519 key, base64")
    allowed_models: tuple[str, ...] = Field(min_length=1)
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    revoked: bool = False


class TrustStore(StrictModel):
    """Operator-controlled trust anchors. Must be deployed separately from model artifacts."""

    schema_version: Literal["nasj.model-trust/1"] = TRUST_SCHEMA
    approvers: tuple[TrustedApprover, ...] = ()
    revoked_release_digests: tuple[Sha256, ...] = ()

    @model_validator(mode="after")
    def _unique_keys(self) -> Self:
        key_ids = [approver.key_id for approver in self.approvers]
        if len(key_ids) != len(set(key_ids)):
            raise ValueError("Trust store key_id values must be unique")
        return self

    @classmethod
    def load(cls, path: Path) -> TrustStore:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))

    def approver(self, key_id: str) -> TrustedApprover | None:
        return next((a for a in self.approvers if a.key_id == key_id), None)


def _ed25519() -> Any:
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError as exc:  # pragma: no cover - exercised only without the extra installed
        raise ReleaseVerificationError(
            "crypto_unavailable",
            "Install the 'release' extra (cryptography) to verify model approvals",
        ) from exc
    return ed25519


def generate_approver_keypair() -> tuple[bytes, str]:
    """Return (private key raw bytes, public key base64). Keep the private key with the human."""
    ed25519 = _ed25519()
    from cryptography.hazmat.primitives import serialization

    private = ed25519.Ed25519PrivateKey.generate()
    raw_private = private.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    raw_public = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw
    )
    return raw_private, base64.b64encode(raw_public).decode("ascii")


def sign_approval(
    manifest: ReleaseManifest,
    *,
    private_key: bytes,
    approver_id: str,
    key_id: str,
    runtime_targets: Sequence[RuntimeTarget],
    approved_at: datetime,
    expires_at: datetime | None = None,
    review_notes: str = "",
) -> ApprovalRecord:
    """Produce a signed approval. Only the responsible human reviewer should run this."""
    if manifest.lifecycle_status != "approved":
        raise ValueError("Set lifecycle_status='approved' in the manifest before signing")
    unknown = set(runtime_targets) - set(manifest.runtime_compatibility)
    if unknown:
        raise ValueError(f"Approval targets not declared compatible: {sorted(unknown)}")
    ed25519 = _ed25519()
    unsigned = ApprovalRecord(
        decision="approved",
        release_digest=manifest.digest(),
        model_name=manifest.model_name,
        model_version=manifest.model_version,
        intended_use=manifest.intended_use,
        runtime_targets=tuple(runtime_targets),
        approver_id=approver_id,
        key_id=key_id,
        approved_at=approved_at,
        expires_at=expires_at,
        review_notes=review_notes,
        signature="unsigned",
    )
    key = ed25519.Ed25519PrivateKey.from_private_bytes(private_key)
    signature = base64.b64encode(key.sign(unsigned.signed_payload())).decode("ascii")
    return unsigned.model_copy(update={"signature": signature})


# --------------------------------------------------------------------------- verification


class VerifiedRelease(StrictModel):
    package_dir: str
    manifest: ReleaseManifest
    approval: ApprovalRecord
    release_digest: Sha256
    target: RuntimeTarget


def _load_json_model[T: StrictModel](model: type[T], path: Path, code: str) -> T:
    if not path.is_file() or path.is_symlink():
        raise ReleaseVerificationError(code, f"{path.name} is missing")
    try:
        return model.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ReleaseVerificationError(code, f"{path.name} is invalid: {exc}") from exc


def verify_release_for_activation(
    package_dir: Path,
    *,
    trust: TrustStore,
    target: RuntimeTarget,
    intended_use: str,
    expected_class_ordering: Sequence[str] | None = None,
    expected_feature_schema_version: str | None = None,
    now: datetime | None = None,
) -> VerifiedRelease:
    """Fail-closed gate every runtime must call immediately before activating a model."""
    moment = now or datetime.now(UTC)
    package_dir = package_dir.resolve()
    manifest = _load_json_model(
        ReleaseManifest, package_dir / MANIFEST_FILENAME, "manifest_invalid"
    )
    if manifest.model_name in RESEARCH_MODEL_NAMES or any(
        is_research_artifact_sha256(entry.sha256) for entry in manifest.files
    ):
        raise ReleaseVerificationError(
            "research_only", "Research artifacts are ineligible for activation"
        )
    approval = _load_json_model(ApprovalRecord, package_dir / APPROVAL_FILENAME, "approval_missing")

    listed = {entry.path for entry in manifest.files}
    present = {
        p.relative_to(package_dir).as_posix()
        for p in package_dir.rglob("*")
        if p.is_file() or p.is_symlink()
    } - _CONTROL_FILES
    if present - listed:
        raise ReleaseVerificationError(
            "unlisted_files",
            f"Package contains files not in the manifest: {sorted(present - listed)}",
        )
    for entry in manifest.files:
        target_path = package_dir / entry.path
        if target_path.is_symlink() or not target_path.is_file():
            raise ReleaseVerificationError("file_missing", f"{entry.path} is missing")
        if not target_path.resolve().is_relative_to(package_dir):
            raise ReleaseVerificationError("path_escape", f"{entry.path} escapes the package")
        if sha256_file(target_path) != entry.sha256:
            raise ReleaseVerificationError("checksum_mismatch", f"{entry.path} was modified")

    if manifest.lifecycle_status != "approved":
        raise ReleaseVerificationError(
            "not_approved", f"lifecycle_status is {manifest.lifecycle_status!r}"
        )
    digest = manifest.digest()
    if digest in trust.revoked_release_digests:
        raise ReleaseVerificationError("release_revoked", "Release digest is revoked or retired")
    if approval.release_digest != digest:
        raise ReleaseVerificationError(
            "approval_digest_mismatch", "Approval does not cover this exact manifest"
        )
    if (approval.model_name, approval.model_version, approval.intended_use) != (
        manifest.model_name,
        manifest.model_version,
        manifest.intended_use,
    ):
        raise ReleaseVerificationError("approval_identity_mismatch", "Approval identity differs")

    approver = trust.approver(approval.key_id)
    if approver is None:
        raise ReleaseVerificationError("untrusted_key", f"Unknown key_id {approval.key_id!r}")
    if approver.revoked:
        raise ReleaseVerificationError("key_revoked", f"key_id {approver.key_id!r} is revoked")
    if approver.approver_id != approval.approver_id:
        raise ReleaseVerificationError("approver_mismatch", "Approver does not own this key")
    if manifest.model_name not in approver.allowed_models:
        raise ReleaseVerificationError("approver_scope", "Approver may not approve this model")
    if not approver.valid_from <= approval.approved_at <= approver.valid_until:
        raise ReleaseVerificationError("key_not_valid", "Approval made outside key validity")
    if approval.approved_at > moment:
        raise ReleaseVerificationError("approval_in_future", "Approval timestamp is in the future")
    if approval.expires_at is not None and moment >= approval.expires_at:
        raise ReleaseVerificationError("approval_expired", "Approval has expired")

    ed25519 = _ed25519()
    from cryptography.exceptions import InvalidSignature

    try:
        public_key = ed25519.Ed25519PublicKey.from_public_bytes(
            base64.b64decode(approver.public_key, validate=True)
        )
        public_key.verify(
            base64.b64decode(approval.signature, validate=True), approval.signed_payload()
        )
    except (InvalidSignature, ValueError) as exc:
        raise ReleaseVerificationError("bad_signature", "Approval signature is invalid") from exc

    if approval.intended_use != intended_use:
        raise ReleaseVerificationError(
            "intended_use_mismatch", f"Approved for {approval.intended_use!r}, not {intended_use!r}"
        )
    if target not in approval.runtime_targets or target not in manifest.runtime_compatibility:
        raise ReleaseVerificationError("runtime_not_approved", f"Not approved for {target!r}")
    if expected_class_ordering is not None and tuple(expected_class_ordering) != tuple(
        manifest.class_ordering
    ):
        raise ReleaseVerificationError("class_ordering_mismatch", "Runtime class map differs")
    if (
        expected_feature_schema_version is not None
        and expected_feature_schema_version != manifest.feature_schema.version
    ):
        raise ReleaseVerificationError("feature_schema_mismatch", "Runtime feature schema differs")

    return VerifiedRelease(
        package_dir=str(package_dir),
        manifest=manifest,
        approval=approval,
        release_digest=digest,
        target=target,
    )


def describe_failure(exc: BaseException) -> Mapping[str, str]:
    """Redacted, label-safe description for logs and metrics (no paths or identifiers)."""
    code = exc.code if isinstance(exc, ReleaseVerificationError) else "unexpected_error"
    return {"event": "model_release_rejected", "reason": code}
