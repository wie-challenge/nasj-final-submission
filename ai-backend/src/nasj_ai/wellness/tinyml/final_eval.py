"""Phase 3E dedicated held-out test evaluation, immutable packaging, and registry candidate."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import numpy as np
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.registry import REGISTERED_MODEL_NAMES
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.datasets.storage import publish_release, sha256_file, write_json
from nasj_ai.wellness.tinyml.artifacts import load_mlp_artifact_bundle
from nasj_ai.wellness.tinyml.data import load_activity_split
from nasj_ai.wellness.tinyml.evaluation import DEVELOPMENT_LABELS, compute_multiclass_metrics
from nasj_ai.wellness.tinyml.features import feature_names
from nasj_ai.wellness.tinyml.selection import (
    DEFAULT_DATASET_DIR,
    ModelSelectionRecord,
    evaluate_split_all_candidates,
    verify_selection_record,
)

FINAL_EVAL_RUN_NAMES: dict[str, str] = {
    "candidate_a_rf_overall": "activity-final-evaluation-rf-overall-v1",
    "candidate_b_rf_compact": "activity-final-evaluation-rf-compact-v1",
    "candidate_c_mlp_unweighted": "activity-final-evaluation-mlp-unweighted-v1",
    "candidate_d_mlp_compact_l2": "activity-final-evaluation-mlp-weighted-l2-v1",
    "candidate_e_mlp_minimal": "activity-final-evaluation-mlp-minimal-v1",
    "deterministic_combined_005g_gyro10": "activity-final-evaluation-deterministic-v1",
}


def compute_participant_bootstrap_ci(
    y_true: list[str],
    y_pred: list[str],
    participant_ids: list[str],
    *,
    n_boot: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute participant-level grouped bootstrap 95% CIs for macro F1 and balanced accuracy."""
    by_pid: dict[str, list[int]] = {}
    for idx, pid in enumerate(participant_ids):
        by_pid.setdefault(pid, []).append(idx)

    pids = sorted(by_pid.keys())
    n_p = len(pids)
    rng = np.random.default_rng(seed)

    macro_f1s: list[float] = []
    bal_accs: list[float] = []
    for _ in range(n_boot):
        sampled_pids = rng.choice(pids, size=n_p, replace=True)
        yt_b: list[str] = []
        yp_b: list[str] = []
        for pid in sampled_pids:
            for idx in by_pid[str(pid)]:
                yt_b.append(y_true[idx])
                yp_b.append(y_pred[idx])
        m = compute_multiclass_metrics(yt_b, yp_b, labels=DEVELOPMENT_LABELS)
        macro_f1s.append(float(m["macro_f1"]))
        bal_accs.append(float(m["balanced_accuracy"]))

    return {
        "method": "participant_cluster_bootstrap",
        "num_participants": n_p,
        "n_bootstrap": n_boot,
        "seed": seed,
        "macro_f1_ci95": [
            round(float(np.percentile(macro_f1s, 2.5)), 6),
            round(float(np.percentile(macro_f1s, 97.5)), 6),
        ],
        "balanced_accuracy_ci95": [
            round(float(np.percentile(bal_accs, 2.5)), 6),
            round(float(np.percentile(bal_accs, 97.5)), 6),
        ],
        "limitation_note": (
            f"Only {n_p} held-out participants; cluster bootstrap intervals remain wide "
            "and do not generalize beyond WISDM watch ADL subjects."
        ),
    }


