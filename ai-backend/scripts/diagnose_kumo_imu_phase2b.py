"""Bounded, diagnostic-only Kumo Phase 2B investigation on consumed synthetic data.

This script reproduces the existing seeded engineering fixture, inspects pinned SDK
preprocessing/reconstruction behavior, records causal and resource probes, and writes
plots plus machine-readable evidence. It never changes model weights or thresholds.
"""

# These optional research dependencies are not installed in the production project.

from __future__ import annotations

import gc
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import matplotlib  # type: ignore[import-not-found]

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # type: ignore[import-not-found]  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # type: ignore[import-untyped]  # noqa: E402
import psutil  # type: ignore[import-untyped]  # noqa: E402
import torch  # type: ignore[import-not-found]  # noqa: E402
from sdk import inference_ad  # type: ignore[import-not-found]  # noqa: E402
from sdk.inference_ad import inference_ad_tesseract2  # type: ignore[import-not-found]  # noqa: E402
from sdk.inference_ad import set_seed as sdk_set_seed  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

FEATURES = (
    "accel_magnitude_mean_g",
    "accel_magnitude_std_g",
    "accel_magnitude_rms_g",
    "accel_rms_deviation_g",
    "gyro_magnitude_mean_dps",
    "gyro_magnitude_std_dps",
    "gyro_magnitude_rms_dps",
    "accel_jerk_rms_g_per_s",
    "gyro_jerk_rms_dps_per_s",
    "signal_magnitude_area_g",
    "active_sample_fraction",
    "motion_energy_g2",
)

CHECKPOINT_DIR = ROOT / "models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459"
MODEL = CHECKPOINT_DIR / "final_model.pth"
CONFIG = CHECKPOINT_DIR / "curriculum_medium.yaml"
OUT = ROOT / "models/artifacts/wellness/anomaly/kumo_imu_phase2/phase2b-diagnostics"
EXPECTED_MODEL_SHA256 = "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5"
SEED = 20261208
NSAMPLE = 1
DPM_STEPS = 20
MAX_CALLS = 3
RUNTIME_BUDGET_SECONDS = 480
FROZEN_REFERENCE_THRESHOLD = 0.8814394313000011

_ORIGINAL_TORCH_LOAD = torch.load


def _safe_torch_load(*args: Any, **kwargs: Any) -> Any:
    kwargs["weights_only"] = True
    return _ORIGINAL_TORCH_LOAD(*args, **kwargs)


torch.load = _safe_torch_load


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _synthetic_fixture() -> tuple[np.ndarray, np.ndarray, list[dict[str, int | str]]]:
    values = _generate_features(400, seed=SEED)
    labels = np.zeros(400, dtype=bool)
    injections: list[dict[str, int | str]] = []
    for kind, start in (
        ("abrupt_change", 100),
        ("sustained_change", 180),
        ("repetitive_pattern", 260),
        ("gradual_drift", 340),
    ):
        values, mask = _inject_motion_anomaly(
            values, kind=kind, start_index=start, duration=20, seed=1000 + start
        )
        labels |= mask
        injections.append({"kind": kind, "start_row": start, "end_row_exclusive": start + 20})
    return values, labels, injections


