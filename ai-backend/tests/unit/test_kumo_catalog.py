import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from nasj_ai.mlops.activation import ActivationEntry, ActivationState, ModelActivationController
from nasj_ai.mlops.registry import REGISTERED_MODEL_NAMES
from nasj_ai.mlops.registry_gate import assert_model_approved_for_deployment
from nasj_ai.mlops.release import ReleaseVerificationError, TrustStore
from nasj_ai.research import kumo_catalog as catalog
from nasj_ai.research import kumo_catalog_cli as cli
from nasj_ai.research.archive import Rejected, create_private
from nasj_ai.research.kumo_history import MODELS, RECEIPT_ID, RECEIPT_SHA, digest
from nasj_ai.research.kumo_mlflow import EXPERIMENT
from nasj_ai.research.kumo_package import ARCHIVE, CHECKPOINT, FROZEN, THRESHOLDS
from nasj_ai.research.kumo_store import encode
from nasj_ai.wellness.compatibility import (
    DEVICES,
    ChannelRequirement,
    ModelInputRequirements,
    check_compatibility,
)
from nasj_ai.wellness.compatibility import (
    MODELS as COMPATIBILITY_MODELS,
)
from nasj_ai.wellness.tinyml.artifacts import load_mlp_artifact_bundle, load_rf_artifact_bundle

HASH = "1" * 64


def signed_fields(value: dict[str, Any]) -> bytes:
    content = {key: item for key, item in value.items() if key != "descriptor_identity"}
    return encode({**content, "descriptor_identity": digest(encode(content))})


@pytest.fixture
def history() -> dict[str, Any]:
    keys = [*MODELS, "uncertainty", "ablation-summary"]
    keys += [f"ablation-{arm}-{seed}" for arm in ("a", "b") for seed in (42, 43, 44)]
    keys += [f"benchmark-{n}" for n in range(6)]
    return {
        "status": "VERIFIED",
        "experiment": EXPERIMENT,
        "experiment_id": "99",
        "batch_identity": catalog.BATCH,
        "runs": {key: f"{n:032x}" for n, key in enumerate(keys)},
    }


@pytest.fixture
def fields(history: dict[str, Any]) -> dict[str, Any]:
    file_ref = {"path": "artifacts/reference.json", "sha256": HASH}
    dataset = {
        "name": "synthetic fixture",
        "version": "1.0",
        "doi": "fixture",
        "manifest": file_ref,
        "features": file_ref,
    }
    lineage = catalog.historical(history)
    benchmark = {"mean_latency_ms": "6000.001", "peak_process_rss_mib": "900.01"}
    agreement = {"flag_agreement_pct": "87.5", "matched_windows": 8}
    return {
        "schema_version": "nasj.research-model/1",
        "candidate": catalog.CANDIDATE,
        "candidate_version": catalog.VERSION,
        "model_domain": "physiological_anomaly_research",
        "model_family": "NVIDIA Kumo-Anomaly",
        "purpose": "historical physiological anomaly research",
        "classification": "private_research_only",
        "artifact_format": "pytorch_checkpoint_pth",
        "executability": "unqualified_research_artifact",
        "reserved_mlflow_namespace": catalog.RESERVED_NAMESPACE,
        "registration_status": catalog.DEFERRED,
        "executable_registry_version": None,
        "production_release_version": None,
        "package": {
            "version": "1.0.0",
            "archive_sha256": FROZEN.hashes[ARCHIVE],
            "receipt_identity": RECEIPT_ID,
            "receipt_sha256": RECEIPT_SHA,
            "selected_epoch": 4,
            "checkpoint": {"path": "artifacts/" + CHECKPOINT, "sha256": FROZEN.checkpoint},
            "thresholds": {"path": "artifacts/" + THRESHOLDS, "sha256": FROZEN.thresholds},
            **dict.fromkeys(
                (
                    "config",
                    "adapter",
                    "reconstruction_policy",
                    "environment",
                    "dependencies",
                    "evaluation_protocol",
                ),
                file_ref,
            ),
            "upstream_git_revision": "1" * 40,
            "pretrained_revision": "2" * 40,
        },
        "historical": lineage,
        "datasets": {
            "primary": dataset,
            "external": dataset,
            "split_manifest": file_ref,
            "external_evaluation_plan": file_ref,
            "reference_addendum": file_ref,
            "partitions": dict.fromkeys(
                ("train", "validation", "internal_test", "external_evaluation"), HASH
            ),
            "reference_interval_status": "candidate_not_ground_truth",
            "exact_export_alignment_verified": False,
            "clinical_normality_verified": False,
        },
        "archived_contract": {
            "features": catalog.FEATURES,
            "units": catalog.UNITS,
            "targets": catalog.FEATURES[:2],
            "motion_context": catalog.FEATURES[2:],
            "feature_hz": 1,
            "window_s": 100,
            "history_s": 90,
            "target_s": 10,
            "scoring_stride_s": 5,
            "engineered_features": 4,
            "padded_channels": 40,
            "reconstruction_samples": 3,
            "dpm_solver_steps": 20,
            "parameters": 2439169,
            "scaler_fit_partition": "train",
            "padding_observed": False,
            "padding_scored": False,
        },
        "qualification": {
            key: key
            in {
                "research_only",
                "internal_test_partition_consumed",
                "external_evaluation_partition_consumed",
            }
            for key in catalog.Qualification.model_fields
        },
        "resources": {
            "environment": "kaggle",
            "proposed_latency_limit_ms": 5000,
            "proposed_rss_limit_mib": 512,
            "cpu_1_thread": benchmark,
            "cpu_2_threads": benchmark,
            "t4": benchmark,
            "cpu_1_thread_agreement": agreement,
            "cpu_2_threads_agreement": agreement,
            "cpu_exceeds_both_limits": True,
            "summary": file_ref,
            "agreement": file_ref,
        },
        "baselines": [
            {
                "method": method,
                "definition": {"window": 30},
                "frozen_threshold": 0.1,
                "historical_run_id": lineage["evaluation_runs"][method],
                "future_operational_candidate": method == "rolling_median_30s",
            }
            for method in catalog.BASELINES
        ],
        "baseline_definition_source": file_ref,
        "baseline_implementation_source": file_ref,
        "limitations": ["synthetic fixture"],
        "implementation": {"git_head": "1" * 40, "source_sha256": HASH},
    }


