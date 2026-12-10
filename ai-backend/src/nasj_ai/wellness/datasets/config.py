"""Configuration models and YAML loaders for wellness dataset pipelines."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field

from nasj_ai.schemas.common import Identifier, StrictModel
from nasj_ai.wellness.contracts.common import DevelopmentActivityLabel, VersionStr


class SourceConfig(StrictModel):
    """Source metadata loaded from data/sources/<name>.yaml."""

    dataset_name: Identifier
    original_source_id: str = Field(min_length=1, max_length=128)
    official_url: str = Field(min_length=10, max_length=512)
    download_url: str = Field(min_length=10, max_length=512)
    doi: str | None = Field(default=None, min_length=5, max_length=128)
    dataset_release: str = Field(min_length=1, max_length=64)
    license: str = Field(min_length=1, max_length=128)
    attribution: str = Field(min_length=1, max_length=512)
    archive_filename: str = Field(min_length=1, max_length=256)
    expected_archive_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", description="Pinned official source archive digest"
    )
    original_units: dict[str, str]
    normalized_units: dict[str, str]
    activity_key: dict[str, str] = Field(default_factory=dict)


class WisdmSplitConfig(StrictModel):
    train: int = Field(ge=1)
    validation: int = Field(ge=1)
    test: int = Field(ge=1)


class WisdmPipelineConfig(StrictModel):
    """Pipeline configuration for WISDM smartwatch adaptation."""

    dataset_name: Identifier = "wisdm"
    adapter_version: VersionStr = "0.1.0"
    preprocessing_version: VersionStr = "0.1.0"
    target_sampling_frequency_hz: float = Field(default=20.0, gt=0.0, le=100.0)
    max_gap_ms: int = Field(default=250, ge=50, le=10_000)
    sync_tolerance_ms: float = Field(default=50.0, gt=0.0, le=500.0)
    window_duration_s: float = Field(default=2.0, gt=0.0, le=60.0)
    window_overlap: float = Field(default=0.5, ge=0.0, lt=1.0)
    min_valid_coverage: float = Field(default=0.9, gt=0.0, le=1.0)
    splits: WisdmSplitConfig
    label_mapping: dict[str, DevelopmentActivityLabel]
    known_limitations: list[str] = Field(min_length=1)


def load_yaml_dict(path: Path) -> dict[str, Any]:
    """Load a YAML mapping from disk."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return raw


def config_sha256(model: StrictModel) -> str:
    """Compute deterministic SHA-256 checksum of a configuration model."""
    canonical = json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
