"""Phase 3E comparative model selection, validation benchmarking, and frozen selection policy."""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from pydantic import Field

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.schemas.common import StrictModel
from nasj_ai.wellness.contracts.common import Sha256Hex
from nasj_ai.wellness.datasets.storage import sha256_file, write_json
from nasj_ai.wellness.tinyml.artifacts import (
    load_mlp_artifact_bundle,
    load_rf_artifact_bundle,
    save_mlp_artifact_bundle,
)
from nasj_ai.wellness.tinyml.baseline import ImprovedMotionDetectorBaseline
from nasj_ai.wellness.tinyml.config import CandidateMotionThreshold
from nasj_ai.wellness.tinyml.data import CHANNEL_ORDER, LoadedActivitySplit, load_activity_split
from nasj_ai.wellness.tinyml.evaluation import (
    DEVELOPMENT_LABELS,
    compute_multiclass_metrics,
    evaluate_motion_detector,
)
from nasj_ai.wellness.tinyml.features import (
    FEATURE_SCHEMA_VERSION,
    extract_batch_features,
    extract_window_features,
    feature_names,
)
from nasj_ai.wellness.tinyml.mlp import (
    MLPCandidateConfig,
    apply_standardizer,
    compute_balanced_sample_weights,
    compute_mlp_complexity,
    fit_standardizer,
    load_mlp_training_config,
    numpy_mlp_forward,
    train_mlp,
    verify_portable_parity,
)
from nasj_ai.wellness.tinyml.random_forest import (
    compute_original_activity_breakdown,
    compute_participant_multiclass_summary,
    evaluate_common_motion_projection,
    evaluate_confidence_rejection,
)

SELECTION_POLICY_VERSION = "2.0.0-application-oriented"
DEFAULT_DATASET_DIR = Path("data/processed/wellness/activity/wisdm/v0.1.1")
DEFAULT_MLP_CONFIG_PATH = Path("configs/wellness/activity_mlp.yaml")
DEFAULT_BASELINE_CONFIG_PATH = Path("configs/wellness/activity_baseline.yaml")

CANDIDATE_SPECS: dict[str, dict[str, Any]] = {
    "candidate_a_rf_overall": {
        "role": "rf_overall_reference",
        "run_name": "activity-rf-balanced-v1",
        "original_mlflow_run_id": "81790959d89d4774b12d15cee9104bb8",
        "model_family": "random_forest",
        "artifact_dir": "models/artifacts/wellness/activity/random_forest/v0.1.0-best-overall",
    },
    "candidate_b_rf_compact": {
        "role": "rf_compact_reference",
        "run_name": "activity-rf-tiny-25-v1",
        "original_mlflow_run_id": "664b0a15713a4e738d3638092de1e0bf",
        "model_family": "random_forest",
        "artifact_dir": "models/artifacts/wellness/activity/random_forest/v0.1.0-best-compact",
    },
    "candidate_c_mlp_unweighted": {
        "role": "mlp_macro_f1_reference",
        "run_name": "activity-mlp-compact-unweighted-v1",
        "original_mlflow_run_id": "7ad60494f3ad40409e364d6d41993866",
        "model_family": "mlp",
        "artifact_dir": "models/artifacts/wellness/activity/mlp/v0.1.0-best-overall",
    },
    "candidate_d_mlp_compact_l2": {
        "role": "primary_embedded_candidate",
        "run_name": "activity-mlp-compact-l2-v1",
        "original_mlflow_run_id": "bae187cc14c74d0fab4f36d285ac783f",
        "model_family": "mlp",
        "artifact_dir": "models/artifacts/wellness/activity/mlp/v0.1.0-compact-l2-repro",
    },
    "candidate_e_mlp_minimal": {
        "role": "resource_constrained_alternative",
        "run_name": "activity-mlp-minimal-v1",
        "original_mlflow_run_id": "3a25dbd745ab4e2ba77246a9428b974b",
        "model_family": "mlp",
        "artifact_dir": "models/artifacts/wellness/activity/mlp/v0.1.0-minimal-repro",
    },
}

DETERMINISTIC_FALLBACK_THRESHOLD = CandidateMotionThreshold(
    name="combined_005g_gyro10",
    accel_dev_g=0.05,
    min_active_fraction=0.10,
    min_gyro_mag_dps=10.0,
    min_accel_std_g=0.015,
)


class CandidateReference(StrictModel):
    """Frozen reference to a verified or reproduced candidate artifact bundle."""

    candidate_id: str
    role: str
    run_name: str
    model_family: str
    original_mlflow_run_id: str
    artifact_mlflow_run_id: str
    artifact_source: str
    artifact_dir: str
    file_checksums: dict[str, Sha256Hex]


class ConfidenceRejectionPolicy(StrictModel):
    """Frozen confidence-rejection policy selected from validation data only."""

    threshold: float = Field(ge=0.0, le=1.0)
    policy_mode: str
    rationale: str
    distinction_note: str = (
        "Preserves distinction between known 'other' activity, uncertain prediction "
        "(max softmax probability < threshold), invalid non-finite sensor input, and missing data. "
        "Softmax probabilities are uncalibrated scores, not open-set recognition."
    )