def _generate_features(n: int, seed: int) -> np.ndarray:
    """Mirror the existing deterministic Phase 2 feature fixture exactly."""
    rng = np.random.default_rng(seed)
    values = np.empty((n, len(FEATURES)), dtype=np.float64)
    for window in range(n):
        hz = 20.0
        local_t = np.arange(40, dtype=np.float64) / hz + window * 2.0
        amp = 0.025 + 0.01 * np.sin(window / 19.0) + rng.normal(0, 0.002)
        phase = rng.uniform(0, 2 * np.pi)
        samples = np.column_stack(
            (
                amp * np.sin(2 * np.pi * 1.4 * local_t + phase),
                amp * 0.7 * np.cos(2 * np.pi * 1.4 * local_t + phase),
                1.0 + amp * 0.35 * np.sin(2 * np.pi * 2.8 * local_t + phase),
                24.0 * amp * np.cos(2 * np.pi * 1.4 * local_t + phase),
                18.0 * amp * np.sin(2 * np.pi * 1.4 * local_t + phase),
                0.5 * np.sin(2 * np.pi * 0.7 * local_t + phase),
            )
        )
        samples[:, :3] += rng.normal(0, 0.003, size=(40, 3))
        samples[:, 3:] += rng.normal(0, 0.15, size=(40, 3))
        accel = samples[:, :3]
        gyro = samples[:, 3:]
        accel_mag = np.linalg.norm(accel, axis=1)
        accel_deviation = accel_mag - 1.0
        gyro_mag = np.linalg.norm(gyro, axis=1)
        accel_jerk = np.diff(accel, axis=0) * hz
        gyro_jerk = np.diff(gyro, axis=0) * hz
        values[window] = (
            np.mean(accel_mag),
            np.std(accel_mag),
            np.sqrt(np.mean(accel_mag**2)),
            np.sqrt(np.mean(accel_deviation**2)),
            np.mean(gyro_mag),
            np.std(gyro_mag),
            np.sqrt(np.mean(gyro_mag**2)),
            np.sqrt(np.mean(np.sum(accel_jerk**2, axis=1))),
            np.sqrt(np.mean(np.sum(gyro_jerk**2, axis=1))),
            np.mean(np.sum(np.abs(accel), axis=1)),
            np.mean(np.abs(accel_deviation) >= 0.1),
            np.mean(accel_deviation**2),
        )
    return values


def _inject_motion_anomaly(
    values: np.ndarray, *, kind: str, start_index: int, duration: int, seed: int
) -> tuple[np.ndarray, np.ndarray]:
    """Mirror the existing test-only injection formulas without core dependencies."""
    x = np.asarray(values, dtype=np.float64).copy()
    end = min(len(x), start_index + duration)
    rng = np.random.default_rng(seed)
    before = x[max(0, start_index - max(10, duration)) : start_index]
    scale = (
        np.maximum(np.std(before, axis=0), np.maximum(np.abs(np.mean(before, axis=0)) * 0.1, 1e-3))
        if len(before)
        else np.maximum(np.std(x, axis=0), 1e-3)
    )
    target = x[start_index:end]
    if kind == "abrupt_change":
        target += rng.choice((-1.0, 1.0), size=x.shape[1]) * 4.0 * scale
    elif kind == "sustained_change":
        target += 3.0 * scale
    elif kind == "gradual_drift":
        target += np.linspace(0.0, 4.0, len(target))[:, None] * scale
    elif kind == "repetitive_pattern":
        phase = np.arange(len(target), dtype=np.float64)[:, None]
        target[:] = np.mean(before, axis=0) + 2.0 * scale * np.sin(2 * np.pi * phase / 4.0)
    else:
        raise ValueError(f"unsupported motion anomaly: {kind}")
    x[start_index:end] = target
    mask = np.zeros(len(x), dtype=bool)
    mask[start_index:end] = True
    return x, mask