@pytest.mark.parametrize(
    ("area", "key", "value"),
    [
        ("package", "checkpoint", {"path": "artifacts/bad.pth", "sha256": HASH}),
        ("package", "thresholds", {"path": "artifacts/bad.json", "sha256": HASH}),
        ("package", "receipt_identity", HASH),
        ("package", "receipt_sha256", HASH),
        ("historical", "batch_identity", HASH),
        ("historical", "canonical_run_id", "3" * 32),
        ("qualification", "research_only", False),
        ("qualification", "production_approved", True),
        ("", "model_domain", "imu"),
        ("", "executable_registry_version", "1"),
    ],
)
def test_rejects_conflicting_fields(
    fields: dict[str, Any], area: str, key: str, value: Any
) -> None:
    target = fields[area] if area else fields
    target[key] = value
    with pytest.raises(ValidationError):
        catalog.ResearchDescriptor.model_validate_json(signed_fields(fields))


def test_missing_metadata_and_history(fields: dict[str, Any], history: dict[str, Any]) -> None:
    del fields["package"]["adapter"]
    with pytest.raises(ValidationError):
        catalog.ResearchDescriptor.model_validate_json(signed_fields(fields))
    del history["runs"][MODELS[1]]
    with pytest.raises(Rejected, match="Missing historical run"):
        catalog.historical(history)


def test_publication_recovery_concurrency_and_conflict(
    fields: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = signed_fields(fields)
    descriptor = catalog.ResearchDescriptor.model_validate_json(raw)
    assert descriptor.registration_status == catalog.DEFERRED
    assert descriptor.qualification.research_only and descriptor.production_release_version is None
    with create_private(tmp_path / cli.STAGING) as interrupted:
        interrupted.write(b"partial")
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(cli.publish, tmp_path, raw) for _ in range(2)]
        results = {future.result() for future in futures}
    assert results == {("CREATED", True), ("ALREADY_CREATED", False)}
    complete = tmp_path / cli.FILENAME
    assert complete.read_bytes() == raw and complete.stat().st_mode & 0o077 == 0
    assert not (tmp_path / cli.STAGING).exists()
    fields["limitations"] = ["different"]
    with pytest.raises(Rejected, match="conflicts"):
        cli.publish(tmp_path, signed_fields(fields))
    assert complete.read_bytes() == raw
    complete.write_bytes(raw.replace(b"synthetic fixture", b"corrupted fixture"))
    with pytest.raises(ValidationError):
        cli.verify_descriptor(complete, raw)
    assert len(list(tmp_path.glob("*.json"))) == 1
    monkeypatch.setattr(Path, "rename", Mock(side_effect=OSError("interrupted rename")))
    other = tmp_path / "other"
    other.mkdir(mode=0o700)
    with pytest.raises(OSError):
        cli.publish(other, raw)
    assert not (other / cli.FILENAME).exists()