class ModelSelectionRecord(StrictModel):
    """Immutable frozen selection record created strictly before held-out test access."""

    schema_version: str = "1.0.0"
    policy_version: str = SELECTION_POLICY_VERSION
    created_at: datetime
    policy_revision_note: str
    primary_candidate_id: str
    primary_run_name: str
    selection_rationale: str
    reference_candidates: list[CandidateReference]
    deterministic_fallback: dict[str, Any]
    dataset_identity: str
    dataset_name: str
    dataset_version: str
    dataset_manifest_checksum: Sha256Hex
    feature_schema_version: str
    feature_count: int
    feature_names: list[str]
    channel_order: list[str]
    scaler_parameters_checksum: Sha256Hex
    class_ordering: list[str]
    confidence_policy: ConfidenceRejectionPolicy
    metric_definitions: dict[str, str]
    acceptance_criteria: dict[str, float]
    failure_criteria: dict[str, float]
    git_commit_sha: str
    git_dirty: bool
    dependency_versions: dict[str, str]


def _compute_file_checksums(bundle_dir: Path) -> dict[str, str]:
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    checksums = dict(manifest["file_checksums"])
    checksums["manifest.json"] = sha256_file(bundle_dir / "manifest.json")
    return checksums


def _get_git_state(repo_dir: Path | None = None) -> tuple[str, bool]:
    cwd = repo_dir or Path.cwd()
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=cwd, check=True, capture_output=True, text=True
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=cwd,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        )
        return sha, dirty
    except (OSError, subprocess.SubprocessError):
        return "unknown", True