def _check_acceptance(
    record: ModelSelectionRecord,
    primary_val: dict[str, Any],
    primary_test: dict[str, Any],
) -> dict[str, Any]:
    mc = primary_test["multiclass"]
    part = primary_test["participant_summary"]
    motion = primary_test["common_motion_projection"]
    val_mc = primary_val["multiclass"]

    macro_f1_drop = float(val_mc["macro_f1"]) - float(mc["macro_f1"])
    checks = {
        "min_test_macro_f1": (
            float(mc["macro_f1"]) >= record.acceptance_criteria["min_test_macro_f1"]
        ),
        "min_test_balanced_accuracy": (
            float(mc["balanced_accuracy"])
            >= record.acceptance_criteria["min_test_balanced_accuracy"]
        ),
        "min_test_manual_work_recall": (
            float(mc["per_class"]["manual_work_proxy"]["recall"])
            >= record.acceptance_criteria["min_test_manual_work_recall"]
        ),
        "min_test_worst_participant_macro_f1": (
            float(part["macro_f1"]["min"])
            >= record.acceptance_criteria["min_test_worst_participant_macro_f1"]
        ),
        "max_validation_to_test_macro_f1_drop": (
            macro_f1_drop <= record.failure_criteria["max_validation_to_test_macro_f1_drop"]
        ),
        "max_manual_work_false_low_motion_rate": (
            float(motion["manual_work_false_low_motion_rate_full"])
            <= record.failure_criteria["max_manual_work_false_low_motion_rate"]
        ),
    }
    return {
        "all_passed": all(checks.values()),
        "checks": checks,
        "validation_to_test_macro_f1_delta": round(-macro_f1_drop, 6),
    }


