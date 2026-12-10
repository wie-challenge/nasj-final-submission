"""Positive authorization for the Python activity runtime's numeric MLP format."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Annotated
from zipfile import ZIP_STORED, BadZipFile, ZipFile

from pydantic import AwareDatetime, Field

from nasj_ai.mlops.qualification import (
    QualificationEvidence,
    QualificationPolicy,
    evaluate_qualification,
)
from nasj_ai.mlops.release import (
    ReleaseFile,
    ReleaseManifest,
    ReleaseVerificationError,
    VerifiedRelease,
    canonical_json,
    sha256_bytes,
)
from nasj_ai.research.archive import parse_json
from nasj_ai.schemas.common import StrictModel

WEIGHTS = "network_parameters.npz"
QUALIFICATION = "qualification.json"
MAX_BYTES = 1024 * 1024
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ActivityAuthorization(StrictModel):
    """Operator-controlled slot requirements, provided by trusted application code."""

    policy: QualificationPolicy
    protocol_id: str
    feature_sha256: SHA
    preprocessing_sha256: SHA
    feature_count: Annotated[int, Field(ge=1, le=4096)]
    max_evidence_age: Annotated[timedelta, Field(gt=timedelta(0))] | None = None


class BoundQualification(StrictModel):
    candidate_sha256: SHA
    evaluated_at: AwareDatetime
    evidence: QualificationEvidence


@dataclass(frozen=True)
class AuthorizedActivity:
    release: VerifiedRelease
    # A future loader must consume these verified bytes, never reopen the original pathname.
    numeric_weights: bytes


def candidate_digest(manifest: ReleaseManifest) -> str:
    record = manifest.model_dump(mode="json")
    record["files"] = [entry for entry in record["files"] if entry["path"] != QUALIFICATION]
    return sha256_bytes(canonical_json(record))


def _verified_bytes(root: Path, entry: ReleaseFile) -> bytes:
    with (root / entry.path).open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or sha256_bytes(raw) != entry.sha256:
        raise ValueError("Invalid bound file")
    return raw


def _validate_mlp(raw: bytes, inputs: int, outputs: int) -> None:
    import numpy as np
    from numpy.lib import format as npy

    shapes: dict[str, tuple[int, ...]] = {}
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        if (
            not 4 <= len(members) <= 14
            or sum(item.file_size for item in members) > MAX_BYTES
            or len({item.filename for item in members}) != len(members)
        ):
            raise ValueError("Invalid numeric inventory")
        for item in members:
            if (
                item.compress_type != ZIP_STORED
                or item.flag_bits & 1
                or not item.filename.endswith(".npy")
            ):
                raise ValueError("Invalid numeric member")
            stream = BytesIO(archive.read(item))
            if npy.read_magic(stream) != (1, 0):
                raise ValueError("Unsupported array version")
            shape, fortran, dtype = npy.read_array_header_1_0(stream, max_header_size=1024)
            remaining = stream.read()
            if (
                dtype.str not in {"<f4", "<f8"}
                or fortran
                or not 1 <= len(shape) <= 2
                or any(not 1 <= dim <= 4096 for dim in shape)
                or dtype.itemsize * shape[0] * (shape[1] if len(shape) == 2 else 1)
                != len(remaining)
            ):
                raise ValueError("Invalid numeric array")
            values = np.frombuffer(remaining, dtype=dtype)
            if not np.isfinite(values).all() or (
                item.filename == "scaler_scale.npy" and (values <= 0).any()
            ):
                raise ValueError("Invalid numeric values")
            shapes[item.filename.removesuffix(".npy")] = shape
    if shapes.pop("scaler_mean", None) != (inputs,) or shapes.pop("scaler_scale", None) != (
        inputs,
    ):
        raise ValueError("Invalid scaler dimensions")
    width = inputs
    for index in range(len(shapes) // 2):
        shape = shapes.pop(f"coef_{index}", ())
        if len(shape) != 2 or shape[0] != width:
            raise ValueError("Invalid layer dimensions")
        width = shape[1]
        if shapes.pop(f"intercept_{index}", None) != (width,):
            raise ValueError("Invalid bias dimensions")
    if shapes or width != outputs:
        raise ValueError("Invalid output dimensions")


def authorize_activity(
    release: VerifiedRelease, profile: ActivityAuthorization | None, now: datetime
) -> AuthorizedActivity:
    manifest = release.manifest
    if (
        profile is None
        or release.target != "python"
        or manifest.model_name != "nasj-wellness-activity-classifier"
        or profile.policy.model_family != "activity_mlp"
        or profile.policy.intended_use != manifest.intended_use
        or manifest.runtime_compatibility.get("python") != "nasj.numpy-activity-mlp/1"
        or manifest.feature_schema.sha256 != profile.feature_sha256
        or manifest.feature_schema.feature_count != profile.feature_count
        or manifest.preprocessing.parameters_sha256 != profile.preprocessing_sha256
        or manifest.evaluation.protocol_id != profile.protocol_id
        or len(manifest.class_ordering) < 2
    ):
        raise ReleaseVerificationError("authorization_profile", "No compatible execution profile")
    files = {entry.path: entry for entry in manifest.files}
    executable = [
        entry.path for entry in manifest.files if entry.role in {"model_weights", "model_header"}
    ]
    if executable != [WEIGHTS] or files[WEIGHTS].role != "model_weights":
        raise ReleaseVerificationError("executable_format", "Unsupported executable inventory")
    root = Path(release.package_dir)
    try:
        raw = _verified_bytes(root, files[WEIGHTS])
        _validate_mlp(raw, profile.feature_count, len(manifest.class_ordering))
    except (ValueError, OSError, ImportError, BadZipFile, EOFError) as exc:
        raise ReleaseVerificationError("executable_format", "Invalid numeric weights") from exc
    try:
        bound_raw = _verified_bytes(root, files[QUALIFICATION])
        parse_json(bound_raw)
        bound = BoundQualification.model_validate_json(bound_raw)
        evidence = bound.evidence
        report = parse_json(_verified_bytes(root, files[manifest.evaluation.report_path]))
        if (
            bound.candidate_sha256 != candidate_digest(manifest)
            or evidence.model_name != manifest.model_name
            or evidence.model_version != manifest.model_version
            or evidence.model_artifact_sha256 != files[WEIGHTS].sha256
            or evidence.evaluation_run_id != manifest.evaluation.evaluation_run_id
            or canonical_json(evidence.report) != canonical_json(report)
            or not evidence.evaluation_data_first_accessed_at
            <= bound.evaluated_at
            <= release.approval.approved_at
            <= now
            or (
                profile.max_evidence_age is not None
                and now - bound.evaluated_at > profile.max_evidence_age
            )
            or not evaluate_qualification(profile.policy, evidence).qualified
        ):
            raise ValueError("Qualification does not apply")
    except (KeyError, ValueError, OSError, OverflowError) as exc:
        raise ReleaseVerificationError(
            "qualification_required", "Invalid bound qualification"
        ) from exc
    return AuthorizedActivity(release, raw)
