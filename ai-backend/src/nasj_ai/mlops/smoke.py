"""End-to-end MLflow smoke test for tracking, lineage, artifacts, and registry."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

from nasj_ai.mlops.config import EXPERIMENTS, MLopsSettings, TrackingConfig
from nasj_ai.mlops.lineage import DatasetLineageRecord, verify_and_build_lineage
from nasj_ai.mlops.registry import register_smoke_test_model, write_artificial_smoke_fixture
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.datasets.config import load_yaml_dict
from nasj_ai.wellness.datasets.generators.release import (
    SyntheticDatasetConfig,
    generate_synthetic_releases,
)
from nasj_ai.wellness.datasets.storage import sha256_file


def run_smoke_experiment(tracking_uri: str | None = None) -> dict[str, Any]:
    """Run end-to-end MLflow smoke experiment and verify artifact retrieval."""
    settings = MLopsSettings()
    uri = tracking_uri or settings.tracking_uri
    tracker = ExperimentTracker(uri)

    with tempfile.TemporaryDirectory(prefix="nasj_mlops_smoke_") as tmp:
        tmp_path = Path(tmp)
        synth_cfg = SyntheticDatasetConfig.model_validate(
            load_yaml_dict(Path("configs/wellness/synthetic.yaml"))
        )
        generate_synthetic_releases(
            cfg=synth_cfg,
            output_dir=tmp_path / "synthetic",
            version="v0.1.0",
            seed=42,
        )
        synth_lineage = verify_and_build_lineage(
            tmp_path / "synthetic" / "activity" / "v0.1.0",
            selected_features=["accel_x_g", "accel_y_g", "accel_z_g"],
            label_taxonomy="synthetic_4class",
            qualification_status="synthetic_smoke_fixture",
        )

        smoke_cfg = TrackingConfig(
            tracking_uri=uri,
            experiment_name=EXPERIMENTS["smoke_tests"],
            run_name="mlops-smoke-test-v1",
            model_domain="mlops_smoke",
            seed=42,
            purpose="End-to-end MLflow infrastructure smoke verification",
        )

        report_payload = {
            "report_type": "synthetic_infrastructure_smoke_test",
            "is_real_model": False,
            "synthetic_metrics": {"macro_f1": 0.0, "accuracy": 0.0},
            "dataset_identity": synth_lineage.dataset_identity,
        }

        with tracker.start_run(smoke_cfg, lineage=[synth_lineage], stage="smoke_test") as run:
            run.log_metrics({"synthetic_smoke/macro_f1": 0.0, "synthetic_smoke/accuracy": 0.0})
            run.log_dict_artifact(report_payload, "evaluation/smoke_report.json")
            fixture_path = write_artificial_smoke_fixture(tmp_path / "smoke_fixture.json")
            fixture_sha = sha256_file(fixture_path)
            run.log_file_artifact(fixture_path, artifact_path="smoke_model")
            smoke_run_id = run.run_id
            smoke_exp_id = run.experiment_id

        # Retrieve and verify logged run and artifact
        fetched = tracker.get_run(smoke_run_id)
        assert fetched.info.status == "FINISHED"
        downloaded = tracker.download_artifact(
            smoke_run_id, "evaluation/smoke_report.json", tmp_path / "dl"
        )
        retrieved_report = json.loads(downloaded.read_text(encoding="utf-8"))
        assert retrieved_report == report_payload

        model_ver = register_smoke_test_model(
            tracker.client,
            run_id=smoke_run_id,
            artifact_subpath="smoke_model",
            dataset_version=synth_lineage.dataset_version,
            artifact_checksum=fixture_sha,
        )

    # Optional lineage-only runs for approved public datasets if present locally
    lineage_runs: dict[str, str] = {}
    wisdm_dir = Path("data/processed/wellness/activity/wisdm/v0.1.0")
    if wisdm_dir.exists():
        w_lineage = verify_and_build_lineage(
            wisdm_dir,
            selected_features=[
                "accel_x_g",
                "accel_y_g",
                "accel_z_g",
                "gyro_x_dps",
                "gyro_y_dps",
                "gyro_z_dps",
            ],
            label_taxonomy="development_proxy_4class",
            qualification_status="qualified_for_prototype",
        )
        lineage_runs["wisdm_v0.1.0"] = _log_lineage_only_run(
            tracker,
            uri=uri,
            experiment_name=EXPERIMENTS["activity_recognition"],
            run_name="wisdm-v0.1.0-lineage-check",
            model_domain="wellness_activity",
            lineage=w_lineage,
        )

    dalia_dir = Path("data/processed/wellness/physiological/ppg_dalia/v0.1.2")
    if dalia_dir.exists():
        d_lineage = verify_and_build_lineage(
            dalia_dir,
            selected_features=["motion_energy", "eda_us"],
            label_taxonomy="controlled_anomaly_evaluation",
            qualification_status="conditional_pass_motion_eda_only",
        )
        lineage_runs["ppg_dalia_v0.1.2"] = _log_lineage_only_run(
            tracker,
            uri=uri,
            experiment_name=EXPERIMENTS["anomaly_detection"],
            run_name="ppg-dalia-v0.1.2-lineage-check",
            model_domain="wellness_anomaly",
            lineage=d_lineage,
        )

    return {
        "tracking_uri": uri,
        "smoke_experiment_id": smoke_exp_id,
        "smoke_run_id": smoke_run_id,
        "smoke_model_version": model_ver,
        "artifact_verified": True,
        "lineage_runs": lineage_runs,
    }


def _log_lineage_only_run(
    tracker: ExperimentTracker,
    *,
    uri: str,
    experiment_name: str,
    run_name: str,
    model_domain: Any,
    lineage: DatasetLineageRecord,
) -> str:
    cfg = TrackingConfig(
        tracking_uri=uri,
        experiment_name=experiment_name,
        run_name=run_name,
        model_domain=model_domain,
        seed=42,
        purpose="Dataset lineage verification run (no model training)",
    )
    with tracker.start_run(cfg, lineage=[lineage], stage="lineage_verification") as run:
        return run.run_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nasj_ai.mlops.smoke")
    parser.add_argument("--tracking-uri", default=None)
    args = parser.parse_args(argv)
    result = run_smoke_experiment(tracking_uri=args.tracking_uri)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