def run_final_test_evaluation(
    *,
    selection_record_path: Path,
    validation_report_path: Path,
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    allow_test: bool = False,
    tracking_uri: str = "http://127.0.0.1:5000",
    experiment_name: str = "nasj/wellness/activity-recognition",
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Execute authorized held-out test evaluation using a verified frozen selection record."""
    if not allow_test:
        raise PermissionError(
            "Final held-out test evaluation requires explicit allow_test=True authorization."
        )

    record = verify_selection_record(selection_record_path)
    selection_sha = sha256_file(selection_record_path)
    val_report = json.loads(validation_report_path.read_text(encoding="utf-8"))

    test_data = load_activity_split(dataset_dir, "test", expected_window_length=40, allow_test=True)
    if test_data.lineage.dataset_identity != record.dataset_identity:
        raise ValueError(
            f"Dataset identity mismatch: expected {record.dataset_identity}, "
            f"got {test_data.lineage.dataset_identity}"
        )

    access_event = {
        "event": "authorized_final_held_out_test_access",
        "timestamp_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "selection_record_path": str(selection_record_path),
        "selection_record_sha256": selection_sha,
        "dataset_identity": test_data.lineage.dataset_identity,
        "num_test_windows": len(test_data.windows),
        "num_test_participants": len(set(test_data.participant_ids)),
    }

    raw_results = evaluate_split_all_candidates(
        test_data,
        frozen_threshold=record.confidence_policy.threshold,
    )

    tracker = ExperimentTracker(tracking_uri) if log_to_mlflow else None
    mlflow_eval_runs: dict[str, str] = {}
    cleaned_results: dict[str, Any] = {}

    for cid, res in raw_results.items():
        preds = res.pop("_preds", None)
        if cid != "deterministic_combined_005g_gyro10" and preds is not None:
            res["participant_bootstrap_ci"] = compute_participant_bootstrap_ci(
                test_data.labels, preds, test_data.participant_ids
            )
            val_cand = val_report["candidates"][cid]
            res["validation_vs_test_delta"] = {
                "macro_f1": round(
                    float(res["multiclass"]["macro_f1"])
                    - float(val_cand["multiclass"]["macro_f1"]),
                    6,
                ),
                "balanced_accuracy": round(
                    float(res["multiclass"]["balanced_accuracy"])
                    - float(val_cand["multiclass"]["balanced_accuracy"]),
                    6,
                ),
                "manual_work_recall": round(
                    float(res["multiclass"]["per_class"]["manual_work_proxy"]["recall"])
                    - float(val_cand["multiclass"]["per_class"]["manual_work_proxy"]["recall"]),
                    6,
                ),
                "worst_participant_macro_f1": round(
                    float(res["participant_summary"]["macro_f1"]["min"])
                    - float(val_cand["participant_summary"]["macro_f1"]["min"]),
                    6,
                ),
            }

        cleaned_results[cid] = res

        if tracker is not None:
            run_name = FINAL_EVAL_RUN_NAMES[cid]
            is_primary = cid == record.primary_candidate_id
            t_cfg = TrackingConfig(
                tracking_uri=tracking_uri,
                experiment_name=experiment_name,
                run_name=run_name,
                model_domain="wellness_activity",
                seed=42,
                purpose=f"Phase 3E final held-out evaluation ({cid})",
            )
            with tracker.start_run(
                t_cfg, lineage=[test_data.lineage], stage="final_held_out_evaluation"
            ) as r:
                cand_ref = next(
                    (c for c in record.reference_candidates if c.candidate_id == cid), None
                )
                r.log_params(
                    {
                        "candidate_id": cid,
                        "is_primary_candidate": is_primary,
                        "selection_policy_sha256": selection_sha,
                        "confidence_threshold": record.confidence_policy.threshold,
                        "training_run_id": (
                            cand_ref.artifact_mlflow_run_id if cand_ref else "deterministic"
                        ),
                        "original_training_run_id": (
                            cand_ref.original_mlflow_run_id if cand_ref else "deterministic"
                        ),
                    }
                )
                if cid == "deterministic_combined_005g_gyro10":
                    mp = res["common_motion_projection"]
                    r.log_metrics(
                        {
                            "test/motion_proj_balanced_acc_full": float(
                                mp["balanced_accuracy_full"]
                            ),
                            "test/active_motion_recall_full": float(
                                mp["active_motion_recall_full"]
                            ),
                            "test/low_motion_recall_full": float(mp["low_motion_recall_full"]),
                            "test/manual_work_false_low_motion_rate": float(
                                mp["manual_work_false_low_motion_rate_full"]
                            ),
                        }
                    )
                else:
                    mc = res["multiclass"]
                    ps = res["participant_summary"]
                    mp = res["common_motion_projection"]
                    val_mc = val_report["candidates"][cid]["multiclass"]
                    r.log_metrics(
                        {
                            "validation/macro_f1": float(val_mc["macro_f1"]),
                            "validation/balanced_accuracy": float(val_mc["balanced_accuracy"]),
                            "test/accuracy": float(mc["accuracy"]),
                            "test/macro_f1": float(mc["macro_f1"]),
                            "test/balanced_accuracy": float(mc["balanced_accuracy"]),
                            "test/weighted_f1": float(mc["weighted_f1"]),
                            "test/manual_work_recall": float(
                                mc["per_class"]["manual_work_proxy"]["recall"]
                            ),
                            "test/stationary_recall": float(
                                mc["per_class"]["stationary_proxy"]["recall"]
                            ),
                            "test/participant_macro_f1_min": float(ps["macro_f1"]["min"]),
                            "test/participant_macro_f1_median": float(ps["macro_f1"]["median"]),
                            "test/motion_proj_balanced_acc_full": float(
                                mp["balanced_accuracy_full"]
                            ),
                            "test/motion_proj_coverage": float(mp["coverage"]),
                        }
                    )
                r.log_dict_artifact(res, "evaluation/test_evaluation.json")
                r.log_dict_artifact(access_event, "evaluation/test_access_event.json")
                mlflow_eval_runs[cid] = r.run_id

    acceptance = _check_acceptance(
        record,
        val_report["candidates"][record.primary_candidate_id],
        cleaned_results[record.primary_candidate_id],
    )

    return {
        "access_event": access_event,
        "primary_candidate_id": record.primary_candidate_id,
        "primary_acceptance": acceptance,
        "mlflow_eval_runs": mlflow_eval_runs,
        "candidates": cleaned_results,
    }


def package_selected_model_bundle(
    *,
    selection_record_path: Path,
    validation_report_path: Path,
    test_report_path: Path,
    golden_fixtures_path: Path,
    output_dir: Path = Path("models/artifacts/wellness/activity/selected"),
    version: str = "v0.2.0",
) -> Path:
    """Create immutable selected prototype bundle with full lineage and verification."""
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Selected model release already exists: {release_dir}")

    record = verify_selection_record(selection_record_path)
    primary_ref = next(
        c for c in record.reference_candidates if c.candidate_id == record.primary_candidate_id
    )
    src_dir = Path(primary_ref.artifact_dir)
    f_names = feature_names(include_temporal=True, include_fft=False)
    bundle = load_mlp_artifact_bundle(
        src_dir, expected_feature_names=f_names, expected_labels=DEVELOPMENT_LABELS
    )

    val_full = json.loads(validation_report_path.read_text(encoding="utf-8"))
    test_full = json.loads(test_report_path.read_text(encoding="utf-8"))
    golden = json.loads(golden_fixtures_path.read_text(encoding="utf-8"))

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        shutil.copy2(src_dir / "network_parameters.npz", staging / "network_parameters.npz")
        shutil.copy2(src_dir / "scaler_parameters.json", staging / "scaler_parameters.json")
        shutil.copy2(src_dir / "feature_schema.json", staging / "feature_schema.json")
        shutil.copy2(src_dir / "label_mapping.json", staging / "label_mapping.json")
        shutil.copy2(selection_record_path, staging / "model_selection.json")
        shutil.copy2(golden_fixtures_path, staging / "golden_fixtures.json")

        inference_config = {
            "model_family": "MLPClassifier",
            "architecture": list(bundle.model.hidden_layer_sizes),
            "activation": "relu",
            "output_activation": "softmax",
            "input_shape": [40, 6],
            "sampling_frequency_hz": 20.0,
            "channel_order": record.channel_order,
            "feature_schema_version": record.feature_schema_version,
            "feature_count": record.feature_count,
            "class_ordering": record.class_ordering,
            "confidence_threshold": record.confidence_policy.threshold,
            "confidence_policy_mode": record.confidence_policy.policy_mode,
            "pickle_allowed": False,
            "runtime_compatibility": {
                "python_version": sys.version.split()[0],
                "numpy_version": pkg_version("numpy"),
                "scikit_learn_version": pkg_version("scikit-learn"),
            },
        }
        write_json(inference_config, staging / "inference_config.json")
        write_json(
            val_full["candidates"][record.primary_candidate_id],
            staging / "validation_report.json",
        )
        write_json(
            {
                "access_event": test_full["access_event"],
                "primary_acceptance": test_full["primary_acceptance"],
                "primary_results": test_full["candidates"][record.primary_candidate_id],
                "mlflow_eval_run_id": test_full["mlflow_eval_runs"].get(
                    record.primary_candidate_id
                ),
            },
            staging / "test_report.json",
        )

        val_mc = val_full["candidates"][record.primary_candidate_id]["multiclass"]
        test_mc = test_full["candidates"][record.primary_candidate_id]["multiclass"]
        eval_rid = test_full["mlflow_eval_runs"].get(record.primary_candidate_id, "offline")
        card = (
            f"# NASJ Wellness Activity Classifier — Selected Prototype ({version})\n\n"
            f"- **Selected Candidate**: `{record.primary_run_name}` "
            f"(`{record.primary_candidate_id}`)\n"
            "- **Approval Status**: `development_only_unapproved` "
            "(WISDM prototype research only)\n"
            f"- **Dataset**: `{record.dataset_identity}`\n"
            f"- **Training Run ID (reproduced)**: `{primary_ref.artifact_mlflow_run_id}`\n"
            f"- **Original Training Run ID**: `{primary_ref.original_mlflow_run_id}`\n"
            f"- **Final Eval Run ID**: `{eval_rid}`\n"
            f"- **Validation Macro F1 / Bal Acc**: "
            f"`{val_mc['macro_f1']}` / `{val_mc['balanced_accuracy']}`\n"
            f"- **Held-Out Test Macro F1 / Bal Acc**: "
            f"`{test_mc['macro_f1']}` / `{test_mc['balanced_accuracy']}`\n"
            f"- **Portable Parity Max Prob Diff**: `{golden['max_abs_prob_diff']}`\n"
            "- **Known Limitations**: Qualified at most for WISDM-based prototype research; "
            "not validated for Tunisian artisan craft movements, ESP32-S3/MPU6050 hardware, or "
            "real-world rest-reminder effectiveness.\n"
        )
        (staging / "model_card.md").write_text(card, encoding="utf-8")

        files = [
            "network_parameters.npz",
            "scaler_parameters.json",
            "feature_schema.json",
            "label_mapping.json",
            "model_selection.json",
            "inference_config.json",
            "validation_report.json",
            "test_report.json",
            "golden_fixtures.json",
            "model_card.md",
        ]
        checksums = {fname: sha256_file(staging / fname) for fname in files}
        manifest = {
            "artifact_name": "nasj-wellness-activity-classifier-selected",
            "artifact_version": version,
            "created_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
            "approval_status": "development_only_unapproved",
            "primary_candidate_id": record.primary_candidate_id,
            "primary_run_name": record.primary_run_name,
            "original_training_run_id": primary_ref.original_mlflow_run_id,
            "training_run_id": primary_ref.artifact_mlflow_run_id,
            "final_evaluation_run_id": test_full["mlflow_eval_runs"].get(
                record.primary_candidate_id
            ),
            "dataset_identity": record.dataset_identity,
            "architecture": list(bundle.model.hidden_layer_sizes),
            "feature_count": record.feature_count,
            "feature_schema_version": record.feature_schema_version,
            "class_ordering": record.class_ordering,
            "confidence_threshold": record.confidence_policy.threshold,
            "pickle_allowed": False,
            "runtime_compatibility": inference_config["runtime_compatibility"],
            "file_checksums": checksums,
            "known_limitations": [
                "WISDM LG G Watch ADL proxies, not Tunisian artisan craft.",
                "Only 8 held-out test participants.",
                "Not yet quantized or benchmarked on ESP32-S3 hardware.",
            ],
        }
        write_json(manifest, staging / "manifest.json")
        publish_release(staging, release_dir)

    return release_dir


def register_evaluated_candidate(
    *,
    selected_bundle_dir: Path,
    tracking_uri: str = "http://127.0.0.1:5000",
    alias: str = "prototype-candidate",
) -> dict[str, Any]:
    """Register the selected prototype in MLflow Registry as an evaluated development candidate."""
    if alias in ("approved", "production", "prod"):
        raise ValueError(f"Forbidden production/approval alias: {alias}")

    manifest = json.loads((selected_bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    for fname, expected in manifest["file_checksums"].items():
        actual = sha256_file(selected_bundle_dir / fname)
        if actual != expected:
            raise ValueError(f"Bundle checksum mismatch for {fname}")

    eval_run_id = manifest.get("final_evaluation_run_id")
    if not eval_run_id:
        raise ValueError("Missing final_evaluation_run_id in selected bundle manifest.json")

    model_name = REGISTERED_MODEL_NAMES["activity"]
    client = MlflowClient(tracking_uri=tracking_uri)
    try:
        client.get_registered_model(model_name)
    except MlflowException:
        client.create_registered_model(
            model_name,
            description="NASJ wellness activity classifier (WISDM prototype candidates).",
        )

    source = f"runs:/{eval_run_id}/evaluation"
    mv = client.create_model_version(
        name=model_name,
        source=source,
        run_id=eval_run_id,
        tags={
            "nasj.lifecycle": "evaluated",
            "nasj.approval_status": "development_only_unapproved",
            "nasj.dataset_identity": str(manifest["dataset_identity"]),
            "nasj.primary_run_name": str(manifest["primary_run_name"]),
            "nasj.bundle_version": str(manifest["artifact_version"]),
            "nasj.manifest_sha256": sha256_file(selected_bundle_dir / "manifest.json"),
            "nasj.known_limitations": (
                "WISDM prototype only; not validated on Tunisian artisan craft or ESP32-S3."
            ),
        },
    )
    client.set_registered_model_alias(model_name, alias, mv.version)
    return {
        "model_name": model_name,
        "version": str(mv.version),
        "alias": alias,
        "lifecycle": "evaluated",
        "approval_status": "development_only_unapproved",
        "eval_run_id": eval_run_id,
    }
