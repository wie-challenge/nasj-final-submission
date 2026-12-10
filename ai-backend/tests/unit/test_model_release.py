"""Tests for signature-bound model approval, release verification and activation control.

All artifacts here are synthetic byte strings. No real model is approved by these tests.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from nasj_ai.mlops.activation import ModelActivationController
from nasj_ai.mlops.executable_authorization import (
    QUALIFICATION,
    WEIGHTS,
    ActivityAuthorization,
    candidate_digest,
)
from nasj_ai.mlops.qualification import QualificationPolicy
from nasj_ai.mlops.registry_gate import assert_model_approved_for_deployment
from nasj_ai.mlops.release import (
    APPROVAL_FILENAME,
    MANIFEST_FILENAME,
    ReleaseManifest,
    ReleaseVerificationError,
    TrustedApprover,
    TrustStore,
    build_release_manifest,
    describe_failure,
    generate_approver_keypair,
    sign_approval,
    verify_release_for_activation,
    write_release_manifest,
)

CLASSES = ("manual_work_proxy", "other", "stationary_proxy", "walking")
USE = "wearer_motion_classification_for_rest_reminders"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
MODEL = "nasj-wellness-activity-classifier"
HEX = "a" * 64


def _write_files(package: Path, weights: bytes) -> None:
    package.mkdir(parents=True)
    (package / "model_fp32.hpp").write_bytes(weights)
    (package / "normalization.json").write_text('{"mean":[0.0],"std":[1.0]}', encoding="utf-8")
    (package / "test_report.json").write_text('{"macro_f1":0.7}', encoding="utf-8")


def _manifest(package: Path, *, version: str = "v0.2.0", **overrides: Any) -> ReleaseManifest:
    fields: dict[str, Any] = {
        "model_name": MODEL,
        "model_version": version,
        "lifecycle_status": "approved",
        "intended_use": USE,
        "prohibited_uses": ("medical_diagnosis", "productivity_or_performance_assessment"),
        "files": (
            ("model_fp32.hpp", "model_header"),
            ("normalization.json", "normalization"),
            ("test_report.json", "evaluation_report"),
        ),
        "class_ordering": CLASSES,
        "feature_schema": {"version": "1.0.0", "feature_count": 77, "sha256": HEX},
        "preprocessing": {
            "version": "1.0.0",
            "sampling_hz": 20.0,
            "window_seconds": 10.0,
            "parameters_sha256": HEX,
        },
        "runtime_compatibility": {"python": ">=3.12", "portable_cpp": "c++17"},
        "dataset_lineage": {
            "dataset_id": "wisdm_watch_activity",
            "release": "v0.1.1",
            "manifest_sha256": HEX,
            "split_ids": ("train", "validation", "test"),
        },
        "evaluation": {
            "report_path": "test_report.json",
            "report_sha256": "0" * 64,  # replaced below
            "evaluation_run_id": "58747bf9b8614792bd3c7cc83feb56ed",
            "protocol_id": "activity-final-eval-v1",
            "metrics": {"test/macro_f1": 0.7},
        },
        "training_run_id": "c8874ab95fde4692b72408235b34fdd1",
        "source_git_revision": "e1d83b1",
        "known_limitations": ("WISDM ADL proxy labels, not measured rest or fatigue",),
    }
    from nasj_ai.mlops.release import sha256_file

    fields["evaluation"]["report_sha256"] = sha256_file(package / "test_report.json")
    fields.update(overrides)
    return build_release_manifest(package, **fields)


@pytest.fixture
def keys() -> dict[str, Any]:
    private, public = generate_approver_keypair()
    other_private, other_public = generate_approver_keypair()
    return {"private": private, "public": public, "other_private": other_private}


def _trust(keys: dict[str, Any], **overrides: Any) -> TrustStore:
    approver = {
        "key_id": "mlops-lead-2026",
        "approver_id": "mlops-lead-01",
        "public_key": keys["public"],
        "allowed_models": (MODEL,),
        "valid_from": NOW - timedelta(days=30),
        "valid_until": NOW + timedelta(days=335),
        "revoked": False,
    }
    revoked = overrides.pop("revoked_release_digests", ())
    approver.update(overrides)
    return TrustStore(approvers=(TrustedApprover(**approver),), revoked_release_digests=revoked)


def _profile() -> ActivityAuthorization:
    policy = QualificationPolicy.model_validate(
        {
            "policy_id": "test-policy-v1",
            "model_family": "activity_mlp",
            "intended_use": USE,
            "status": "accepted",
            "accepted_by": "fixture-reviewer",
            "accepted_at": NOW - timedelta(days=4),
            "criteria": [
                {
                    "criterion_id": "macro",
                    "metric_path": "macro_f1",
                    "comparator": ">=",
                    "threshold": 0.6,
                    "rationale": "Fixture-only minimum.",
                }
            ],
            "data_rules": {"consumed_evaluation_sets": ["used"], "min_participants": 5},
        }
    )
    return ActivityAuthorization(
        policy=policy,
        protocol_id="activity-final-eval-v1",
        feature_sha256=HEX,
        preprocessing_sha256=HEX,
        feature_count=77,
        max_evidence_age=timedelta(days=2),
    )


def _numeric(weights: bytes, width: int = 77, *, object_dtype: bool = False) -> bytes:
    output = BytesIO()
    np.savez(
        output,
        scaler_mean=np.zeros(width, dtype=object if object_dtype else float),
        scaler_scale=np.ones(width),
        coef_0=np.full((width, 4), float(sum(weights))),
        intercept_0=np.zeros(4),
    )
    return output.getvalue()


def _release(
    root: Path,
    keys: dict[str, Any],
    *,
    name: str = "v0.2.0",
    weights: bytes = b"synthetic-weights-A",
    private: bytes | None = None,
    approved_at: datetime = NOW - timedelta(hours=1),
    expires_at: datetime | None = None,
    authorized: bool = False,
    executable: bytes | None = None,
    mutate_evidence: Any = None,
    mutate_manifest: Any = None,
    bind_qualification: bool = True,
    weight_role: str = "model_weights",
) -> Path:
    package = root / name
    _write_files(package, weights)
    manifest = _manifest(package, version=name)
    if authorized:
        (package / "model_fp32.hpp").unlink()
        (package / WEIGHTS).write_bytes(_numeric(weights) if executable is None else executable)
        files: tuple[tuple[str, str], ...] = (
            (WEIGHTS, weight_role),
            ("normalization.json", "normalization"),
            ("test_report.json", "evaluation_report"),
        )
        runtime = {"python": "nasj.numpy-activity-mlp/1"}
        manifest = _manifest(package, version=name, files=files, runtime_compatibility=runtime)
        record = {
            "candidate_sha256": candidate_digest(manifest),
            "evaluated_at": (NOW - timedelta(hours=3)).isoformat(),
            "evidence": {
                "policy_digest": _profile().policy.digest(),
                "model_name": MODEL,
                "model_version": name,
                "model_artifact_sha256": next(
                    e.sha256 for e in manifest.files if e.path == WEIGHTS
                ),
                "evaluation_dataset_id": "independent",
                "evaluation_participants": 10,
                "evaluation_data_first_accessed_at": (NOW - timedelta(days=3)).isoformat(),
                "evaluation_run_id": manifest.evaluation.evaluation_run_id,
                "report": {"macro_f1": 0.7},
            },
        }
        if mutate_evidence:
            mutate_evidence(record)
        if bind_qualification:
            (package / QUALIFICATION).write_text(json.dumps(record), encoding="utf-8")
            files = (*files, (QUALIFICATION, "other"))
        manifest = _manifest(
            package,
            version=name,
            files=files,
            runtime_compatibility=runtime,
            **(mutate_manifest or {}),
        )
    write_release_manifest(package, manifest)
    approval = sign_approval(
        manifest,
        private_key=private or keys["private"],
        approver_id="mlops-lead-01",
        key_id="mlops-lead-2026",
        runtime_targets=("python",),
        approved_at=approved_at,
        expires_at=expires_at,
    )
    (package / APPROVAL_FILENAME).write_text(
        json.dumps(approval.model_dump(mode="json")), encoding="utf-8"
    )
    return package


def _verify(package: Path, trust: TrustStore, **kwargs: Any) -> Any:
    params: dict[str, Any] = {
        "trust": trust,
        "target": "python",
        "intended_use": USE,
        "expected_class_ordering": CLASSES,
        "expected_feature_schema_version": "1.0.0",
        "now": NOW,
    }
    params.update(kwargs)
    return verify_release_for_activation(package, **params)


def _code(package: Path, trust: TrustStore, **kwargs: Any) -> str:
    with pytest.raises(ReleaseVerificationError) as info:
        _verify(package, trust, **kwargs)
    return str(info.value.code)


def _edit_json(path: Path, mutate: Any) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data), encoding="utf-8")


# ------------------------------------------------------------------ release verification


def test_signed_release_verifies(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    verified = _verify(package, _trust(keys))
    assert verified.manifest.model_version == "v0.2.0"
    assert verified.release_digest == verified.approval.release_digest


def test_modified_artifact_is_rejected(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    (package / "model_fp32.hpp").write_bytes(b"swapped-weights")
    assert _code(package, _trust(keys)) == "checksum_mismatch"


@pytest.mark.parametrize(
    "mutation",
    [
        lambda d: d.__setitem__("intended_use", "fatigue_scoring"),
        lambda d: d.__setitem__("class_ordering", list(reversed(d["class_ordering"]))),
        lambda d: d["known_limitations"].clear() or d["known_limitations"].append("none"),
        lambda d: d["dataset_lineage"].__setitem__("release", "v9.9.9"),
    ],
)
def test_manifest_edits_after_approval_are_rejected(
    tmp_path: Path, keys: dict[str, Any], mutation: Any
) -> None:
    package = _release(tmp_path, keys)
    _edit_json(package / MANIFEST_FILENAME, mutation)
    expected = {"approval_digest_mismatch", "approval_identity_mismatch"}
    assert _code(package, _trust(keys)) in expected


def test_editing_approval_record_breaks_signature(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    _edit_json(
        package / APPROVAL_FILENAME,
        lambda d: d.__setitem__("runtime_targets", ["python", "esp32s3_firmware"]),
    )
    assert _code(package, _trust(keys)) == "bad_signature"


def test_signature_from_unlisted_key_is_rejected(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys, private=keys["other_private"])
    assert _code(package, _trust(keys)) == "bad_signature"


@pytest.mark.parametrize("status", ["candidate", "evaluated", "rejected", "retired"])
def test_non_approved_lifecycle_cannot_be_signed_or_activated(
    tmp_path: Path, keys: dict[str, Any], status: str
) -> None:
    package = tmp_path / status
    _write_files(package, b"synthetic")
    manifest = _manifest(package, lifecycle_status=status)
    with pytest.raises(ValueError):
        sign_approval(
            manifest,
            private_key=keys["private"],
            approver_id="mlops-lead-01",
            key_id="mlops-lead-2026",
            runtime_targets=("python",),
            approved_at=NOW,
        )
    approved = _release(tmp_path, keys, name=f"{status}-approved")
    _edit_json(approved / MANIFEST_FILENAME, lambda d: d.__setitem__("lifecycle_status", status))
    assert _code(approved, _trust(keys)) == "not_approved"


def test_missing_approval_is_rejected(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    (package / APPROVAL_FILENAME).unlink()
    assert _code(package, _trust(keys)) == "approval_missing"


@pytest.mark.parametrize(
    ("trust_overrides", "expected"),
    [
        ({"revoked": True}, "key_revoked"),
        ({"approver_id": "someone-else"}, "approver_mismatch"),
        ({"allowed_models": ("nasj-wellness-anomaly-detector",)}, "approver_scope"),
        ({"valid_until": NOW - timedelta(days=2)}, "key_not_valid"),
    ],
)
def test_trust_store_constraints(
    tmp_path: Path, keys: dict[str, Any], trust_overrides: dict[str, Any], expected: str
) -> None:
    package = _release(tmp_path, keys)
    assert _code(package, _trust(keys, **trust_overrides)) == expected


def test_unknown_key_and_revoked_release(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    assert _code(package, TrustStore()) == "untrusted_key"
    digest = _verify(package, _trust(keys)).release_digest
    assert _code(package, _trust(keys, revoked_release_digests=(digest,))) == "release_revoked"


def test_expired_and_future_dated_approvals(tmp_path: Path, keys: dict[str, Any]) -> None:
    expired = _release(tmp_path, keys, name="exp", expires_at=NOW - timedelta(minutes=1))
    assert _code(expired, _trust(keys)) == "approval_expired"
    future = _release(tmp_path, keys, name="fut", approved_at=NOW + timedelta(hours=1))
    assert _code(future, _trust(keys)) == "approval_in_future"


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"target": "esp32s3_firmware"}, "runtime_not_approved"),
        ({"target": "portable_cpp"}, "runtime_not_approved"),
        ({"intended_use": "fatigue_scoring"}, "intended_use_mismatch"),
        ({"expected_class_ordering": tuple(reversed(CLASSES))}, "class_ordering_mismatch"),
        ({"expected_feature_schema_version": "2.0.0"}, "feature_schema_mismatch"),
    ],
)
def test_runtime_compatibility_checks(
    tmp_path: Path, keys: dict[str, Any], kwargs: dict[str, Any], expected: str
) -> None:
    package = _release(tmp_path, keys)
    assert _code(package, _trust(keys), **kwargs) == expected


def test_unlisted_and_missing_files(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    (package / "extra.bin").write_bytes(b"smuggled")
    assert _code(package, _trust(keys)) == "unlisted_files"
    (package / "extra.bin").unlink()
    (package / "normalization.json").unlink()
    assert _code(package, _trust(keys)) == "file_missing"


def test_symlinked_artifact_is_rejected(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    outside = tmp_path / "outside.hpp"
    shutil.copy(package / "model_fp32.hpp", outside)
    (package / "model_fp32.hpp").unlink()
    (package / "model_fp32.hpp").symlink_to(outside)
    assert _code(package, _trust(keys)) == "file_missing"


@pytest.mark.parametrize("bad", ["../escape.bin", "/abs/model.bin", "a/../b.bin", "release.json"])
def test_unsafe_manifest_paths_are_rejected(tmp_path: Path, bad: str) -> None:
    from nasj_ai.mlops.release import ReleaseFile

    with pytest.raises(ValueError):
        ReleaseFile(path=bad, sha256=HEX, role="other")


def test_manifest_is_immutable_once_written(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    manifest = ReleaseManifest.model_validate_json(
        (package / MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    with pytest.raises(FileExistsError):
        write_release_manifest(package, manifest)


def test_failure_description_is_label_safe(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path, keys)
    (package / "model_fp32.hpp").write_bytes(b"x")
    with pytest.raises(ReleaseVerificationError) as info:
        _verify(package, _trust(keys))
    assert describe_failure(info.value) == {
        "event": "model_release_rejected",
        "reason": "checksum_mismatch",
    }


# ------------------------------------------------------------------ legacy gate


def test_legacy_gate_no_longer_fails_open_on_missing_lifecycle() -> None:
    with pytest.raises(PermissionError):
        assert_model_approved_for_deployment({"approval_status": "approved"})


# ------------------------------------------------------------------ activation and rollback


class _TrustHolder:
    def __init__(self, trust: TrustStore) -> None:
        self.trust = trust

    def __call__(self) -> TrustStore:
        return self.trust


def _controller(tmp_path: Path, trust: TrustStore | _TrustHolder) -> ModelActivationController:
    holder = trust if isinstance(trust, _TrustHolder) else _TrustHolder(trust)
    return ModelActivationController(
        state_path=tmp_path / "state" / "activity.json",
        trust_loader=holder,
        target="python",
        intended_use=USE,
        expected_class_ordering=CLASSES,
        expected_feature_schema_version="1.0.0",
        clock=lambda: NOW,
        authorization=_profile(),
    )


def test_default_is_deterministic_fallback(tmp_path: Path, keys: dict[str, Any]) -> None:
    decision = _controller(tmp_path, _trust(keys)).decide()
    assert decision.mode == "deterministic_fallback"


def test_activation_disable_and_tamper_fallback(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path / "releases", keys, authorized=True)
    controller = _controller(tmp_path, _trust(keys))
    controller.activate(package, operator_id="ops-01")
    assert controller.decide().mode == "model"

    controller.disable(reason="incident 42")
    decision = controller.decide()
    assert (decision.mode, decision.reason) == ("deterministic_fallback", "incident 42")

    controller.activate(package, operator_id="ops-01")
    (package / WEIGHTS).write_bytes(b"tampered-after-activation")
    assert controller.decide().reason == "checksum_mismatch"


def test_failed_activation_leaves_state_unchanged(tmp_path: Path, keys: dict[str, Any]) -> None:
    good = _release(tmp_path / "releases", keys, authorized=True, name="v0.2.0")
    bad = _release(
        tmp_path / "releases", keys, authorized=True, name="v0.3.0", private=keys["other_private"]
    )
    controller = _controller(tmp_path, _trust(keys))
    controller.activate(good, operator_id="ops-01")
    with pytest.raises(ReleaseVerificationError):
        controller.activate(bad, operator_id="ops-01")
    state = controller.state()
    assert state.active is not None and state.active.model_version == "v0.2.0"


def test_corrupt_state_file_never_enables_a_model(tmp_path: Path, keys: dict[str, Any]) -> None:
    controller = _controller(tmp_path, _trust(keys))
    path = tmp_path / "state" / "activity.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"enabled": true, "active": "nonsense"}', encoding="utf-8")
    assert controller.decide().reason == "state_file_invalid"


def test_rollback_selects_last_known_good(tmp_path: Path, keys: dict[str, Any]) -> None:
    releases = tmp_path / "releases"
    v1 = _release(releases, keys, authorized=True, name="v0.1.0", weights=b"w1")
    v2 = _release(releases, keys, authorized=True, name="v0.2.0", weights=b"w2")
    v3 = _release(releases, keys, authorized=True, name="v0.3.0", weights=b"w3")
    holder = _TrustHolder(_trust(keys))
    controller = _controller(tmp_path, holder)
    for package in (v1, v2, v3):
        controller.activate(package, operator_id="ops-01")

    # v0.2.0 is later revoked, so rollback from v0.3.0 must skip it and land on v0.1.0.
    v2_digest = _verify(v2, _trust(keys)).release_digest
    holder.trust = _trust(keys, revoked_release_digests=(v2_digest,))
    state = controller.rollback(operator_id="ops-02", reason="v0.3.0 regression")
    assert state.active is not None and state.active.model_version == "v0.1.0"
    health = controller.post_rollback_health()
    assert health["inference_mode"] == "model" and health["model_version"] == "v0.1.0"


def test_rollback_without_valid_history_fails_closed(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(tmp_path / "releases", keys, authorized=True)
    controller = _controller(tmp_path, _trust(keys))
    controller.activate(package, operator_id="ops-01")
    state = controller.rollback(operator_id="ops-02", reason="drill")
    assert not state.enabled
    assert state.disabled_reason is not None
    assert state.disabled_reason.startswith("rollback_failed:no_previous_release")
    assert controller.decide().mode == "deterministic_fallback"


def test_research_digest_rejected_under_signed_renamed_release(
    tmp_path: Path, keys: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from nasj_ai.mlops import registry_gate
    from nasj_ai.mlops.release import sha256_file
    from nasj_ai.research.kumo_package import FROZEN

    live = _release(tmp_path, keys, name="healthy", authorized=True)
    renamed = _release(tmp_path, keys, name="imu-alias", weights=b"synthetic research weights")
    research_hash = sha256_file(renamed / "model_fp32.hpp")
    assert registry_gate.is_research_artifact_sha256(FROZEN.checkpoint)
    monkeypatch.setattr(
        registry_gate,
        "RESEARCH_ARTIFACT_SHA256",
        registry_gate.RESEARCH_ARTIFACT_SHA256 | {research_hash},
    )
    controller = ModelActivationController(
        state_path=tmp_path / "activation.json",
        trust_loader=lambda: _trust(keys),
        target="python",
        intended_use=USE,
        expected_class_ordering=CLASSES,
        expected_feature_schema_version="1.0.0",
        clock=lambda: NOW,
        authorization=_profile(),
    )
    controller.activate(live, operator_id="fixture")
    before = (tmp_path / "activation.json").read_bytes()
    # An alias is only an input to the same verifier. This mapping is a local fixture.
    hypothetical_aliases = {"production": renamed}
    with pytest.raises(ReleaseVerificationError, match="ineligible"):
        controller.activate(hypothetical_aliases["production"], operator_id="fixture")
    assert (tmp_path / "activation.json").read_bytes() == before
    assert controller.decide().mode == "model"
    assert _code(renamed, _trust(keys)) == "research_only"


def test_research_gate_refuses_approval_metadata_override() -> None:
    with pytest.raises(PermissionError, match="Research-only"):
        assert_model_approved_for_deployment(
            {
                "approval_status": "approved",
                "lifecycle_status": "approved",
                "model_name": "nasj-kumo-physiological-v1",
                "research_only": False,
            }
        )


@pytest.mark.parametrize(
    ("executable", "role"),
    [
        (b"synthetic opaque checkpoint", "model_weights"),
        (b"PK\x03\x04synthetic repackaged bytes", "model_weights"),
        (_numeric(b"different input", 76), "model_weights"),
        (_numeric(b"unsupported dtype", object_dtype=True), "model_weights"),
        (_numeric(b"role mismatch"), "model_header"),
    ],
)
def test_signed_executable_must_match_format(
    tmp_path: Path, keys: dict[str, Any], executable: bytes, role: str
) -> None:
    package = _release(tmp_path, keys, authorized=True, executable=executable, weight_role=role)
    assert _verify(package, _trust(keys))
    with pytest.raises(ReleaseVerificationError, match="executable_format"):
        _controller(tmp_path, _trust(keys)).activate(package, operator_id="fixture")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("model_name", "another-model"),
        ("model_version", "v9.0"),
        ("model_artifact_sha256", "b" * 64),
        ("policy_digest", "b" * 64),
        ("evaluation_dataset_id", "used"),
        ("evaluation_run_id", "unrelated-run"),
        ("evaluation_participants", 2),
        ("report", {"macro_f1": 0.99}),
    ],
)
def test_signed_qualification_must_match(
    tmp_path: Path, keys: dict[str, Any], field: str, value: object
) -> None:
    package = _release(
        tmp_path,
        keys,
        authorized=True,
        mutate_evidence=lambda record: record["evidence"].update({field: value}),
    )
    assert _verify(package, _trust(keys))
    with pytest.raises(ReleaseVerificationError, match="qualification_required"):
        _controller(tmp_path, _trust(keys)).activate(package, operator_id="fixture")


def test_qualification_freshness(tmp_path: Path, keys: dict[str, Any]) -> None:
    package = _release(
        tmp_path,
        keys,
        authorized=True,
        mutate_evidence=lambda record: record.update(
            evaluated_at=(NOW - timedelta(days=3)).isoformat()
        ),
    )
    with pytest.raises(ReleaseVerificationError, match="qualification_required"):
        _controller(tmp_path, _trust(keys)).activate(package, operator_id="fixture")


def test_unsigned_and_missing_qualification(tmp_path: Path, keys: dict[str, Any]) -> None:
    controller = _controller(tmp_path, _trust(keys))
    missing = _release(tmp_path, keys, name="missing", authorized=True, bind_qualification=False)
    with pytest.raises(ReleaseVerificationError, match="qualification_required"):
        controller.activate(missing, operator_id="fixture")
    modified = _release(tmp_path, keys, name="modified", authorized=True)
    _edit_json(modified / QUALIFICATION, lambda record: record.update(candidate_sha256=HEX))
    with pytest.raises(ReleaseVerificationError, match="checksum_mismatch"):
        controller.activate(modified, operator_id="fixture")


def test_startup_override_and_rollback_reject_unqualified(
    tmp_path: Path, keys: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    controller = _controller(tmp_path, _trust(keys))
    valid = _release(tmp_path, keys, name="valid", authorized=True)
    unqualified = _release(
        tmp_path, keys, name="unqualified", authorized=True, bind_qualification=False
    )
    controller.activate(valid, operator_id="fixture")
    state_file = tmp_path / "state" / "activity.json"
    monkeypatch.setenv("NASJ_MODEL_PATH", str(unqualified))
    assert controller.decide().executable is not None
    entry = {
        **json.loads(state_file.read_text())["active"],
        "package_dir": str(unqualified),
        "release_digest": _verify(unqualified, _trust(keys)).release_digest,
    }
    _edit_json(state_file, lambda record: record.update(history=[entry]))
    assert not controller.rollback(operator_id="fixture", reason="drill").enabled
    _edit_json(state_file, lambda record: record.update(enabled=True, active=entry))
    assert controller.decide().reason == "qualification_required"


def test_signed_release_with_incompatible_preprocessing(
    tmp_path: Path, keys: dict[str, Any]
) -> None:
    package = _release(
        tmp_path,
        keys,
        authorized=True,
        mutate_manifest={
            "preprocessing": {
                "version": "1.0.0",
                "sampling_hz": 20.0,
                "window_seconds": 10.0,
                "parameters_sha256": "b" * 64,
            }
        },
    )
    assert _verify(package, _trust(keys))
    with pytest.raises(ReleaseVerificationError, match="authorization_profile"):
        _controller(tmp_path, _trust(keys)).activate(package, operator_id="fixture")


def test_legacy_signed_header_is_reviewable_but_ineligible(
    tmp_path: Path, keys: dict[str, Any]
) -> None:
    package = _release(tmp_path, keys)
    assert _verify(package, _trust(keys))
    controller = _controller(tmp_path, _trust(keys))
    with pytest.raises(ReleaseVerificationError, match="authorization_profile"):
        controller.activate(package, operator_id="fixture")
    assert controller.decide().mode == "deterministic_fallback"
