from pathlib import Path

import pytest
from pydantic import ValidationError

from nasj_ai.mlops.config import (
    EXPERIMENTS,
    MLopsSettings,
    TrackingConfig,
    is_secret_key,
    load_tracking_config,
)
from nasj_ai.mlops.lineage import (
    collect_reproducibility_metadata,
    verify_and_build_lineage,
)
from nasj_ai.mlops.registry import (
    REGISTERED_MODEL_NAMES,
    SMOKE_TEST_MODEL_NAME,
    ApprovalRequest,
    register_smoke_test_model,
    write_artificial_smoke_fixture,
)
from nasj_ai.mlops.tracking import ExperimentTracker, TrackingError
from nasj_ai.wellness.datasets.config import load_yaml_dict
from nasj_ai.wellness.datasets.generators.release import (
    SyntheticDatasetConfig,
    generate_synthetic_releases,
)
from nasj_ai.wellness.datasets.storage import sha256_file


def test_tracking_config_validation_and_env_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NASJ_MLOPS_TRACKING_URI", "http://127.0.0.1:5055")
    monkeypatch.setenv("NASJ_MLOPS_ENVIRONMENT", "test")
    settings = MLopsSettings()
    cfg = load_tracking_config(Path("configs/mlops/tracking.yaml"), settings=settings)
    assert cfg.tracking_uri == "http://127.0.0.1:5055"
    assert cfg.environment == "test"

    with pytest.raises(ValidationError):
        TrackingConfig(
            tracking_uri="https://public.example.com",
            experiment_name=EXPERIMENTS["smoke_tests"],
            run_name="bad-uri",
            model_domain="mlops_smoke",
            purpose="Should reject non-local URI",
        )


def test_secret_key_detection() -> None:
    assert is_secret_key("api_key")
    assert is_secret_key("auth_token")
    assert not is_secret_key("learning_rate")


def test_tracker_lifecycle_artifacts_and_failure_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    store_uri = (tmp_path / "mlruns").as_uri()
    tracker = ExperimentTracker(store_uri)
    cfg = TrackingConfig(
        tracking_uri=store_uri,
        experiment_name=EXPERIMENTS["smoke_tests"],
        run_name="unit-test-run",
        model_domain="mlops_smoke",
        purpose="Unit test tracking lifecycle",
    )

    exp_id_1 = tracker.ensure_experiment(cfg.experiment_name)
    exp_id_2 = tracker.ensure_experiment(cfg.experiment_name)
    assert exp_id_1 == exp_id_2

    with tracker.start_run(cfg) as run:
        run.log_params({"alpha": 0.5})
        run.log_metrics({"synthetic_smoke/accuracy": 0.9})
        run.log_dict_artifact({"ok": True}, "evaluation/report.json")
        with pytest.raises(ValueError, match="Refusing to log potential secret"):
            run.log_params({"api_key": "secret"})
        run_id = run.run_id

    fetched = tracker.get_run(run_id)
    assert fetched.info.status == "FINISHED"
    dl = tracker.download_artifact(run_id, "evaluation/report.json", tmp_path / "dl")
    assert dl.exists()

    # Failed run marks status FAILED
    failed_id: str | None = None
    with pytest.raises(RuntimeError, match="boom"):
        with tracker.start_run(cfg) as run:
            failed_id = run.run_id
            raise RuntimeError("boom")
    assert failed_id is not None
    assert tracker.get_run(failed_id).info.status == "FAILED"


def test_tracker_unavailable_server_raises_tracking_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_TIMEOUT", "1")
    tracker = ExperimentTracker("http://127.0.0.1:59999")
    with pytest.raises(TrackingError):
        tracker.ensure_experiment("nasj/mlops/smoke-tests")


def test_lineage_verification_superseded_and_leakage_checks(tmp_path: Path) -> None:
    synth_cfg = SyntheticDatasetConfig.model_validate(
        load_yaml_dict(Path("configs/wellness/synthetic.yaml"))
    )
    generate_synthetic_releases(
        cfg=synth_cfg,
        output_dir=tmp_path / "synth",
        version="v0.1.0",
        seed=42,
    )
    rel = tmp_path / "synth" / "activity" / "v0.1.0"

    lineage = verify_and_build_lineage(
        rel,
        selected_features=["accel_x_g", "accel_y_g", "accel_z_g"],
        label_taxonomy="synthetic_4class",
        qualification_status="synthetic_fixture",
    )
    assert lineage.dataset_name == "synthetic_imu_activity"

    with pytest.raises(ValueError, match="Disallowed feature columns"):
        verify_and_build_lineage(
            rel,
            selected_features=["accel_x_g", "participant_id"],
            label_taxonomy="synthetic_4class",
            qualification_status="synthetic_fixture",
        )

    with pytest.raises(ValueError, match="Disallowed feature columns"):
        verify_and_build_lineage(
            rel,
            selected_features=["motion_energy", "reference_hr_bpm"],
            label_taxonomy="kumo",
            qualification_status="synthetic_fixture",
        )

    # Tampered artifact fails verification
    (rel / "train.parquet").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        verify_and_build_lineage(
            rel,
            selected_features=["accel_x_g"],
            label_taxonomy="synthetic_4class",
            qualification_status="synthetic_fixture",
        )


def test_reproducibility_metadata_and_approval_policy() -> None:
    repro = collect_reproducibility_metadata(config_checksum="a" * 64, seed=42)
    assert repro["seed"] == 42
    assert "python_version" in repro

    valid = ApprovalRequest(
        model_name=REGISTERED_MODEL_NAMES["activity"],
        model_version="1",
        run_id="run_123",
        dataset_version="v0.1.0",
        dataset_lineage_reproducible=True,
        git_dirty=False,
        evaluation_completed=True,
        required_metrics={"validation/macro_f1": 0.85},
        model_artifact_checksum="b" * 64,
        evaluation_report_path="evaluation/report.json",
        known_limitations=["Prototype trained on WISDM proxy labels."],
        runtime_compatible=True,
        human_approved=True,
        approver_id="senior_ml_lead",
    )
    assert valid.human_approved is True

    # Dirty tree or missing human approval rejected
    with pytest.raises(ValidationError):
        ApprovalRequest(**{**valid.model_dump(), "git_dirty": True})
    with pytest.raises(ValidationError):
        ApprovalRequest(**{**valid.model_dump(), "human_approved": False})


def test_smoke_model_registration_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    store_uri = (tmp_path / "mlruns").as_uri()
    tracker = ExperimentTracker(store_uri)
    cfg = TrackingConfig(
        tracking_uri=store_uri,
        experiment_name=EXPERIMENTS["smoke_tests"],
        run_name="registry-unit-test",
        model_domain="mlops_smoke",
        purpose="Test isolated smoke registry",
    )
    with tracker.start_run(cfg) as run:
        fixture = write_artificial_smoke_fixture(tmp_path / "fixture.json")
        run.log_file_artifact(fixture, artifact_path="smoke_model")
        ver = register_smoke_test_model(
            tracker.client,
            run_id=run.run_id,
            artifact_subpath="smoke_model",
            dataset_version="v0.1.0",
            artifact_checksum=sha256_file(fixture),
        )
    assert ver == "1"
    mv = tracker.client.get_model_version_by_alias(SMOKE_TEST_MODEL_NAME, "smoke-test")
    assert str(mv.version) == "1"
