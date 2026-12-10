"""Isolated subprocess runner for NVIDIA Kumo-Anomaly CPU/GPU inference."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import tracemalloc
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import psutil
import torch
from sdk.anomaly_analysis import perform_anomaly_analysis_with_diffusion
from sdk.inference_ad import set_seed

# Security hardening: enforce weights_only=True when deserializing trusted Kumo checkpoints
# without modifying the pinned upstream SDK commit or the original checkpoint file.
_ORIG_TORCH_LOAD = torch.load


def _safe_torch_load(*args: Any, **kwargs: Any) -> Any:
    kwargs["weights_only"] = True
    return _ORIG_TORCH_LOAD(*args, **kwargs)


torch.load = _safe_torch_load  # type: ignore[assignment]


def main() -> int:
    payload: dict[str, Any] = json.loads(sys.stdin.read())
    model_path = Path(payload["model_path"])
    config_path = Path(payload["model_config_path"])
    if not model_path.exists():
        raise FileNotFoundError(f"Kumo checkpoint not found: {model_path}")
    if not config_path.exists():
        raise FileNotFoundError(f"Kumo config not found: {config_path}")

    seed = int(payload.get("seed", 42))
    nsample = int(payload.get("nsample", 5))
    strategy = str(payload.get("threshold_strategy", "scs"))
    feature_names: list[str] = list(payload["feature_names"])
    segments: list[list[list[float]]] = list(payload["segments"])

    proc = psutil.Process(os.getpid())
    rss_before = proc.memory_info().rss
    peak_rss = [rss_before]
    stop_sampling = threading.Event()

    def sample_rss() -> None:
        while not stop_sampling.wait(0.01):
            try:
                peak_rss[0] = max(peak_rss[0], proc.memory_info().rss)
            except psutil.Error:
                return

    sampler = threading.Thread(target=sample_rss, name="rss-sampler", daemon=True)
    sampler.start()

    outputs: list[dict[str, Any]] = []
    tracemalloc.start()
    t_all0 = time.perf_counter()

    for seg in segments:
        df = pd.DataFrame(seg, columns=feature_names)
        set_seed(seed)
        t0 = time.perf_counter()
        res_df = perform_anomaly_analysis_with_diffusion(
            df=df,
            model_path=str(model_path),
            model_config_path=str(config_path),
            threshold_strategy=strategy,
            nsample=nsample,
        )
        dt = time.perf_counter() - t0
        mae = np.asarray(res_df["MAE"], dtype=np.float64)
        anom = np.asarray(res_df["Anomaly"], dtype=bool)
        if not np.all(np.isfinite(mae)):
            raise ValueError("Kumo produced non-finite MAE scores")
        outputs.append(
            {
                "mae": [round(float(x), 8) for x in mae],
                "native_anomaly": [bool(x) for x in anom],
                "elapsed_s": round(dt, 4),
            }
        )

    stop_sampling.set()
    sampler.join()
    peak_rss[0] = max(peak_rss[0], proc.memory_info().rss)

    total_s = time.perf_counter() - t_all0
    _, peak_traced = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after = proc.memory_info().rss

    sys.stdout.write(
        json.dumps(
            {
                "torch_version": torch.__version__,
                "cuda_available": bool(torch.cuda.is_available()),
                "num_threads": int(torch.get_num_threads()),
                "total_elapsed_s": round(total_s, 4),
                "peak_traced_bytes": int(peak_traced),
                "rss_before_bytes": int(rss_before),
                "rss_after_bytes": int(rss_after),
                "peak_rss_bytes": int(peak_rss[0]),
                "segments": outputs,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
