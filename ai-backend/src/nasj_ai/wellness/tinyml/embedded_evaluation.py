"""Phase 3F Python-to-C++ parity verification, validation comparison, and MLflow logging."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from nasj_ai.mlops.config import TrackingConfig
from nasj_ai.mlops.tracking import ExperimentTracker
from nasj_ai.wellness.datasets.storage import sha256_file
from nasj_ai.wellness.tinyml.data import load_activity_split
from nasj_ai.wellness.tinyml.embedded_export import (
    export_headers_to_iot,
    package_embedded_release,
    verify_selected_parent_bundle,
)
from nasj_ai.wellness.tinyml.features import extract_batch_features
from nasj_ai.wellness.tinyml.mlp import apply_standardizer
from nasj_ai.wellness.tinyml.quantization import (
    calibrate_quantized_models,
    evaluate_quantization_candidates,
)

EMBEDDED_RUN_NAMES: dict[str, str] = {
    "fp32_reference": "activity-embedded-fp32-v1",
    "int8_weight_only": "activity-embedded-int8-weight-only-v1",
    "int8_full_integer": "activity-embedded-int8-full-v1",
}


def run_cpp_parity_check(
    *,
    parity_cli_path: Path,
    params: dict[str, Any],
    dataset_dir: Path,
    n_train_windows: int = 50,
    n_val_windows: int = 100,
    prob_tol: float = 1e-4,
) -> dict[str, Any]:
    """Verify stage-by-stage Python-to-C++ parity on synthetic, train, and validation windows."""
    if not parity_cli_path.exists():
        raise FileNotFoundError(f"Compiled C++ parity CLI not found: {parity_cli_path}")

    # Synthetic fixtures
    t_ax = np.linspace(0.0, 2.0 * np.pi, 40, dtype=np.float64)
    synth_windows = [
        np.tile(np.array([[0.0, 0.0, 1.0, 0.0, 0.0, 0.0]]), (40, 1)),
        np.zeros((40, 6), dtype=np.float64),
        np.column_stack(
            [
                0.3 * np.sin(t_ax),
                0.2 * np.cos(t_ax),
                1.0 + 0.15 * np.sin(2.0 * t_ax),
                40.0 * np.sin(t_ax),
                30.0 * np.cos(t_ax),
                10.0 * np.sin(t_ax),
            ]
        ),
        np.tile(np.array([[7.5, -7.5, 7.5, 950.0, -950.0, 950.0]]), (40, 1)),
    ]

    train_data = load_activity_split(dataset_dir, "train", expected_window_length=40)
    val_data = load_activity_split(dataset_dir, "validation", expected_window_length=40)

    rng = np.random.default_rng(42)
    tr_idx = rng.choice(len(train_data.windows), size=n_train_windows, replace=False)
    va_idx = rng.choice(len(val_data.windows), size=n_val_windows, replace=False)

    all_windows = np.concatenate(
        [np.stack(synth_windows, axis=0), train_data.windows[tr_idx], val_data.windows[va_idx]],
        axis=0,
    ).astype(np.float32)

    stdin_lines = [" ".join(f"{float(v):.9g}" for v in win.ravel()) for win in all_windows]
    proc = subprocess.run(
        [str(parity_cli_path)],
        input="\n".join(stdin_lines) + "\n",
        text=True,
        capture_output=True,
        check=True,
    )
    cpp_rows = [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()]
    if len(cpp_rows) != len(all_windows):
        raise RuntimeError(f"Expected {len(all_windows)} C++ output lines, got {len(cpp_rows)}")

    # Python reference stages (in float32 to match C++ input precision)
    py_feats = extract_batch_features(
        all_windows.astype(np.float64), sampling_frequency_hz=20.0, include_temporal=True
    )
    py_std = apply_standardizer(
        py_feats,
        params["scaler_mean"].astype(np.float64),
        params["scaler_scale"].astype(np.float64),
    )
    w0, w1, w2 = [c.astype(np.float64) for c in params["coefs_fp32"]]
    b0, b1, b2 = [b.astype(np.float64) for b in params["intercepts_fp32"]]
    py_h1 = np.maximum(0.0, py_std @ w0 + b0)
    py_h2 = np.maximum(0.0, py_h1 @ w1 + b1)
    py_logits = py_h2 @ w2 + b2
    shifted = py_logits - np.max(py_logits, axis=1, keepdims=True)
    exp_z = np.exp(shifted)
    py_probs = exp_z / np.sum(exp_z, axis=1, keepdims=True)
    classes: list[str] = params["class_labels"]

    max_feat_abs = 0.0
    max_feat_rel = 0.0
    max_std_abs = 0.0
    max_h1_abs = 0.0
    max_h2_abs = 0.0
    max_logit_abs = 0.0
    max_prob_abs = 0.0
    fp32_agreements = 0
    disagreements: list[dict[str, Any]] = []

    for i, row in enumerate(cpp_rows):
        cf = np.asarray(row["features"], dtype=np.float64)
        cs = np.asarray(row["standardized"], dtype=np.float64)
        ch1 = np.asarray(row["hidden1"], dtype=np.float64)
        ch2 = np.asarray(row["hidden2"], dtype=np.float64)
        clog = np.asarray(row["logits"], dtype=np.float64)
        cprob = np.asarray(row["fp32_probs"], dtype=np.float64)

        f_diff = np.abs(cf - py_feats[i])
        max_feat_abs = max(max_feat_abs, float(np.max(f_diff)))
        denom = np.maximum(np.abs(py_feats[i]), 1e-6)
        max_feat_rel = max(max_feat_rel, float(np.max(f_diff / denom)))
        max_std_abs = max(max_std_abs, float(np.max(np.abs(cs - py_std[i]))))
        max_h1_abs = max(max_h1_abs, float(np.max(np.abs(ch1 - py_h1[i]))))
        max_h2_abs = max(max_h2_abs, float(np.max(np.abs(ch2 - py_h2[i]))))
        max_logit_abs = max(max_logit_abs, float(np.max(np.abs(clog - py_logits[i]))))
        p_diff = float(np.max(np.abs(cprob - py_probs[i])))
        max_prob_abs = max(max_prob_abs, p_diff)

        py_cls = classes[int(np.argmax(py_probs[i]))]
        cpp_cls = row["fp32_class"]
        if py_cls == cpp_cls:
            fp32_agreements += 1
        else:
            disagreements.append(
                {
                    "index": i,
                    "python_class": py_cls,
                    "cpp_class": cpp_cls,
                    "python_probs": [round(float(x), 6) for x in py_probs[i]],
                    "cpp_probs": row["fp32_probs"],
                }
            )

    agreement_rate = fp32_agreements / len(all_windows)
    return {
        "samples_checked": len(all_windows),
        "synthetic_count": len(synth_windows),
        "train_count": n_train_windows,
        "validation_count": n_val_windows,
        "probability_tolerance": prob_tol,
        "max_feature_abs_diff": max_feat_abs,
        "max_feature_rel_diff": max_feat_rel,
        "max_standardized_abs_diff": max_std_abs,
        "max_hidden1_abs_diff": max_h1_abs,
        "max_hidden2_abs_diff": max_h2_abs,
        "max_logit_abs_diff": max_logit_abs,
        "max_probability_abs_diff": max_prob_abs,
        "fp32_prediction_agreement": round(agreement_rate, 6),
        "disagreements": disagreements,
        "passed": max_prob_abs <= prob_tol and agreement_rate >= 0.99,
    }


def run_cpp_benchmark(
    *,
    parity_cli_path: Path,
    lib_dir: Path,
) -> dict[str, Any]:
    """Run C++ host latency benchmark and collect memory footprint metrics."""
    proc = subprocess.run(
        [str(parity_cli_path), "--bench"],
        text=True,
        capture_output=True,
        check=True,
    )
    timings = json.loads(proc.stdout.strip())

    size_proc = subprocess.run(
        [
            "size",
            str(lib_dir / "build" / "activity_features.o"),
            str(lib_dir / "build" / "activity_classifier.o"),
        ],
        text=True,
        capture_output=True,
        check=True,
    )

    memory = {
        "fp32_param_bytes": (3040 + 52) * 4,
        "fp32_scaler_bytes": 77 * 2 * 4,
        "int8_weight_bytes": 3040,
        "int8_weight_scale_bytes": (32 + 16 + 4) * 4,
        "int8_full_bias_int32_bytes": (32 + 16 + 4) * 4,
        "int8_act_quant_meta_bytes": 3 * 8,
        "raw_motion_window_bytes": 40 * 6 * 4,
        "feature_buffer_bytes": 77 * 4,
        "fp32_activation_buffers_bytes": (77 + 32 + 16 + 4) * 4,
        "int8_activation_buffers_bytes": (77 + 32 + 16) * 4 + 4 * 4,
        "dynamic_heap_allocations_hot_path": 0,
        "host_object_sizes": size_proc.stdout.strip(),
        "hardware_note": (
            "Host x86_64 measurements only; ESP32-S3 RAM/flash/latency require target build."
        ),
    }

    return {"timings_us": timings, "memory_bytes": memory}


def execute_phase3f_pipeline(
    *,
    selected_bundle_dir: Path,
    dataset_dir: Path,
    iot_embedded_dir: Path,
    embedded_output_dir: Path,
    version: str = "v0.1.0",
    tracking_uri: str = "http://127.0.0.1:5000",
    experiment_name: str = "nasj/wellness/activity-recognition",
    log_to_mlflow: bool = True,
) -> dict[str, Any]:
    """Run complete Phase 3F export, parity, validation comparison, benchmark, and MLflow."""
    parent_info = verify_selected_parent_bundle(selected_bundle_dir)
    qparams = calibrate_quantized_models(
        selected_bundle_dir=selected_bundle_dir, dataset_dir=dataset_dir
    )
    export_headers_to_iot(
        parent_info=parent_info,
        quant_params=qparams,
        iot_models_dir=iot_embedded_dir / "models",
    )

    # Rebuild C++ library & run tests cleanly
    subprocess.run(
        ["make", "-C", str(iot_embedded_dir), "clean", "all", "test", "sanitize"], check=True
    )

    parity_cli = iot_embedded_dir / "build" / "parity_bench_cli"
    parity_report = run_cpp_parity_check(
        parity_cli_path=parity_cli,
        params=qparams,
        dataset_dir=dataset_dir,
    )
    validation_report = evaluate_quantization_candidates(params=qparams, dataset_dir=dataset_dir)
    benchmark_report = run_cpp_benchmark(parity_cli_path=parity_cli, lib_dir=iot_embedded_dir)

    # Select representation: prefer int8_full_integer if all targets pass, else fp32_reference
    int8_full_ok = validation_report["target_checks"]["int8_full_integer"]["passed"]
    selected_repr = "int8_full_integer" if int8_full_ok else "fp32_reference"

    val_data = load_activity_split(dataset_dir, "validation", expected_window_length=40)
    mlflow_run_ids: dict[str, str] = {}
    if log_to_mlflow:
        tracker = ExperimentTracker(tracking_uri)
        for key, run_name in EMBEDDED_RUN_NAMES.items():
            cand_res = validation_report["candidates"][key]
            mc = cand_res["multiclass"]
            mp = cand_res["common_motion_projection"]
            t_cfg = TrackingConfig(
                tracking_uri=tracking_uri,
                experiment_name=experiment_name,
                run_name=run_name,
                model_domain="wellness_activity",
                seed=42,
                purpose=f"Phase 3F embedded representation evaluation ({key})",
            )
            with tracker.start_run(
                t_cfg, lineage=[val_data.lineage], stage="embedded_optimization"
            ) as r:
                r.log_params(
                    {
                        "parent_model_version": parent_info["manifest"]["artifact_version"],
                        "parent_npz_sha256": parent_info["npz_sha256"],
                        "representation": key,
                        "is_selected_embedded": key == selected_repr,
                        "calibration_split": "train",
                        "calibration_samples": qparams["calibration_samples"],
                    }
                )
                r.log_metrics(
                    {
                        "validation/accuracy": float(mc["accuracy"]),
                        "validation/macro_f1": float(mc["macro_f1"]),
                        "validation/balanced_accuracy": float(mc["balanced_accuracy"]),
                        "validation/manual_work_recall": float(
                            mc["per_class"]["manual_work_proxy"]["recall"]
                        ),
                        "validation/stationary_recall": float(
                            mc["per_class"]["stationary_proxy"]["recall"]
                        ),
                        "validation/motion_proj_balanced_acc_full": float(
                            mp["balanced_accuracy_full"]
                        ),
                        "parity/prediction_agreement_vs_fp32": float(
                            cand_res["prediction_agreement_vs_fp32"]
                        ),
                        "parity/max_abs_prob_diff_vs_fp32": float(
                            cand_res["max_abs_prob_diff_vs_fp32"]
                        ),
                        "cpp_parity/max_prob_abs_diff": float(
                            parity_report["max_probability_abs_diff"]
                        ),
                    }
                )
                r.log_dict_artifact(parity_report, "embedded/parity_report.json")
                r.log_dict_artifact(cand_res, "embedded/validation_metrics.json")
                r.log_dict_artifact(benchmark_report, "embedded/benchmark_report.json")
                mlflow_run_ids[key] = r.run_id

    release_dir = package_embedded_release(
        selected_bundle_dir=selected_bundle_dir,
        iot_models_dir=iot_embedded_dir / "models",
        quant_params=qparams,
        parity_report=parity_report,
        validation_report=validation_report,
        benchmark_report=benchmark_report,
        output_dir=embedded_output_dir,
        version=version,
        selected_representation=selected_repr,
        mlflow_run_ids=mlflow_run_ids,
    )

    return {
        "release_dir": str(release_dir),
        "export_manifest_sha256": sha256_file(release_dir / "export_manifest.json"),
        "selected_representation": selected_repr,
        "parity_report": parity_report,
        "target_checks": validation_report["target_checks"],
        "benchmark_report": benchmark_report,
        "mlflow_run_ids": mlflow_run_ids,
    }
