"""Configuration models for activity-recognition baselines."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import Field

from nasj_ai.schemas.common import StrictModel


class CandidateMotionThreshold(StrictModel):
    """Candidate deterministic motion-detection rule configuration."""

    name: str = Field(min_length=1, max_length=64)
    accel_dev_g: float = Field(gt=0.0, le=2.0)
    min_active_fraction: float = Field(gt=0.0, le=1.0)
    min_gyro_mag_dps: float = Field(ge=0.0, le=10000.0)
    min_accel_std_g: float = Field(ge=0.0, le=10000.0)


class ActivityBaselineConfig(StrictModel):
    """Typed configuration for Phase 3A activity baseline experiments."""

    experiment_name: str = Field(default="nasj/wellness/activity-recognition", min_length=1)
    tracking_uri: str = Field(default="http://127.0.0.1:5000", min_length=5)
    seed: int = Field(default=42, ge=0)
    sampling_frequency_hz: float = Field(default=20.0, gt=0.0, le=1000.0)
    window_length: int = Field(default=40, ge=2, le=2000)
    include_temporal_features: bool = True
    include_fft_features: bool = False
    simulator_motion_deviation_g: float = Field(default=0.1, gt=0.0, le=2.0)
    simulator_active_fraction_threshold: float = Field(default=0.2, gt=0.0, le=1.0)
    candidate_thresholds: list[CandidateMotionThreshold] = Field(min_length=1)


def load_activity_baseline_config(path: Path) -> ActivityBaselineConfig:
    """Load ActivityBaselineConfig from a YAML file."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return ActivityBaselineConfig.model_validate(raw)