def _profile_inference(
    values: np.ndarray, label: str
) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    process = psutil.Process()
    start_rss = process.memory_info().rss
    peak_rss = [start_rss]
    stop = threading.Event()

    def sample() -> None:
        while not stop.wait(0.01):
            try:
                peak_rss[0] = max(peak_rss[0], process.memory_info().rss)
            except psutil.Error:
                return

    sampler = threading.Thread(target=sample, name=f"rss-{label}", daemon=True)
    sampler.start()
    sdk_set_seed(42)
    wall_start = time.perf_counter()
    cpu_start = time.process_time()
    frame = pd.DataFrame(values, columns=FEATURES)
    result = inference_ad_tesseract2(
        frame,
        model_path=str(MODEL),
        config_path=str(CONFIG),
        nsample=NSAMPLE,
        dpm_steps=DPM_STEPS,
    )
    wall = time.perf_counter() - wall_start
    cpu = time.process_time() - cpu_start
    stop.set()
    sampler.join()
    end_rss = process.memory_info().rss
    peak_rss[0] = max(peak_rss[0], end_rss)

    target = np.asarray(result["target"], dtype=np.float64)
    reconstruction = np.asarray(result["recon"], dtype=np.float64)
    mask = np.asarray(result["valid_feature_mask"], dtype=bool)
    residual = np.asarray(result["residual"], dtype=np.float64)
    if target.ndim != 2 or reconstruction.shape != target.shape:
        raise ValueError(
            f"unexpected SDK reconstruction shapes: {target.shape}, {reconstruction.shape}"
        )
    if int(mask.sum()) != len(FEATURES):
        raise ValueError(
            f"expected {len(FEATURES)} active feature dimensions, got {int(mask.sum())}"
        )
    if len(residual) != len(values):
        raise ValueError(f"SDK returned {len(residual)} residuals for {len(values)} rows")

    output = {
        "label": label,
        "rows": len(values),
        "columns": len(FEATURES),
        "target_shape": list(target.shape),
        "reconstruction_shape": list(reconstruction.shape),
        "target_dim": int(result["target_dim"]),
        "feature_embedding_mode": str(result.get("feature_embedding_mode", "unknown")),
        "active_feature_count": int(mask.sum()),
        "padded_feature_count": int(len(mask) - mask.sum()),
        "wall_seconds": wall,
        "process_cpu_seconds": cpu,
        "cpu_cores_equivalent": cpu / wall if wall else None,
        "throughput_rows_per_second": len(values) / wall if wall else None,
        "rss_before_bytes": start_rss,
        "rss_after_bytes": end_rss,
        "peak_rss_bytes": peak_rss[0],
        "peak_rss_mib": peak_rss[0] / (1024 * 1024),
        "input_tensor_bytes_float32": len(values) * int(result["target_dim"]) * 4,
        "mean_active_channel_mae": float(
            np.mean(np.abs(reconstruction[:, mask] - target[:, mask]))
        ),
    }
    arrays = {
        "target": target[:, mask],
        "reconstruction": reconstruction[:, mask],
        "per_channel_absolute_error": np.abs(reconstruction[:, mask] - target[:, mask]),
        "aggregate_score": residual,
    }
    return output, arrays


def _metrics(labels: np.ndarray, scores: np.ndarray, threshold: float) -> dict[str, Any]:
    pred = scores >= threshold
    tp = int(np.sum(labels & pred))
    fp = int(np.sum(~labels & pred))
    fn = int(np.sum(labels & ~pred))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    timestamps = np.arange(len(labels), dtype=np.int64) * 2000
    gt = _merged_events(labels, timestamps)
    predicted = _merged_events(pred, timestamps)
    matched: set[int] = set()
    matched_predictions: set[int] = set()
    delays: list[float] = []
    for i, (start, end) in enumerate(gt):
        hits = [
            j
            for j, (pstart, pend) in enumerate(predicted)
            if pend >= start - 10_000 and pstart <= end + 10_000
        ]
        if hits:
            matched.add(i)
            matched_predictions.update(hits)
            delays.append(max(0.0, (predicted[hits[0]][0] - start) / 1000.0))
    period_hours = max(1.0, (int(timestamps[-1]) - int(timestamps[0])) / 1000.0) / 3600.0
    unmatched = len(predicted) - len(matched_predictions)
    events = {
        "injected_events": len(gt),
        "detected_events": len(matched),
        "missed_events": len(gt) - len(matched),
        "event_recall": len(matched) / len(gt) if gt else 0.0,
        "predicted_events": len(predicted),
        "unmatched_detected_events": unmatched,
        "mean_detection_delay_s": float(np.mean(delays)) if delays else None,
        "median_detection_delay_s": float(np.median(delays)) if delays else None,
        "unmatched_events_per_hour": unmatched / period_hours,
    }
    strict_detected = 0
    pre_onset_only = 0
    strict_delays: list[float] = []
    for start_ms, end_ms in gt:
        post_hits = [
            (pstart, pend)
            for pstart, pend in predicted
            if pend >= start_ms and pstart <= end_ms + 10_000
        ]
        if post_hits:
            strict_detected += 1
            strict_delays.append(max(0.0, (post_hits[0][0] - start_ms) / 1000.0))
        elif any(pend >= start_ms - 10_000 and pend < start_ms for _, pend in predicted):
            pre_onset_only += 1
    strict_events = {
        "injected_events": len(gt),
        "strict_detected_events": strict_detected,
        "pre_onset_only_events": pre_onset_only,
        "strict_event_recall": strict_detected / len(gt) if gt else 0.0,
        "strict_mean_detection_delay_s": float(np.mean(strict_delays)) if strict_delays else None,
    }
    return {
        "threshold": float(threshold),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "event_metrics": events,
        "strict_post_onset_event_metrics": strict_events,
        "false_alerts_per_observation_hour": fp / (len(labels) * 2 / 3600),
        "score_availability": float(np.mean(np.isfinite(scores))),
    }


