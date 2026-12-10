"""Typed configuration for Phase 4A statistical anomaly detection."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field

from nasj_ai.schemas.common import StrictModel


class AnomalyBaselineConfig(StrictModel):
    """Bounded experiment configuration for Phase 4A statistical baselines."""

    experiment_name: str = Field(default="nasj/wellness/anomaly-detection", min_length=1)
    tracking_uri: str = Field(default="http://127.0.0.1:5000", min_length=5)
    seed: int = Field(default=42, ge=0)
    sampling_frequency_hz: float = Field(default=1.0, gt=0.0, le=100.0)
    approved_features: list[str] = Field(default_factory=lambda: ["motion_energy", "eda_us"])
    window_lengths_s: list[int] = Field(default_factory=lambda: [30, 60, 120], min_length=1)
    ewma_alphas: list[float] = Field(default_factory=lambda: [0.05, 0.1, 0.2], min_length=1)
    min_history_samples: int = Field(default=15, ge=3, le=300)
    flatline_window_s: int = Field(default=15, ge=3, le=300)
    flatline_eps: float = Field(default=1e-6, gt=0.0)
    aggregation_modes: list[Literal["max", "mean"]] = Field(default=["max", "mean"], min_length=1)
    candidate_thresholds: list[float] = Field(
        default_factory=lambda: [2.5, 3.0, 3.5, 4.0, 4.5, 5.0], min_length=1
    )
    max_background_flags_per_hour: float = Field(default=60.0, gt=0.0)
    event_merge_gap_s: int = Field(default=5, ge=0)
    event_match_tolerance_s: int = Field(default=10, ge=0)
    min_event_duration_s: int = Field(default=1, ge=1)
    artifact_output_dir: str = Field(
        default="models/artifacts/wellness/anomaly/statistical", min_length=1
    )
    artifact_version: str = Field(default="v0.1.0", min_length=1)


def load_anomaly_baseline_config(path: Path) -> AnomalyBaselineConfig:
    """Load AnomalyBaselineConfig from a YAML file."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return AnomalyBaselineConfig.model_validate(raw)