def recover_and_verify_candidates(
    *,
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    mlp_config_path: Path = DEFAULT_MLP_CONFIG_PATH,
    tracking_uri: str | None = None,
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Verify A/B/C artifacts and recover/reproduce D/E artifacts if unavailable."""
    f_names = feature_names(include_temporal=True, include_fft=False)
    mlp_cfg = load_mlp_training_config(mlp_config_path)
    uri = tracking_uri or mlp_cfg.tracking_uri

    # Verify A, B, C existing bundles
    rf_overall = load_rf_artifact_bundle(
        Path(CANDIDATE_SPECS["candidate_a_rf_overall"]["artifact_dir"]),
        expected_feature_names=f_names,
        expected_labels=DEVELOPMENT_LABELS,
    )
    rf_compact = load_rf_artifact_bundle(
        Path(CANDIDATE_SPECS["candidate_b_rf_compact"]["artifact_dir"]),
        expected_feature_names=f_names,
        expected_labels=DEVELOPMENT_LABELS,
    )
    mlp_unweighted = load_mlp_artifact_bundle(
        Path(CANDIDATE_SPECS["candidate_c_mlp_unweighted"]["artifact_dir"]),
        expected_feature_names=f_names,
        expected_labels=DEVELOPMENT_LABELS,
    )

    repro_targets = [
        ("candidate_d_mlp_compact_l2", "v0.1.0-compact-l2-repro"),
        ("candidate_e_mlp_minimal", "v0.1.0-minimal-repro"),
    ]

    need_repro = [
        (cid, ver)
        for cid, ver in repro_targets
        if not Path(CANDIDATE_SPECS[cid]["artifact_dir"]).exists()
    ]

    repro_comparisons: dict[str, Any] = {}
    if need_repro:
        train_data = load_activity_split(
            dataset_dir, "train", expected_window_length=mlp_cfg.window_length, allow_test=False
        )
        val_data = load_activity_split(
            dataset_dir,
            "validation",
            expected_window_length=mlp_cfg.window_length,
            allow_test=False,
        )
        X_tr_raw = extract_batch_features(
            train_data.windows,
            sampling_frequency_hz=mlp_cfg.sampling_frequency_hz,
            include_temporal=True,
            include_fft=False,
        )
        X_va_raw = extract_batch_features(
            val_data.windows,
            sampling_frequency_hz=mlp_cfg.sampling_frequency_hz,
            include_temporal=True,
            include_fft=False,
        )
        mean, scale = fit_standardizer(X_tr_raw)
        X_tr = apply_standardizer(X_tr_raw, mean, scale)
        X_va = apply_standardizer(X_va_raw, mean, scale)
        sample_weights, train_counts, class_weights = compute_balanced_sample_weights(
            train_data.labels
        )

        cand_by_name: dict[str, MLPCandidateConfig] = {c.run_name: c for c in mlp_cfg.candidates}
        label_mapping = {
            "A": "walking",
            "D": "stationary_proxy",
            "E": "stationary_proxy",
            "F": "manual_work_proxy",
            "Q": "manual_work_proxy",
            "S": "manual_work_proxy",
            "other_12_activities": "other",
        }

        tracker = ExperimentTracker(uri) if log_to_mlflow else None
        for cid, version_tag in need_repro:
            spec = CANDIDATE_SPECS[cid]
            cand = cand_by_name[spec["run_name"]]
            sw = sample_weights if cand.use_sample_weight else None
            clf, train_s = train_mlp(
                X_tr, train_data.labels, cand, seed=mlp_cfg.seed, sample_weight=sw
            )
            va_pred = [str(p) for p in clf.predict(X_va)]
            va_probs = clf.predict_proba(X_va)
            classes = [str(c) for c in clf.classes_]
            va_mc = compute_multiclass_metrics(val_data.labels, va_pred, labels=DEVELOPMENT_LABELS)
            part_summary = compute_participant_multiclass_summary(
                val_data.labels, va_pred, val_data.participant_ids
            )
            orig_breakdown = compute_original_activity_breakdown(
                val_data.original_labels, val_data.labels, va_pred
            )
            motion_proj = evaluate_common_motion_projection(val_data.labels, va_pred)
            rejection_curve = evaluate_confidence_rejection(
                va_probs, classes, val_data.labels, mlp_cfg.confidence_thresholds
            )
            parity = verify_portable_parity(
                clf, X_va_raw[: min(500, len(X_va_raw))], mean=mean, scale=scale
            )
            with tempfile.TemporaryDirectory() as tmp:
                tmp_m = Path(tmp) / "model.joblib"
                joblib.dump(clf, tmp_m, compress=3)
                model_bytes = tmp_m.stat().st_size
            complexity = compute_mlp_complexity(
                clf, serialized_bytes=model_bytes, X_val_scaled=X_va
            )
            eval_report = {
                "run_name": cand.run_name,
                "reproduced_from_original_run_id": spec["original_mlflow_run_id"],
                "feature_count": len(f_names),
                "training_duration_s": round(train_s, 3),
                "class_counts_train": train_counts,
                "class_weights_used": class_weights if cand.use_sample_weight else None,
                "validation_multiclass": va_mc,
                "participant_summary": {
                    k: v for k, v in part_summary.items() if k != "per_participant"
                },
                "original_activity_breakdown": orig_breakdown,
                "common_motion_projection": motion_proj,
                "confidence_rejection": rejection_curve,
                "portable_parity": parity,
                "complexity": complexity,
            }

            repro_run_id = f"offline-repro-{cid}"
            if tracker is not None:
                t_cfg = TrackingConfig(
                    tracking_uri=uri,
                    experiment_name=mlp_cfg.experiment_name,
                    run_name=f"{cand.run_name}-repro",
                    model_domain="wellness_activity",
                    seed=mlp_cfg.seed,
                    purpose=(
                        f"Phase 3E exact artifact reproduction of {cand.run_name} "
                        f"(original run {spec['original_mlflow_run_id']})"
                    ),
                )
                with tracker.start_run(
                    t_cfg, lineage=[val_data.lineage], stage="artifact_reproduction"
                ) as r:
                    r.log_params(
                        {
                            "original_run_id": spec["original_mlflow_run_id"],
                            "hidden_layer_sizes": json.dumps(cand.hidden_layer_sizes),
                            "alpha": cand.alpha,
                            "use_sample_weight": cand.use_sample_weight,
                            "seed": mlp_cfg.seed,
                            "sklearn_version": pkg_version("scikit-learn"),
                        }
                    )
                    r.log_metrics(
                        {
                            "validation/macro_f1": float(va_mc["macro_f1"]),
                            "validation/balanced_accuracy": float(va_mc["balanced_accuracy"]),
                            "validation/manual_work_recall": float(
                                va_mc["per_class"]["manual_work_proxy"]["recall"]
                            ),
                            "validation/participant_macro_f1_min": float(
                                part_summary["macro_f1"]["min"]
                            ),
                            "complexity/trainable_parameters": float(
                                complexity["trainable_parameters"]
                            ),
                        }
                    )
                    r.log_dict_artifact(eval_report, "evaluation/reproduction_report.json")
                    repro_run_id = r.run_id

            save_mlp_artifact_bundle(
                output_dir=Path(mlp_cfg.artifact_output_dir),
                version=version_tag,
                artifact_name=cand.run_name,
                clf=clf,
                scaler_mean=mean,
                scaler_scale=scale,
                feat_names=f_names,
                class_labels=classes,
                training_config=cand.model_dump(mode="json"),
                evaluation_report=eval_report,
                lineage=val_data.lineage,
                mlflow_run_id=repro_run_id,
                label_mapping=label_mapping,
            )

    # Verify all 5 bundles now load cleanly and build comparison summary
    loaded_bundles: dict[str, Any] = {
        "candidate_a_rf_overall": rf_overall,
        "candidate_b_rf_compact": rf_compact,
        "candidate_c_mlp_unweighted": mlp_unweighted,
        "candidate_d_mlp_compact_l2": load_mlp_artifact_bundle(
            Path(CANDIDATE_SPECS["candidate_d_mlp_compact_l2"]["artifact_dir"]),
            expected_feature_names=f_names,
            expected_labels=DEVELOPMENT_LABELS,
        ),
        "candidate_e_mlp_minimal": load_mlp_artifact_bundle(
            Path(CANDIDATE_SPECS["candidate_e_mlp_minimal"]["artifact_dir"]),
            expected_feature_names=f_names,
            expected_labels=DEVELOPMENT_LABELS,
        ),
    }

    references: list[dict[str, Any]] = []
    for cid, spec in CANDIDATE_SPECS.items():
        bdir = Path(spec["artifact_dir"])
        bundle = loaded_bundles[cid]
        is_repro = cid in ("candidate_d_mlp_compact_l2", "candidate_e_mlp_minimal")
        eval_rep = json.loads((bdir / "evaluation_report.json").read_text(encoding="utf-8"))
        val_mc = eval_rep.get("validation_multiclass", {})
        repro_comparisons[cid] = {
            "artifact_source": "reproduced_exact_config" if is_repro else "recovered_local_bundle",
            "original_mlflow_run_id": spec["original_mlflow_run_id"],
            "artifact_mlflow_run_id": bundle.manifest.mlflow_run_id,
            "validation_macro_f1": val_mc.get("macro_f1"),
            "validation_balanced_accuracy": val_mc.get("balanced_accuracy"),
            "manual_work_recall": val_mc.get("per_class", {})
            .get("manual_work_proxy", {})
            .get("recall"),
        }
        references.append(
            CandidateReference(
                candidate_id=cid,
                role=spec["role"],
                run_name=spec["run_name"],
                model_family=spec["model_family"],
                original_mlflow_run_id=spec["original_mlflow_run_id"],
                artifact_mlflow_run_id=bundle.manifest.mlflow_run_id,
                artifact_source=(
                    "reproduced_exact_config" if is_repro else "recovered_local_bundle"
                ),
                artifact_dir=spec["artifact_dir"],
                file_checksums=_compute_file_checksums(bdir),
            ).model_dump(mode="json")
        )

    return {
        "candidates": references,
        "verification_summary": repro_comparisons,
        "note": (
            "Candidates A, B, C recovered from local versioned bundles; "
            "Candidates D and E reproduced with exact original config and seed=42."
        ),
    }


def benchmark_classifier_latency(
    predict_fn: Any,
    X_eval: np.ndarray,
    *,
    warmup_windows: int = 50,
    single_runs: int = 200,
) -> dict[str, float]:
    """Benchmark warmed-up single-window (median/p95/p99) and batched host inference latency."""
    if len(X_eval) == 0:
        raise ValueError("X_eval must be non-empty")

    # Warmup
    _ = predict_fn(X_eval[: min(warmup_windows, len(X_eval))])
    sample = X_eval[:1]
    for _ in range(10):
        _ = predict_fn(sample)

    # Batched
    t_b0 = time.perf_counter()
    _ = predict_fn(X_eval)
    batch_total_ms = (time.perf_counter() - t_b0) * 1000.0

    # Single-window
    latencies_ms: list[float] = []
    for i in range(single_runs):
        row = X_eval[i % len(X_eval) : (i % len(X_eval)) + 1]
        t0 = time.perf_counter()
        _ = predict_fn(row)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    arr = np.asarray(latencies_ms, dtype=np.float64)
    return {
        "single_window_median_ms": round(float(np.median(arr)), 6),
        "single_window_p95_ms": round(float(np.percentile(arr, 95)), 6),
        "single_window_p99_ms": round(float(np.percentile(arr, 99)), 6),
        "single_window_mean_ms": round(float(np.mean(arr)), 6),
        "batch_total_ms": round(batch_total_ms, 3),
        "batch_ms_per_window": round(batch_total_ms / len(X_eval), 6),
    }


def benchmark_feature_extraction_latency(
    windows: np.ndarray,
    *,
    sampling_frequency_hz: float = 20.0,
    single_runs: int = 100,
) -> dict[str, float]:
    """Benchmark deterministic 77-feature extraction latency (single-window & batched)."""
    _ = extract_window_features(
        windows[0], sampling_frequency_hz=sampling_frequency_hz, include_temporal=True
    )
    latencies_ms: list[float] = []
    for i in range(single_runs):
        w = windows[i % len(windows)]
        t0 = time.perf_counter()
        _ = extract_window_features(
            w, sampling_frequency_hz=sampling_frequency_hz, include_temporal=True
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
    arr = np.asarray(latencies_ms, dtype=np.float64)

    t_b0 = time.perf_counter()
    _ = extract_batch_features(
        windows, sampling_frequency_hz=sampling_frequency_hz, include_temporal=True
    )
    batch_ms = (time.perf_counter() - t_b0) * 1000.0

    return {
        "single_window_median_ms": round(float(np.median(arr)), 6),
        "single_window_p95_ms": round(float(np.percentile(arr, 95)), 6),
        "batch_ms_per_window": round(batch_ms / len(windows), 6),
    }


def analyze_reminder_implications(
    *,
    window_ids: list[str],
    participant_ids: list[str],
    y_true_dev: list[str],
    y_true_orig: list[str],
    y_pred_dev: list[str],
    rejected_mask: np.ndarray | None = None,
) -> dict[str, Any]:
    """Analyze consecutive failures and transitions within homogeneous activity recordings."""
    segments: dict[str, list[tuple[int, str, str, str, bool]]] = defaultdict(list)
    for idx, (wid, pid, yt, yo, yp) in enumerate(
        zip(window_ids, participant_ids, y_true_dev, y_true_orig, y_pred_dev, strict=True)
    ):
        seg_key = wid.rsplit("_w", 1)[0] if "_w" in wid else f"{pid}_{yo}"
        win_num = int(wid.rsplit("_w", 1)[1]) if "_w" in wid else idx
        is_rej = bool(rejected_mask[idx]) if rejected_mask is not None else False
        eff_pred = "unknown" if is_rej else yp
        segments[seg_key].append((win_num, yt, yo, eff_pred, is_rej))

    max_consec_manual_fail = 0
    consec_manual_fail_runs: list[int] = []
    max_consec_manual_low_motion = 0
    consec_manual_low_runs: list[int] = []
    transition_rates: list[float] = []
    manual_window_total = 0
    manual_other_or_unknown = 0
    total_windows = len(y_pred_dev)
    total_other_or_unknown = 0

    for seg_rows in segments.values():
        seg_rows.sort(key=lambda r: r[0])
        preds = [r[3] for r in seg_rows]
        if len(preds) > 1:
            changes = sum(1 for a, b in zip(preds[:-1], preds[1:], strict=True) if a != b)
            transition_rates.append(changes / (len(preds) - 1))

        cur_fail = 0
        cur_low = 0
        for _, yt, _, eff_pred, _ in seg_rows:
            if eff_pred in ("other", "unknown"):
                total_other_or_unknown += 1
            if yt == "manual_work_proxy":
                manual_window_total += 1
                if eff_pred in ("other", "unknown"):
                    manual_other_or_unknown += 1
                if eff_pred != "manual_work_proxy":
                    cur_fail += 1
                    max_consec_manual_fail = max(max_consec_manual_fail, cur_fail)
                else:
                    if cur_fail > 0:
                        consec_manual_fail_runs.append(cur_fail)
                    cur_fail = 0

                if eff_pred == "stationary_proxy":
                    cur_low += 1
                    max_consec_manual_low_motion = max(max_consec_manual_low_motion, cur_low)
                else:
                    if cur_low > 0:
                        consec_manual_low_runs.append(cur_low)
                    cur_low = 0
        if cur_fail > 0:
            consec_manual_fail_runs.append(cur_fail)
        if cur_low > 0:
            consec_manual_low_runs.append(cur_low)

    return {
        "num_homogeneous_segments": len(segments),
        "max_consecutive_manual_task_failures": max_consec_manual_fail,
        "median_consecutive_manual_task_failure_run": (
            round(float(np.median(consec_manual_fail_runs)), 2) if consec_manual_fail_runs else 0.0
        ),
        "max_consecutive_manual_false_low_motion": max_consec_manual_low_motion,
        "median_consecutive_manual_false_low_motion_run": (
            round(float(np.median(consec_manual_low_runs)), 2) if consec_manual_low_runs else 0.0
        ),
        "mean_within_segment_prediction_change_rate": (
            round(float(np.mean(transition_rates)), 6) if transition_rates else 0.0
        ),
        "other_or_unknown_frequency_overall": round(
            total_other_or_unknown / total_windows if total_windows > 0 else 0.0, 6
        ),
        "other_or_unknown_frequency_manual_work": round(
            manual_other_or_unknown / manual_window_total if manual_window_total > 0 else 0.0, 6
        ),
        "note": (
            "Computed strictly within contiguous homogeneous WISDM recording segments; "
            "unrelated recordings were never concatenated. Does not establish real-world "
            "40-minute rest-reminder effectiveness."
        ),
    }


def evaluate_split_all_candidates(
    split_data: LoadedActivitySplit,
    *,
    confidence_thresholds: list[float] | None = None,
    frozen_threshold: float = 0.0,
) -> dict[str, Any]:
    """Evaluate all 5 shortlisted classifiers and deterministic fallback on a loaded split."""
    thresholds = confidence_thresholds or [0.0, 0.35, 0.45, 0.55, 0.65, 0.75]
    f_names = feature_names(include_temporal=True, include_fft=False)
    X_raw = extract_batch_features(
        split_data.windows, sampling_frequency_hz=20.0, include_temporal=True, include_fft=False
    )
    feat_latency = benchmark_feature_extraction_latency(split_data.windows)

    results: dict[str, Any] = {}
    for cid, spec in CANDIDATE_SPECS.items():
        bdir = Path(spec["artifact_dir"])
        if spec["model_family"] == "random_forest":
            rf_bundle = load_rf_artifact_bundle(
                bdir, expected_feature_names=f_names, expected_labels=DEVELOPMENT_LABELS
            )
            clf = rf_bundle.model
            classes = rf_bundle.class_labels
            X_in = X_raw
            probs = np.asarray(clf.predict_proba(X_in), dtype=np.float64)
            preds = [str(p) for p in clf.predict(X_in)]
            tree_nodes = int(sum(est.tree_.node_count for est in clf.estimators_))
            serialized_bytes = (bdir / "model.joblib").stat().st_size
            latency = benchmark_classifier_latency(clf.predict_proba, X_in)
            complexity: dict[str, Any] = {
                "feature_count": len(f_names),
                "n_estimators": len(clf.estimators_),
                "total_tree_nodes": tree_nodes,
                "serialized_joblib_bytes": serialized_bytes,
                "float32_param_bytes": None,
                "estimated_int8_weight_plus_int32_bias_bytes": None,
                "host_latency_model_only": latency,
                "host_latency_feature_extraction": feat_latency,
            }
            parity_res = None
        else:
            mlp_bundle = load_mlp_artifact_bundle(
                bdir, expected_feature_names=f_names, expected_labels=DEVELOPMENT_LABELS
            )
            mlp_clf = mlp_bundle.model
            classes = mlp_bundle.class_labels
            X_in = apply_standardizer(X_raw, mlp_bundle.scaler_mean, mlp_bundle.scaler_scale)
            probs = np.asarray(mlp_clf.predict_proba(X_in), dtype=np.float64)
            preds = [str(p) for p in mlp_clf.predict(X_in)]
            serialized_bytes = (bdir / "model.joblib").stat().st_size
            mlp_comp = compute_mlp_complexity(
                mlp_clf, serialized_bytes=serialized_bytes, X_val_scaled=X_in
            )
            latency = benchmark_classifier_latency(mlp_clf.predict_proba, X_in)
            complexity = {
                "feature_count": len(f_names),
                "trainable_parameters": mlp_comp["trainable_parameters"],
                "weight_count": mlp_comp["weight_count"],
                "bias_count": mlp_comp["bias_count"],
                "macs_per_inference": mlp_comp["macs_per_inference"],
                "float32_param_bytes": mlp_comp["float32_param_bytes"],
                "estimated_int8_weight_plus_int32_bias_bytes": mlp_comp[
                    "estimated_int8_weight_plus_int32_bias_bytes"
                ],
                "scaler_float32_bytes": len(f_names) * 2 * 4,
                "activation_buffer_float32_bytes": max(
                    [len(f_names), *mlp_comp["hidden_layer_sizes"], len(classes)]
                )
                * 4,
                "serialized_joblib_bytes": serialized_bytes,
                "serialized_npz_bytes": (bdir / "network_parameters.npz").stat().st_size,
                "host_latency_model_only": latency,
                "host_latency_feature_extraction": feat_latency,
            }
            parity_res = verify_portable_parity(
                mlp_clf,
                X_raw[: min(500, len(X_raw))],
                mean=mlp_bundle.scaler_mean,
                scale=mlp_bundle.scaler_scale,
            )

        max_probs = np.max(probs, axis=1)
        rejected_mask = max_probs < frozen_threshold if frozen_threshold > 0.0 else None

        mc = compute_multiclass_metrics(split_data.labels, preds, labels=DEVELOPMENT_LABELS)
        part_summary = compute_participant_multiclass_summary(
            split_data.labels, preds, split_data.participant_ids
        )
        orig_breakdown = compute_original_activity_breakdown(
            split_data.original_labels, split_data.labels, preds
        )
        motion_proj = evaluate_common_motion_projection(
            split_data.labels, preds, rejected_mask=rejected_mask
        )
        rejection_curve = evaluate_confidence_rejection(
            probs, classes, split_data.labels, thresholds
        )
        reminder_impl = analyze_reminder_implications(
            window_ids=split_data.window_ids,
            participant_ids=split_data.participant_ids,
            y_true_dev=split_data.labels,
            y_true_orig=split_data.original_labels,
            y_pred_dev=preds,
            rejected_mask=rejected_mask,
        )

        results[cid] = {
            "candidate_id": cid,
            "run_name": spec["run_name"],
            "model_family": spec["model_family"],
            "class_ordering": classes,
            "multiclass": mc,
            "participant_summary": part_summary,
            "original_activity_breakdown": orig_breakdown,
            "common_motion_projection": motion_proj,
            "confidence_rejection_curve": rejection_curve,
            "frozen_threshold_applied": frozen_threshold,
            "complexity": complexity,
            "portable_parity": parity_res,
            "reminder_implications": reminder_impl,
            "_preds": preds,
        }

    # Deterministic fallback: combined_005g_gyro10
    det = ImprovedMotionDetectorBaseline(DETERMINISTIC_FALLBACK_THRESHOLD)
    t_d0 = time.perf_counter()
    det_preds = det.predict(split_data.windows, valid_mask=split_data.valid_mask)
    det_batch_ms = (time.perf_counter() - t_d0) * 1000.0
    det_metrics = evaluate_motion_detector(split_data.labels, det_preds, split_data.participant_ids)
    # Also compute common motion projection with explicit denominators
    mapped_for_proj = [
        "walking"
        if p == "active_motion"
        else ("stationary_proxy" if p == "low_motion" else "unknown")
        for p in det_preds
    ]
    det_proj = evaluate_common_motion_projection(split_data.labels, mapped_for_proj)
    results["deterministic_combined_005g_gyro10"] = {
        "candidate_id": "deterministic_combined_005g_gyro10",
        "run_name": "combined_005g_gyro10",
        "model_family": "deterministic_rule",
        "threshold_config": DETERMINISTIC_FALLBACK_THRESHOLD.model_dump(mode="json"),
        "motion_detector_metrics": det_metrics,
        "common_motion_projection": det_proj,
        "batch_ms_per_window": round(det_batch_ms / len(split_data.windows), 6),
    }

    return results


def build_and_verify_golden_fixtures(
    *,
    mlp_bundle_dir: Path,
    val_windows: np.ndarray,
    val_labels: list[str],
    n_real_examples: int = 5,
) -> dict[str, Any]:
    """Generate and verify deterministic synthetic + real golden fixtures for portable inference."""
    f_names = feature_names(include_temporal=True, include_fft=False)
    bundle = load_mlp_artifact_bundle(
        mlp_bundle_dir, expected_feature_names=f_names, expected_labels=DEVELOPMENT_LABELS
    )
    clf = bundle.model
    coefs = [np.asarray(w, dtype=np.float64) for w in clf.coefs_]
    intercepts = [np.asarray(b, dtype=np.float64) for b in clf.intercepts_]

    synthetic_cases: list[tuple[str, np.ndarray]] = [
        ("constant_zero_window", np.zeros((40, 6), dtype=np.float64)),
        (
            "constant_1g_z_stationary",
            np.tile(np.array([[0.0, 0.0, 1.0, 0.0, 0.0, 0.0]], dtype=np.float64), (40, 1)),
        ),
        (
            "extreme_finite_bounded",
            np.tile(np.array([[7.5, -7.5, 7.5, 950.0, -950.0, 950.0]], dtype=np.float64), (40, 1)),
        ),
    ]
    # Add near-tied / alternating boundary-like synthetic window
    t_axis = np.linspace(0.0, 2.0 * np.pi, 40, dtype=np.float64)
    alt = np.column_stack(
        [
            0.05 * np.sin(t_axis),
            0.05 * np.cos(t_axis),
            1.0 + 0.02 * np.sin(2.0 * t_axis),
            10.0 * np.sin(t_axis),
            10.0 * np.cos(t_axis),
            5.0 * np.sin(t_axis),
        ]
    )
    synthetic_cases.append(("near_threshold_sinusoid", alt))

    fixtures: list[dict[str, Any]] = []
    max_diff_seen = 0.0

    for name, win in synthetic_cases:
        feats = extract_window_features(win, sampling_frequency_hz=20.0, include_temporal=True)
        X_raw = feats.reshape(1, -1)
        X_scaled = apply_standardizer(X_raw, bundle.scaler_mean, bundle.scaler_scale)
        sk_probs = np.asarray(clf.predict_proba(X_scaled), dtype=np.float64)[0]
        np_probs = numpy_mlp_forward(
            X_raw,
            mean=bundle.scaler_mean,
            scale=bundle.scaler_scale,
            coefs=coefs,
            intercepts=intercepts,
        )[0]
        diff = float(np.max(np.abs(sk_probs - np_probs)))
        max_diff_seen = max(max_diff_seen, diff)
        assert int(np.argmax(sk_probs)) == int(np.argmax(np_probs))
        fixtures.append(
            {
                "name": name,
                "kind": "synthetic",
                "raw_features": [round(float(x), 8) for x in feats],
                "expected_probs": [round(float(p), 8) for p in np_probs],
                "expected_class": bundle.class_labels[int(np.argmax(np_probs))],
                "max_abs_prob_diff": diff,
            }
        )

    # Zero-variance feature check (mean vector -> standardized to 0.0)
    zero_var_scaled = apply_standardizer(
        bundle.scaler_mean.reshape(1, -1), bundle.scaler_mean, bundle.scaler_scale
    )
    assert np.allclose(zero_var_scaled, 0.0)

    # Nonfinite input rejection check
    nonfinite_rejected = False
    try:
        bad = np.full((1, len(f_names)), np.nan, dtype=np.float64)
        _ = numpy_mlp_forward(
            bad,
            mean=bundle.scaler_mean,
            scale=bundle.scaler_scale,
            coefs=coefs,
            intercepts=intercepts,
        )
    except ValueError:
        nonfinite_rejected = True
    assert nonfinite_rejected, "Expected ValueError on nonfinite input"

    # Real validation window examples (one per class if available)
    seen_classes: set[str] = set()
    for idx, lbl in enumerate(val_labels):
        if lbl in seen_classes and len(seen_classes) < len(DEVELOPMENT_LABELS):
            continue
        seen_classes.add(lbl)
        feats = extract_window_features(
            val_windows[idx], sampling_frequency_hz=20.0, include_temporal=True
        )
        X_raw = feats.reshape(1, -1)
        X_scaled = apply_standardizer(X_raw, bundle.scaler_mean, bundle.scaler_scale)
        sk_probs = np.asarray(clf.predict_proba(X_scaled), dtype=np.float64)[0]
        np_probs = numpy_mlp_forward(
            X_raw,
            mean=bundle.scaler_mean,
            scale=bundle.scaler_scale,
            coefs=coefs,
            intercepts=intercepts,
        )[0]
        diff = float(np.max(np.abs(sk_probs - np_probs)))
        max_diff_seen = max(max_diff_seen, diff)
        assert int(np.argmax(sk_probs)) == int(np.argmax(np_probs))
        fixtures.append(
            {
                "name": f"validation_example_{idx}_{lbl}",
                "kind": "validation_window",
                "true_label": lbl,
                "raw_features": [round(float(x), 8) for x in feats],
                "expected_probs": [round(float(p), 8) for p in np_probs],
                "expected_class": bundle.class_labels[int(np.argmax(np_probs))],
                "max_abs_prob_diff": diff,
            }
        )
        if len([f for f in fixtures if f["kind"] == "validation_window"]) >= n_real_examples:
            break

    return {
        "bundle_dir": str(mlp_bundle_dir),
        "class_labels": bundle.class_labels,
        "feature_count": len(f_names),
        "max_abs_prob_diff": max_diff_seen,
        "nonfinite_rejection_verified": nonfinite_rejected,
        "zero_variance_feature_verified": True,
        "fixtures": fixtures,
    }


def freeze_selection_policy(
    *,
    recovery_summary: dict[str, Any],
    dataset_dir: Path = DEFAULT_DATASET_DIR,
    output_path: Path,
    primary_candidate_id: str = "candidate_d_mlp_compact_l2",
    confidence_threshold: float = 0.0,
    confidence_rationale: str = (
        "No-rejection reference (threshold=0.0) frozen for primary evaluation: preserves 100% "
        "window coverage while retaining explicit 'other' class separation without inflating "
        "accepted-only metrics via post-hoc confidence thresholding."
    ),
) -> Path:
    """Create and persist the frozen ModelSelectionRecord before final test access."""
    val_data = load_activity_split(dataset_dir, "validation", expected_window_length=40)
    f_names = feature_names(include_temporal=True, include_fft=False)
    primary_spec = CANDIDATE_SPECS[primary_candidate_id]
    primary_dir = Path(primary_spec["artifact_dir"])
    scaler_sha = sha256_file(primary_dir / "scaler_parameters.json")
    manifest = json.loads((primary_dir / "manifest.json").read_text(encoding="utf-8"))
    git_sha, git_dirty = _get_git_state()

    deps: dict[str, str] = {}
    for pkg in ("numpy", "pandas", "pyarrow", "scikit-learn", "joblib", "pydantic"):
        deps[pkg] = pkg_version(pkg)

    record = ModelSelectionRecord(
        created_at=datetime.now(tz=UTC),
        policy_revision_note=(
            "Revised from Phase 3B/3C macro-F1-only selection to an application-oriented "
            "bracelet policy weighting manual-work recall, stationary recall, balanced accuracy, "
            "worst-participant F1, false-low-motion rate, model complexity, and TinyML feasibility."
        ),
        primary_candidate_id=primary_candidate_id,
        primary_run_name=primary_spec["run_name"],
        selection_rationale=(
            "Candidate D (activity-mlp-compact-l2-v1, 77->32->16->4, 3,092 params) achieves the "
            "highest validation balanced accuracy (0.8255) and strong manual-work recall (0.7977) "
            "and worst-participant F1 (0.6544) while keeping FP32 weights at 12.37 KB (INT8 est "
            "3.28 KB), making it the strongest TinyML candidate. Candidate C (unweighted) is "
            "retained as the macro-F1 reference; Candidate E (minimal) as the 1,316-param "
            "resource-constrained alternative."
        ),
        reference_candidates=[
            CandidateReference.model_validate(c) for c in recovery_summary["candidates"]
        ],
        deterministic_fallback=DETERMINISTIC_FALLBACK_THRESHOLD.model_dump(mode="json"),
        dataset_identity=val_data.lineage.dataset_identity,
        dataset_name=val_data.lineage.dataset_name,
        dataset_version=val_data.lineage.dataset_version,
        dataset_manifest_checksum=val_data.lineage.manifest_checksum,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        feature_count=len(f_names),
        feature_names=f_names,
        channel_order=list(CHANNEL_ORDER),
        scaler_parameters_checksum=scaler_sha,
        class_ordering=list(manifest["class_labels"]),
        confidence_policy=ConfidenceRejectionPolicy(
            threshold=confidence_threshold,
            policy_mode="no_rejection_reference" if confidence_threshold == 0.0 else "thresholded",
            rationale=confidence_rationale,
        ),
        metric_definitions={
            "macro_f1": "Unweighted mean of per-class F1 across all 4 development classes.",
            "balanced_accuracy": (
                "Unweighted mean of per-class recall across all 4 development classes."
            ),
            "motion_proxy_balanced_acc_full": (
                "0.5 * (active_motion_recall_full + low_motion_recall_full) "
                "including abstentions in denominator."
            ),
            "manual_work_false_low_motion_rate": (
                "Fraction of manual_work_proxy windows predicted as stationary_proxy/low_motion."
            ),
        },
        acceptance_criteria={
            "min_test_macro_f1": 0.65,
            "min_test_balanced_accuracy": 0.70,
            "min_test_manual_work_recall": 0.65,
            "min_test_worst_participant_macro_f1": 0.45,
            "max_portable_prob_diff": 1e-5,
        },
        failure_criteria={
            "max_validation_to_test_macro_f1_drop": 0.15,
            "max_manual_work_false_low_motion_rate": 0.25,
        },
        git_commit_sha=git_sha,
        git_dirty=git_dirty,
        dependency_versions=deps,
    )
    write_json(record.model_dump(mode="json"), output_path)
    return output_path


def verify_selection_record(path: Path) -> ModelSelectionRecord:
    """Verify frozen selection record schema, candidate artifact checksums, and scaler checksum."""
    if not path.exists():
        raise FileNotFoundError(f"Frozen selection record not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    record = ModelSelectionRecord.model_validate(raw)

    for cand in record.reference_candidates:
        bdir = Path(cand.artifact_dir)
        if not bdir.exists():
            raise FileNotFoundError(f"Missing candidate artifact dir: {bdir}")
        for fname, expected in cand.file_checksums.items():
            fpath = bdir / fname
            if not fpath.exists():
                raise FileNotFoundError(f"Missing candidate file: {fpath}")
            actual = sha256_file(fpath)
            if actual != expected:
                raise ValueError(
                    f"Checksum mismatch for {cand.candidate_id}/{fname}: "
                    f"expected {expected}, got {actual}"
                )

    primary = next(
        c for c in record.reference_candidates if c.candidate_id == record.primary_candidate_id
    )
    actual_scaler = sha256_file(Path(primary.artifact_dir) / "scaler_parameters.json")
    if actual_scaler != record.scaler_parameters_checksum:
        raise ValueError("Primary candidate scaler_parameters.json checksum mismatch")

    return record