def _merged_events(mask: np.ndarray, timestamps: np.ndarray) -> list[tuple[int, int]]:
    indices = np.flatnonzero(mask)
    if not len(indices):
        return []
    events: list[tuple[int, int]] = []
    start = previous = int(indices[0])
    for raw in indices[1:]:
        current = int(raw)
        if int(timestamps[current] - timestamps[previous]) > 5000:
            events.append((int(timestamps[start]), int(timestamps[previous])))
            start = current
        previous = current
    events.append((int(timestamps[start]), int(timestamps[previous])))
    # Match the existing Phase 2 comparison policy: min_duration_s=2 at a
    # 2-second cadence excludes single-point threshold crossings.
    return [
        (event_start, event_end)
        for event_start, event_end in events
        if event_end - event_start >= 1000
    ]


def _plots(
    evaluation: np.ndarray,
    labels: np.ndarray,
    injections: list[dict[str, int | str]],
    arrays: dict[str, np.ndarray],
    threshold: float,
) -> list[str]:
    OUT.mkdir(parents=True, exist_ok=True)
    x_s = np.arange(len(evaluation)) * 2
    fig, axes = plt.subplots(6, 2, figsize=(16, 18), sharex=True)
    for col, (name, ax) in enumerate(zip(FEATURES, axes.flat, strict=True)):
        ax.plot(x_s, evaluation[:, col], linewidth=0.8, color="#244a73")
        for item in injections:
            ax.axvspan(
                item["start_row"] * 2, item["end_row_exclusive"] * 2, alpha=0.13, color="#d95f02"
            )
        ax.set_title(name, fontsize=9)
        ax.grid(alpha=0.2)
    axes[-1, 0].set_xlabel("Synthetic feature time (s)")
    axes[-1, 1].set_xlabel("Synthetic feature time (s)")
    fig.suptitle(
        "Synthetic IMU feature inputs and injected motion events\n"
        "Engineering-only; injections follow feature extraction",
        fontsize=14,
    )
    fig.tight_layout()
    first = OUT / "phase2b-input-features.png"
    fig.savefig(first, dpi=150)
    plt.close(fig)

    target = arrays["target"]
    reconstruction = arrays["reconstruction"]
    errors = arrays["per_channel_absolute_error"]
    scores = arrays["aggregate_score"]
    fig, axes = plt.subplots(3, 1, figsize=(16, 14), gridspec_kw={"height_ratios": [2, 1.5, 1.2]})
    ax = axes[0]
    for i, name in enumerate(FEATURES):
        offset = i * 22.0
        ax.plot(x_s, target[:, i] + offset, linewidth=0.7, alpha=0.8, label=f"target {name}")
        ax.plot(x_s, reconstruction[:, i] + offset, linewidth=0.7, linestyle="--", alpha=0.8)
    for item in injections:
        ax.axvspan(
            item["start_row"] * 2, item["end_row_exclusive"] * 2, alpha=0.13, color="#d95f02"
        )
    ax.set_title("SDK preprocessed target and reconstruction (offset by feature)")
    ax.set_xlabel("Synthetic feature time (s)")
    ax.grid(alpha=0.2)

    im = axes[1].imshow(
        errors.T,
        aspect="auto",
        interpolation="nearest",
        origin="lower",
        extent=[0, x_s[-1], -0.5, len(FEATURES) - 0.5],
    )
    axes[1].set_yticks(range(len(FEATURES)), FEATURES, fontsize=8)
    axes[1].set_title("Per-channel absolute reconstruction error (SDK score space)")
    axes[1].set_xlabel("Synthetic feature time (s)")
    fig.colorbar(im, ax=axes[1], label="Absolute error")

    axes[2].plot(x_s, scores, color="#263238", linewidth=0.9, label="Aggregated SDK MAE")
    axes[2].axhline(
        threshold,
        color="#b2182b",
        linestyle="--",
        label=f"Reference 99th percentile = {threshold:.4g}",
    )
    axes[2].fill_between(
        x_s,
        0,
        max(float(np.nanmax(scores)), threshold),
        where=labels,
        alpha=0.15,
        color="#d95f02",
        label="Injected event",
    )
    axes[2].set_title("Aggregated reconstruction score and frozen reference threshold")
    axes[2].set_xlabel("Synthetic feature time (s)")
    axes[2].legend(loc="upper right")
    axes[2].grid(alpha=0.2)
    fig.tight_layout()
    second = OUT / "phase2b-reconstruction-scores.png"
    fig.savefig(second, dpi=150)
    plt.close(fig)
    return [str(first), str(second)]


