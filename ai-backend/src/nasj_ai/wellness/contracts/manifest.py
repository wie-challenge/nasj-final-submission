"""Versioned dataset manifest contract for Wellness AI datasets."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from nasj_ai.schemas.common import Identifier, StrictModel
from nasj_ai.wellness.contracts.common import (
    SCHEMA_VERSION,
    DataProvenance,
    PublicSourceMetadata,
    Sha256Hex,
    VersionStr,
)


class SplitMetadata(StrictModel):
    """Metadata describing a single dataset split artifact."""

    filename: str = Field(min_length=1, max_length=128)
    num_records: int = Field(ge=1)
    num_sessions: int = Field(ge=1)
    participant_ids: list[Identifier] = Field(min_length=1)
    label_distribution: dict[str, int]
    sha256: Sha256Hex

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        for label, count in self.label_distribution.items():
            if count < 0:
                raise ValueError(f"Negative count for label {label}")
        return self


class DatasetManifest(StrictModel):
    """Reproducible manifest for a versioned Wellness AI dataset."""

    dataset_name: Identifier
    dataset_version: VersionStr
    schema_version: Literal["1.0.0"] = SCHEMA_VERSION
    created_at: datetime
    generator_version: VersionStr
    generator_seed: int = Field(ge=0)
    config_checksum: Sha256Hex
    data_origin: DataProvenance = "synthetic"
    source_metadata: PublicSourceMetadata | None = None
    source_revision: str | None = Field(default=None, min_length=7, max_length=64)
    preprocessing_version: VersionStr | None = None
    dependency_versions: dict[str, str] = Field(default_factory=dict)
    sampling_config: dict[str, Any]
    num_sessions: int = Field(ge=1)
    num_records: int = Field(ge=1)
    label_distribution: dict[str, int]
    scenario_distribution: dict[str, int]
    splits: dict[str, SplitMetadata] = Field(min_length=1)
    file_checksums: dict[str, Sha256Hex] = Field(min_length=1)
    window_counts: dict[str, int] = Field(default_factory=dict)
    quality_summary: dict[str, Any] = Field(default_factory=dict)
    transformation_history: list[str] = Field(default_factory=list)
    content_reproducible: bool = True
    byte_reproducible: bool = False
    known_limitations: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_manifest_consistency(self) -> Self:
        if self.data_origin == "public_research" and self.source_metadata is None:
            raise ValueError("public_research manifests require source_metadata")
        for mapping_name, mapping in (
            ("label_distribution", self.label_distribution),
            ("scenario_distribution", self.scenario_distribution),
        ):
            for key, count in mapping.items():
                if count < 0:
                    raise ValueError(f"Negative count in {mapping_name} for {key}")

        total_split_records = sum(split.num_records for split in self.splits.values())
        if total_split_records != self.num_records:
            raise ValueError(
                f"Sum of split records ({total_split_records}) != num_records ({self.num_records})"
            )

        for split_name, split in self.splits.items():
            expected_hash = self.file_checksums.get(split.filename)
            if expected_hash is None:
                raise ValueError(
                    f"Split '{split_name}' file '{split.filename}' missing from file_checksums"
                )
            if expected_hash != split.sha256:
                raise ValueError(
                    f"Checksum mismatch for split '{split_name}' file '{split.filename}'"
                )

        return self