def test_rejects_catalog_inside_package_store(tmp_path: Path) -> None:
    packages = tmp_path / "packages"
    package = packages / "sha256" / HASH
    with pytest.raises(Rejected, match="separate"):
        cli.catalog_directory(package / "catalog", package)


def test_existing_discovery_activation_fallback_rollback_and_imu_reject(
    fields: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = signed_fields(fields)
    descriptor = catalog.ResearchDescriptor.model_validate_json(raw)
    assert catalog.RESERVED_NAMESPACE not in REGISTERED_MODEL_NAMES.values()
    assert descriptor.candidate not in COMPATIBILITY_MODELS
    cli.publish(tmp_path, raw)
    with pytest.raises(PermissionError):
        assert_model_approved_for_deployment(json.loads(raw))
    forbid = Mock(side_effect=AssertionError("unexpected deserialization or execution"))
    monkeypatch.setattr("joblib.load", forbid)
    monkeypatch.setattr("pickle.load", forbid)
    monkeypatch.setattr("subprocess.Popen", forbid)
    for load in (load_mlp_artifact_bundle, load_rf_artifact_bundle):
        with pytest.raises(FileNotFoundError, match="manifest.json"):
            load(tmp_path)
    controller = ModelActivationController(
        state_path=tmp_path / "activation.json",
        trust_loader=TrustStore,
        target="python",
        intended_use="imu",
        expected_class_ordering=("normal", "anomaly"),
        expected_feature_schema_version="imu-v1",
    )
    with pytest.raises(ReleaseVerificationError, match="release.json"):
        controller.activate(tmp_path, operator_id="fixture")
    assert controller.decide().mode == "deterministic_fallback"
    from datetime import UTC, datetime

    entry = ActivationEntry(
        release_digest=HASH,
        model_name=descriptor.candidate,
        model_version=descriptor.candidate_version,
        package_dir=str(tmp_path),
        activated_at=datetime.now(UTC),
        activated_by="fixture",
    )
    state = ActivationState(enabled=True, active=entry, history=(entry,))
    (tmp_path / "activation.json").write_text(state.model_dump_json())
    assert controller.decide().mode == "deterministic_fallback"
    (tmp_path / "activation.json").write_text(
        ActivationState(enabled=True, history=(entry,)).model_dump_json()
    )
    assert not controller.rollback(operator_id="fixture", reason="fixture").enabled
    contract = descriptor.archived_contract
    model = ModelInputRequirements(
        model_id=descriptor.candidate,
        status="research_only",
        window_seconds=contract.window_s,
        channels=tuple(
            ChannelRequirement(key, unit, contract.feature_hz)
            for key, unit in zip(contract.features, contract.units, strict=True)
        ),
        execution_mode="retrospective_batch",
        missing_value_behaviour="unqualified",
        signal_quality_requirements=(),
        preprocessing="archive",
        runtime_dependencies=(),
        runtime_targets=(),
        limitations=descriptor.limitations,
    )
    result = check_compatibility(model, DEVICES["nasj-bracelet-phase6a"])
    assert not result.compatible
    assert any("eda_us" in blocker for blocker in result.blockers)
    assert any("hr_bpm" in blocker for blocker in result.blockers)
    forbid.assert_not_called()


def test_cli_uses_verification_only(
    history: dict[str, Any], fields: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = Mock()
    coordinator = Mock()
    coordinator.execute.return_value = history
    monkeypatch.setattr(cli, "ExperimentTracker", Mock(return_value=registry))
    monkeypatch.setattr(cli, "HistoricalTracker", Mock(return_value=coordinator))
    monkeypatch.setattr(cli, "Evidence", Mock())
    monkeypatch.setattr(cli, "build_plan", Mock(return_value=[]))
    descriptor = catalog.ResearchDescriptor.model_validate_json(signed_fields(fields))
    monkeypatch.setattr(cli, "build_descriptor", Mock(return_value=descriptor))
    package = tmp_path / "packages" / "sha256" / HASH
    storage = tmp_path / "catalog"
    args = ["--package", str(package), "--storage", str(storage), "--json"]
    assert cli.main(["plan", *args]) == 0
    assert not storage.exists()
    assert cli.main(["create", *args]) == 0
    coordinator.execute.assert_called_with([], "verify")
    registry.client.create_model_version.assert_not_called()
    registry.client.create_registered_model.assert_not_called()
    registry.client.set_registered_model_alias.assert_not_called()
