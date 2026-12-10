"""Post-training quantization (INT8 weight-only and INT8 full-integer) for the frozen MLP."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from nasj_ai.wellness.tinyml.data import load_activity_split
from nasj_ai.wellness.tinyml.evaluation import DEVELOPMENT_LABELS, compute_multiclass_metrics
from nasj_ai.wellness.tinyml.features import extract_batch_features
from nasj_ai.wellness.tinyml.mlp import apply_standardizer, numpy_mlp_forward
from nasj_ai.wellness.tinyml.random_forest import (
    compute_participant_multiclass_summary,
    evaluate_common_motion_projection,
)

QUANTIZATION_TARGETS: dict[str, float] = {
    "max_macro_f1_drop": 0.01,
    "max_balanced_accuracy_drop": 0.01,
    "max_manual_work_recall_drop": 0.02,
    "min_prediction_agreement": 0.98,
}


def _symmetric_per_channel_int8(w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Quantize 2D weight matrix (in_dim, out_dim) symmetrically per output channel to int8."""
    max_abs = np.max(np.abs(w), axis=0)
    scales = np.where(max_abs > 1e-12, max_abs / 127.0, 1.0).astype(np.float32)
    q = np.clip(np.round(w / scales[None, :]), -127, 127).astype(np.int8)
    return q, scales


def _asymmetric_activation_params(
    x: np.ndarray, *, non_negative: bool = False
) -> tuple[float, int]:
    """Compute asymmetric int8 (scale, zero_point) from calibration tensor."""
    x_min = 0.0 if non_negative else float(np.percentile(x, 0.01))
    x_max = float(np.percentile(x, 99.99))
    if non_negative:
        x_min = 0.0
    if x_max <= x_min + 1e-12:
        return 1.0, 0
    scale = (x_max - x_min) / 255.0
    zp = int(np.clip(round(-128.0 - x_min / scale), -128, 127))
    return float(np.float32(scale)), zp


