"""Register the latest isolated Phase 2 synthetic run in local MLflow."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import yaml

from nasj_ai.mlops.config import ArtifactLoggingPolicy, TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker

ROOT = Path(__file__).resolve().parents[1]


def register(report_path: Path) -> str:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    raw = yaml.safe_load((ROOT / "configs/mlops/kumo_imu_phase2.yaml").read_text(encoding="utf-8"))
    tracker_config = TrackingConfig(
        tracking_uri=raw["tracking_uri"],
        experiment_name=raw["experiment_name"],
        run_name=f"imu-synthetic-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}",
        model_domain="wellness_anomaly",
        environment="development",
        seed=20261207,
        purpose="Isolated synthetic engineering comparison; not independent qualification",
        source_revision="ad459475d1302fc8365e7117e39837a8ecb6a7e3",
        artifact_policy=ArtifactLoggingPolicy(
            log_configs=True,
            log_evaluation_reports=True,
            allow_raw_dataset_upload=False,
            allow_pii_or_secrets=False,
        ),
    )
    tracker = ExperimentTracker(tracker_config.tracking_uri)
    with tracker.start_run(tracker_config, stage="research") as run:
        run.log_params(
            {
                "model_name": raw["model"]["name"],
                "model_sdk_commit": raw["model"]["sdk_commit"],
                "checkpoint_revision": raw["model"]["checkpoint_revision"],
                "checkpoint_sha256": raw["model"]["checkpoint_sha256"],
                "feature_schema_version": raw["feature_schema_version"],
                "dataset_name": report["dataset"],
                "dataset_version": "0.1.0",
                "split_policy": report["split_policy"],
                "reference_seed": report["reference_seed"],
                "evaluation_seed": report["evaluation_seed"],
                "participant_split_ids_sha256": "not_applicable_synthetic_no_participants",
                "reference_rows": report["reference_rows"],
                "evaluation_rows": report["evaluation_rows"],
                "execution_mode": "retrospective_batch_for_kumo_causal_for_baselines",
                "normalization_policy": report["threshold_policy"],
                "qualification_status": "research_only_unapproved",
            }
        )
        run.log_tags(
            {
                "qualification.status": "research_only_unapproved",
                "dataset.provenance": "seeded_synthetic_engineering_only",
                "dataset.independent": "false",
                "device.compatibility": "input-shape-smoke-only",
                "worker.activation_enabled": "false",
                "model.activation_enabled": "false",
            }
        )
        metrics: dict[str, float] = {}
        calibration_params: dict[str, float] = {}
        for name, comparison in report["comparisons"].items():
            prefix = name.replace("-", "_")
            point = comparison["point_metrics"]
            events = comparison["event_metrics"]
            calibration_params[f"{prefix}.calibration_threshold"] = float(comparison["threshold"])
            metrics[f"{prefix}.point_f1"] = float(point["f1"])
            metrics[f"{prefix}.point_precision"] = float(point["precision"])
            metrics[f"{prefix}.point_recall"] = float(point["recall"])
            metrics[f"{prefix}.event_recall"] = float(events["event_recall"])
            metrics[f"{prefix}.unmatched_events_per_hour"] = float(
                events["unmatched_events_per_hour"]
            )
            metrics[f"{prefix}.score_availability"] = float(point["score_availability"])
            if "peak_rss_bytes" in comparison:
                metrics[f"{prefix}.peak_rss_mb"] = float(comparison["peak_rss_bytes"]) / 1e6
            if "evaluation_worker_elapsed_s" in comparison:
                metrics[f"{prefix}.evaluation_worker_seconds"] = float(
                    comparison["evaluation_worker_elapsed_s"]
                )
        run.log_params(calibration_params)
        run.log_metrics(metrics)
        run.log_dict_artifact(report, "evaluation/synthetic_comparison.json")
        run.log_file_artifact(report_path, "evaluation")
        run.log_file_artifact(ROOT / "configs/wellness/anomaly_kumo_imu_phase2.yaml", "config")
        run.log_file_artifact(
            ROOT / "configs/wellness/imu_motion_anomaly_features_v1.json", "schema"
        )
        run.log_file_artifact(ROOT / "configs/wellness/kumo_imu_phase2_acceptance.yaml", "protocol")
        return run.run_id


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT
        / "models/artifacts/wellness/anomaly/kumo_imu_phase2/synthetic_comparison.json",
    )
    args = parser.parse_args()
    print(register(args.report))


if __name__ == "__main__":
    main()
