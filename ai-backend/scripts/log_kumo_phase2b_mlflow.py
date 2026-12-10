#!/usr/bin/env python3
"""Log the bounded Kumo Phase 2B diagnostic to the existing local MLflow experiment."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", type=Path, default=Path("docs/evidence/kumo-phase2b"))
    parser.add_argument("--experiment", default="nasj/wellness/kumo-imu-phase2")
    parser.add_argument(
        "--run-id", help="Append supplemental evidence to an existing diagnostic run"
    )
    args = parser.parse_args()
    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")
    if not tracking_uri.startswith("http://127.0.0.1:"):
        raise SystemExit(
            "This diagnostic writer is restricted to the local development MLflow server"
        )
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)
    experiment = client.get_experiment_by_name(args.experiment)
    if experiment is None or experiment.lifecycle_stage != "active":
        raise SystemExit(f"Existing active experiment not found: {args.experiment}")

    files = {
        "diagnostic": args.evidence_dir / "phase2b-diagnostic.json",
        "comparison": args.evidence_dir / "synthetic-comparison.json",
        "qualification": args.evidence_dir / "qualification.json",
        "fixture_manifest": args.evidence_dir / "synthetic-fixture-manifest.json",
        "features_plot": args.evidence_dir / "phase2b-input-features.png",
        "scores_plot": args.evidence_dir / "phase2b-reconstruction-scores.png",
        "baseline_profile": args.evidence_dir / "baseline-compute-profile.json",
        "acceptance_policy": Path("configs/wellness/kumo_imu_phase2_acceptance.yaml"),
        "feature_schema": Path("configs/wellness/imu_motion_anomaly_features_v1.json"),
        "inference_config": Path("configs/wellness/anomaly_kumo_imu_phase2.yaml"),
        "diagnostic_source": Path("scripts/diagnose_kumo_imu_phase2b.py"),
        "synthetic_comparator_source": Path("scripts/evaluate_kumo_imu_synthetic.py"),
        "baseline_profiler_source": Path("scripts/profile_kumo_imu_baselines.py"),
        "qualification_runner_source": Path("scripts/qualify_kumo_phase2b.py"),
    }
    for path in files.values():
        if not path.is_file():
            raise SystemExit(f"Required diagnostic artifact missing: {path}")
    report = json.loads(files["diagnostic"].read_text(encoding="utf-8"))
    manifest = json.loads(files["fixture_manifest"].read_text(encoding="utf-8"))
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain"], check=True, capture_output=True, text=True
        ).stdout
    )
    tags = {
        "git_revision": commit,
        "git_worktree_dirty": str(dirty).lower(),
        "qualification_status": "research_only_unapproved",
        "diagnostic_status": report["status"],
        "dataset_id": manifest["dataset_id"],
        "dataset_manifest_sha256": sha256(files["fixture_manifest"]),
        "evaluation_data_sha256": sha256(files["comparison"]),
        "feature_schema_version": report["sdk_inference_configuration"].get(
            "feature_schema_version", "imu-motion-anomaly/1.0.0"
        ),
        "feature_schema_sha256": sha256(files["feature_schema"]),
        "sdk_version": report["sdk_inference_configuration"]["sdk_version"],
        "sdk_git_commit": report["sdk_inference_configuration"]["sdk_git_commit"],
        "checkpoint_sha256": report["checkpoint"]["sha256"],
        "inference_config_sha256": sha256(files["inference_config"]),
        "acceptance_policy_sha256": sha256(files["acceptance_policy"]),
        "diagnostic_source_sha256": sha256(files["diagnostic_source"]),
        "synthetic_comparator_source_sha256": sha256(files["synthetic_comparator_source"]),
        "baseline_profiler_source_sha256": sha256(files["baseline_profiler_source"]),
        "qualification_runner_source_sha256": sha256(files["qualification_runner_source"]),
        "evaluation_policy": (
            "consumed synthetic fixture; unchanged reference threshold; 2-second event policy"
        ),
        "independent_qualification": "not_run",
        "operational_approval": "not_approved",
    }
    params = {
        "seed": 42,
        "evaluation_seed": manifest["evaluation_seed"],
        "reference_seed": manifest["reference_seed"],
        "nsample": report["sdk_inference_configuration"]["nsample"],
        "dpm_solver_steps": report["sdk_inference_configuration"]["dpm_solver_steps"],
        "torch_threads": report["budget"]["torch_threads"],
        "max_inference_calls": report["budget"]["max_inference_calls"],
        "threshold": report["evaluation_metrics"]["threshold"],
        "event_policy": "2-second cadence; isolated one-row flags excluded",
        "model_weights_changed": False,
        "held_out_data_tuned": False,
    }
    metrics = {
        "point_precision": report["evaluation_metrics"]["precision"],
        "point_recall": report["evaluation_metrics"]["recall"],
        "point_f1": report["evaluation_metrics"]["f1"],
        "event_recall": report["evaluation_metrics"]["event_metrics"]["event_recall"],
        "false_alerts_per_hour": report["evaluation_metrics"]["false_alerts_per_observation_hour"],
        "score_availability": report["evaluation_metrics"]["score_availability"],
        "evaluation_wall_seconds": report["evaluation_inference"]["wall_seconds"],
        "evaluation_cpu_seconds": report["evaluation_inference"]["process_cpu_seconds"],
        "peak_rss_mib": report["evaluation_inference"]["peak_rss_mib"],
        "throughput_rows_per_second": report["evaluation_inference"]["throughput_rows_per_second"],
        "causal_prefix_future_score_delta": report["causal_prefix_sdk_replay"]["max_score_delta"],
        "batch_future_preprocess_max_delta": report["retrospective_future_perturbation"][
            "prefix_max_preprocessed_value_delta"
        ],
    }
    baseline_profile = json.loads(files["baseline_profile"].read_text(encoding="utf-8"))
    for name, item in baseline_profile["comparisons"].items():
        metrics[f"{name}_point_f1"] = item["f1"]
        metrics[f"{name}_event_recall"] = item["event_recall"]
        metrics[f"{name}_cpu_seconds"] = item["cpu_seconds_scoring_reference_and_evaluation"]
        metrics[f"{name}_throughput_rows_per_second"] = item[
            "throughput_evaluation_rows_per_second"
        ]
        metrics[f"{name}_peak_rss_mib"] = item["process_peak_rss_bytes"] / (1024 * 1024)
    if args.run_id and client.get_run(args.run_id).info.experiment_id != experiment.experiment_id:
        raise SystemExit("Refusing to append diagnostic evidence to a different experiment")
    run_context = (
        mlflow.start_run(run_id=args.run_id)
        if args.run_id
        else mlflow.start_run(
            experiment_id=experiment.experiment_id,
            run_name="kumo-imu-phase2b-diagnostic-2026-12-07",
        )
    )
    with run_context as run:
        mlflow.set_tags(tags)
        mlflow.log_params(params)
        mlflow.log_metrics(metrics)
        for label, path in files.items():
            mlflow.log_artifact(str(path), artifact_path=label)
        mlflow.set_tag("mlflow_run_id", run.info.run_id)
        mlflow.set_tag("baseline_profile_sha256", sha256(files["baseline_profile"]))
        print(
            json.dumps(
                {
                    "experiment_id": experiment.experiment_id,
                    "run_id": run.info.run_id,
                    "artifact_count": len(files),
                }
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