def calibrate_quantized_models(
    *,
    selected_bundle_dir: Path,
    dataset_dir: Path,
    calibration_max_samples: int = 20000,
    seed: int = 42,
) -> dict[str, Any]:
    """Calibrate INT8 weight-only and INT8 full-integer parameters strictly on train split."""
    npz = np.load(selected_bundle_dir / "network_parameters.npz", allow_pickle=False)
    manifest = json.loads((selected_bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    class_labels: list[str] = list(manifest.get("class_ordering") or manifest["class_labels"])

    coefs = [np.asarray(npz[f"coef_{i}"], dtype=np.float32) for i in range(3)]
    intercepts = [np.asarray(npz[f"intercept_{i}"], dtype=np.float32) for i in range(3)]
    mean = np.asarray(npz["scaler_mean"], dtype=np.float32)
    scale = np.asarray(npz["scaler_scale"], dtype=np.float32)

    # Candidate B: INT8 weight-only (per-output-channel symmetric int8 weights, FP32 biases/acts)
    w_int8: list[np.ndarray] = []
    w_scales: list[np.ndarray] = []
    for w in coefs:
        q, s = _symmetric_per_channel_int8(w)
        w_int8.append(q)
        w_scales.append(s)

    # Calibration strictly on training split (never validation or test)
    train_data = load_activity_split(
        dataset_dir, "train", expected_window_length=40, allow_test=False
    )
    rng = np.random.default_rng(seed)
    n_cal = min(calibration_max_samples, len(train_data.windows))
    cal_idx = rng.choice(len(train_data.windows), size=n_cal, replace=False)
    X_cal_raw = extract_batch_features(
        train_data.windows[cal_idx], sampling_frequency_hz=20.0, include_temporal=True
    )
    X_cal = apply_standardizer(X_cal_raw, mean.astype(np.float64), scale.astype(np.float64)).astype(
        np.float32
    )

    in_scale, in_zp = _asymmetric_activation_params(X_cal, non_negative=False)
    h1 = np.maximum(0.0, X_cal @ coefs[0] + intercepts[0])
    h1_scale, h1_zp = _asymmetric_activation_params(h1, non_negative=True)
    h2 = np.maximum(0.0, h1 @ coefs[1] + intercepts[1])
    h2_scale, h2_zp = _asymmetric_activation_params(h2, non_negative=True)

    act_scales = [in_scale, h1_scale, h2_scale]
    act_zps = [in_zp, h1_zp, h2_zp]

    # Candidate C: INT32 biases for full-integer layers
    b_int32: list[np.ndarray] = []
    for layer_idx in range(3):
        eff_scale = act_scales[layer_idx] * w_scales[layer_idx]
        b_q = np.round(intercepts[layer_idx] / eff_scale).astype(np.int32)
        b_int32.append(b_q)

    # Overflow bound check: max |acc| <= in_dim * 255 * 127 + max|b_int32| < 2^31 - 1
    overflow_analysis: dict[str, Any] = {}
    for layer_idx, (w_q, b_q) in enumerate(zip(w_int8, b_int32, strict=True)):
        in_dim = int(w_q.shape[0])
        max_mac_bound = in_dim * 255 * 127
        max_bias_abs = int(np.max(np.abs(b_q)))
        worst_case_acc = max_mac_bound + max_bias_abs
        overflow_analysis[f"layer_{layer_idx}"] = {
            "in_dim": in_dim,
            "max_mac_bound": max_mac_bound,
            "max_bias_abs": max_bias_abs,
            "worst_case_int32_abs": worst_case_acc,
            "int32_safe": worst_case_acc < 2_147_483_647,
        }
        assert worst_case_acc < 2_147_483_647

    return {
        "class_labels": class_labels,
        "calibration_source": train_data.lineage.dataset_identity,
        "calibration_split": "train",
        "calibration_samples": n_cal,
        "calibration_seed": seed,
        "scaler_mean": mean,
        "scaler_scale": scale,
        "coefs_fp32": coefs,
        "intercepts_fp32": intercepts,
        "weights_int8": w_int8,
        "weight_scales": w_scales,
        "biases_int32": b_int32,
        "act_scales": act_scales,
        "act_zero_points": act_zps,
        "overflow_analysis": overflow_analysis,
    }


def forward_fp32(X_raw: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Reference FP32 forward pass."""
    return numpy_mlp_forward(
        X_raw.astype(np.float32),
        mean=params["scaler_mean"],
        scale=params["scaler_scale"],
        coefs=params["coefs_fp32"],
        intercepts=params["intercepts_fp32"],
    )


def forward_int8_weight_only(X_raw: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Candidate B: INT8 weights dequantized per-channel with FP32 activations and biases."""
    dequant_coefs = [
        w_q.astype(np.float32) * w_s[None, :]
        for w_q, w_s in zip(params["weights_int8"], params["weight_scales"], strict=True)
    ]
    return numpy_mlp_forward(
        X_raw.astype(np.float32),
        mean=params["scaler_mean"],
        scale=params["scaler_scale"],
        coefs=dequant_coefs,
        intercepts=params["intercepts_fp32"],
    )


def forward_int8_full(X_raw: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Candidate C: Full integer dense inference (int8 acts/weights, int32 acc, fp32 softmax)."""
    x_std = apply_standardizer(
        X_raw.astype(np.float32), params["scaler_mean"], params["scaler_scale"]
    )
    act_scales = params["act_scales"]
    act_zps = params["act_zero_points"]
    w_int8 = params["weights_int8"]
    w_scales = params["weight_scales"]
    b_int32 = params["biases_int32"]

    # Quantize standardized input to int8
    q = np.clip(np.round(x_std / act_scales[0]) + act_zps[0], -128, 127).astype(np.int32)

    for layer_idx in range(2):
        q_centered = q - act_zps[layer_idx]
        acc = q_centered @ w_int8[layer_idx].astype(np.int32) + b_int32[layer_idx][None, :]
        # ReLU in int32 then requantize to next layer int8
        acc_relu = np.maximum(0, acc)
        requant_mult = (act_scales[layer_idx] * w_scales[layer_idx]) / act_scales[layer_idx + 1]
        q = np.clip(
            np.round(acc_relu.astype(np.float64) * requant_mult[None, :]) + act_zps[layer_idx + 1],
            -128,
            127,
        ).astype(np.int32)

    # Output layer: int32 accumulation -> dequantize logits -> stable softmax
    q_centered = q - act_zps[2]
    acc_out = q_centered @ w_int8[2].astype(np.int32) + b_int32[2][None, :]
    logits = acc_out.astype(np.float64) * (act_scales[2] * w_scales[2])[None, :]
    shifted = logits - np.max(logits, axis=1, keepdims=True)
    exp_z = np.exp(shifted)
    return np.asarray(exp_z / np.sum(exp_z, axis=1, keepdims=True), dtype=np.float64)


def evaluate_quantization_candidates(
    *,
    params: dict[str, Any],
    dataset_dir: Path,
) -> dict[str, Any]:
    """Compare FP32, INT8 weight-only, and INT8 full-integer on the validation split."""
    val_data = load_activity_split(
        dataset_dir, "validation", expected_window_length=40, allow_test=False
    )
    X_val_raw = extract_batch_features(
        val_data.windows, sampling_frequency_hz=20.0, include_temporal=True
    )
    classes: list[str] = params["class_labels"]

    candidates = {
        "fp32_reference": forward_fp32,
        "int8_weight_only": forward_int8_weight_only,
        "int8_full_integer": forward_int8_full,
    }

    results: dict[str, Any] = {}
    ref_preds: list[str] | None = None
    ref_probs: np.ndarray | None = None

    for name, fn in candidates.items():
        t0 = time.perf_counter()
        probs = fn(X_val_raw, params)
        batch_ms = (time.perf_counter() - t0) * 1000.0
        assert np.all(np.isfinite(probs)), f"Non-finite probabilities in {name}"
        pred_idx = np.argmax(probs, axis=1)
        preds = [classes[int(i)] for i in pred_idx]

        mc = compute_multiclass_metrics(val_data.labels, preds, labels=DEVELOPMENT_LABELS)
        ps = compute_participant_multiclass_summary(
            val_data.labels, preds, val_data.participant_ids
        )
        mp = evaluate_common_motion_projection(val_data.labels, preds)

        if ref_preds is None:
            ref_preds = preds
            ref_probs = probs
            agreement = 1.0
            max_prob_diff = 0.0
            mean_prob_diff = 0.0
        else:
            agreement = float(np.mean([a == b for a, b in zip(ref_preds, preds, strict=True)]))
            diff = np.abs(probs - ref_probs)
            max_prob_diff = float(np.max(diff))
            mean_prob_diff = float(np.mean(diff))

        results[name] = {
            "multiclass": mc,
            "participant_summary": {k: v for k, v in ps.items() if k != "per_participant"},
            "common_motion_projection": mp,
            "prediction_agreement_vs_fp32": round(agreement, 6),
            "max_abs_prob_diff_vs_fp32": round(max_prob_diff, 6),
            "mean_abs_prob_diff_vs_fp32": round(mean_prob_diff, 6),
            "python_batch_ms": round(batch_ms, 3),
        }

    # Evaluate targets for INT8 candidates
    ref_mc = results["fp32_reference"]["multiclass"]
    target_checks: dict[str, dict[str, Any]] = {}
    for q_name in ("int8_weight_only", "int8_full_integer"):
        q_mc = results[q_name]["multiclass"]
        f1_drop = float(ref_mc["macro_f1"]) - float(q_mc["macro_f1"])
        bal_drop = float(ref_mc["balanced_accuracy"]) - float(q_mc["balanced_accuracy"])
        mw_drop = float(ref_mc["per_class"]["manual_work_proxy"]["recall"]) - float(
            q_mc["per_class"]["manual_work_proxy"]["recall"]
        )
        agr = float(results[q_name]["prediction_agreement_vs_fp32"])
        checks = {
            "macro_f1_drop_ok": f1_drop <= QUANTIZATION_TARGETS["max_macro_f1_drop"],
            "balanced_accuracy_drop_ok": (
                bal_drop <= QUANTIZATION_TARGETS["max_balanced_accuracy_drop"]
            ),
            "manual_work_recall_drop_ok": (
                mw_drop <= QUANTIZATION_TARGETS["max_manual_work_recall_drop"]
            ),
            "prediction_agreement_ok": agr >= QUANTIZATION_TARGETS["min_prediction_agreement"],
        }
        target_checks[q_name] = {
            "passed": all(checks.values()),
            "checks": checks,
            "macro_f1_drop": round(f1_drop, 6),
            "balanced_accuracy_drop": round(bal_drop, 6),
            "manual_work_recall_drop": round(mw_drop, 6),
            "prediction_agreement": agr,
        }

    return {
        "dataset_identity": val_data.lineage.dataset_identity,
        "num_validation_windows": len(val_data.windows),
        "targets": QUANTIZATION_TARGETS,
        "target_checks": target_checks,
        "candidates": results,
    }