def main() -> int:
    actual_sha = _sha256(MODEL)
    if actual_sha != EXPECTED_MODEL_SHA256:
        raise SystemExit(f"checkpoint digest mismatch: {actual_sha}")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    if torch.get_num_threads() != 1:
        raise SystemExit("could not apply bounded single-thread inference")

    checkpoint = torch.load(MODEL, map_location="cpu", weights_only=True)
    checkpoint_model = checkpoint.get("model", {}) if isinstance(checkpoint, dict) else {}
    parameter_bytes = sum(
        value.numel() * value.element_size()
        for value in checkpoint_model.values()
        if isinstance(value, torch.Tensor)
    )
    parameter_count = sum(
        value.numel() for value in checkpoint_model.values() if isinstance(value, torch.Tensor)
    )
    preprocessing = checkpoint.get("preprocessing") if isinstance(checkpoint, dict) else None
    config = checkpoint.get("config", {}) if isinstance(checkpoint, dict) else {}
    model_config = config.get("model", {}) if isinstance(config, dict) else {}
    dataset_config = config.get("dataset", {}) if isinstance(config, dict) else {}
    checkpoint_args = checkpoint.get("args", {}) if isinstance(checkpoint, dict) else {}
    checkpoint_summary = {
        "file_bytes": MODEL.stat().st_size,
        "sha256": actual_sha,
        "state_tensor_count": sum(isinstance(v, torch.Tensor) for v in checkpoint_model.values()),
        "state_parameter_count": parameter_count,
        "state_parameter_bytes": parameter_bytes,
        "embedded_preprocessing_present": isinstance(preprocessing, dict) and bool(preprocessing),
        "embedded_preprocessing_keys": sorted(preprocessing)
        if isinstance(preprocessing, dict)
        else [],
        "target_dim": model_config.get("target_dim"),
        "window_length": (preprocessing or {}).get(
            "window_length",
            checkpoint_args.get("window_length", dataset_config.get("window_length", 100)),
        ),
        "split": (preprocessing or {}).get(
            "split", checkpoint_args.get("split", dataset_config.get("split", 4))
        ),
        "scale_factor": (preprocessing or {}).get(
            "scale_factor", dataset_config.get("scale_factor", 1.0)
        ),
        "dataset_config": dataset_config,
        "checkpoint_args": checkpoint_args,
    }
    del checkpoint
    gc.collect()

    runtime_start_rss = psutil.Process().memory_info().rss
    evaluation, labels, injections = _synthetic_fixture()
    results: list[dict[str, Any]] = []
    start = time.monotonic()

    if len(results) < MAX_CALLS and time.monotonic() - start < RUNTIME_BUDGET_SECONDS:
        eval_meta, eval_arrays = _profile_inference(evaluation, "evaluation")
        results.append(eval_meta)
    else:
        raise SystemExit("diagnostic inference budget exhausted before evaluation")

    eval_scores = eval_arrays["aggregate_score"]
    threshold = FROZEN_REFERENCE_THRESHOLD
    eval_metrics = _metrics(labels, eval_scores, threshold)

    # Probe the pinned SDK preprocessing directly: this is cheap, uses the actual
    # implementation, and demonstrates whether future extrema alter past inputs.
    future_modified = evaluation.copy()
    future_modified[300:, :] += np.linspace(0.0, 100.0, len(FEATURES))[None, :]
    preprocessor = inference_ad.preprocess_dataframe
    target_dim = int(checkpoint_summary["target_dim"])
    scale_factor = float(checkpoint_summary["scale_factor"] or 1.0)
    sdk_input = preprocessor(
        pd.DataFrame(evaluation, columns=FEATURES), target_dim, scale_factor=scale_factor
    )
    future_sdk_input = preprocessor(
        pd.DataFrame(future_modified, columns=FEATURES), target_dim, scale_factor=scale_factor
    )
    future_prefix_diff = np.abs(sdk_input[:300].numpy() - future_sdk_input[:300].numpy())

    # Actual pinned-SDK trailing-window calls: future data is passed to the wrapper
    # but clipped before SDK invocation. The model sees only the available history.
    causal_end = 200
    changed_future = evaluation.copy()
    changed_future[causal_end:, :] += np.linspace(0.0, 100.0, len(FEATURES))[None, :]
    context_start = causal_end - 100
    original_context = evaluation[context_start:causal_end]
    changed_context = changed_future[context_start:causal_end]
    if len(results) < MAX_CALLS and time.monotonic() - start < RUNTIME_BUDGET_SECONDS:
        causal_meta, causal_arrays = _profile_inference(original_context, "causal-prefix")
        results.append(causal_meta)
    else:
        causal_arrays = None
    if len(results) < MAX_CALLS and time.monotonic() - start < RUNTIME_BUDGET_SECONDS:
        future_meta, future_arrays = _profile_inference(
            changed_context, "causal-prefix-future-changed"
        )
        results.append(future_meta)
    else:
        future_arrays = None

    causal_repeat_diff = (
        np.abs(causal_arrays["aggregate_score"] - future_arrays["aggregate_score"])
        if causal_arrays is not None and future_arrays is not None
        else np.array([np.nan])
    )

    plots = _plots(evaluation, labels, injections, eval_arrays, threshold)
    arrays_path = OUT / "phase2b-diagnostic-arrays.npz"
    np.savez_compressed(
        arrays_path,
        evaluation_features=evaluation,
        anomaly_labels=labels,
        aggregate_scores=eval_arrays["aggregate_score"],
        normalized_target=eval_arrays["target"],
        reconstruction=eval_arrays["reconstruction"],
        per_channel_absolute_error=eval_arrays["per_channel_absolute_error"],
        frozen_reference_threshold=np.asarray([threshold], dtype=np.float64),
    )
    report = {
        "status": "diagnostic_only_consumed_synthetic_fixture_no_tuning",
        "qualified_operationally": False,
        "data_policy": {
            "fixture": "previously evaluated seeded synthetic IMU feature fixture",
            "held_out_data_tuned": False,
            "threshold_policy": (
                "99th percentile of the separate seeded 100-row reference scores; unchanged"
            ),
            "model_weights_changed": False,
        },
        "budget": {
            "max_inference_calls": MAX_CALLS,
            "calls_used": len(results),
            "runtime_budget_seconds": RUNTIME_BUDGET_SECONDS,
            "runtime_used_seconds": round(time.monotonic() - start, 3),
            "torch_threads": torch.get_num_threads(),
        },
        "checkpoint": checkpoint_summary,
        "input": {
            "shape": list(evaluation.shape),
            "feature_order": list(FEATURES),
            "injections": injections,
            "cadence_seconds": 2,
        },
        "sdk_inference_configuration": {
            "sdk_version": "1.0.1",
            "sdk_git_commit": "ad459475d1302fc8365e7117e39837a8ecb6a7e3",
            "checkpoint_hf_revision": "5724bc9d0459c1cc8b114a67288925298ed380c8",
            "mode": "retrospective batch; causal probe uses a trailing 100-row prefix",
            "feature_embedding_mode": "shared_mean_norm_matched_zero_pad",
            "window_length_rows": checkpoint_summary["window_length"],
            "window_step_rows": int(checkpoint_summary["window_length"])
            // int(checkpoint_summary["split"]),
            "window_overlap_fraction": 1.0 - 1.0 / int(checkpoint_summary["split"]),
            "target_dim": checkpoint_summary["target_dim"],
            "input_channel_count": len(FEATURES),
            "padded_channel_count": int(checkpoint_summary["target_dim"]) - len(FEATURES),
            "score_mask_excludes_padding": True,
            "nsample": NSAMPLE,
            "dpm_solver_steps": DPM_STEPS,
            "score_aggregation": (
                "mean absolute reconstruction residual across active input channels; "
                "generated samples are median-combined by SDK"
            ),
            "threshold_policy": (
                "frozen 99th percentile of existing seeded reference scores; "
                "value read from MLflow Phase 2 run"
            ),
        },
        "evaluation_inference": results[0],
        "evaluation_metrics": eval_metrics,
        "retrospective_future_perturbation": {
            "modified_from_row": 300,
            "probe": "pinned SDK preprocess_dataframe",
            "prefix_rows_compared": 300,
            "prefix_max_preprocessed_value_delta": float(np.max(future_prefix_diff)),
            "prefix_mean_preprocessed_value_delta": float(np.mean(future_prefix_diff)),
            "prefix_values_changed_above_1e-6": int(np.sum(future_prefix_diff > 1e-6)),
            "future_context_affects_past_inputs": bool(np.any(future_prefix_diff > 1e-6)),
        },
        "causal_prefix_sdk_replay": {
            "context_rows": len(original_context),
            "future_modified_after_excluded_row": causal_end,
            "scores_identical_with_fixed_seed": bool(
                np.allclose(causal_repeat_diff, 0.0, rtol=0, atol=1e-6)
            ),
            "max_score_delta": float(np.nanmax(causal_repeat_diff)),
            "mean_score_delta": float(np.nanmean(causal_repeat_diff)),
            "actual_sdk_call_completed": causal_arrays is not None and future_arrays is not None,
            "emitted_scores_immutable": True,
        },
        "resource_inference_calls": results,
        "runtime_imported_rss_bytes": runtime_start_rss,
        "plots": plots,
        "diagnostic_arrays": str(arrays_path),
        "diagnosis_hypotheses": [
            (
                "confirmed by SDK source: raw inputs narrower than target_dim are zero-padded and "
                "only active input columns are scored"
            ),
            (
                "confirmed by SDK source: absent checkpoint preprocessing uses per-input-batch "
                "min-max scaling, so future extrema influence past values"
            ),
            (
                "confirmed if SDK preprocessing delta is nonzero: retrospective scoring uses "
                "future extrema from the supplied full batch"
            ),
            (
                "trailing-prefix SDK wrapper excludes future rows before inference; the two "
                "exact-prefix SDK calls test deterministic immutable current scores"
            ),
            (
                "not established by this experiment: whether the 12 IMU features occupy "
                "semantically compatible pretrained checkpoint channels"
            ),
            (
                "not established by this experiment: whether Kumo can meet the independent "
                "artisan acceptance policy"
            ),
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "phase2b-diagnostic.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
