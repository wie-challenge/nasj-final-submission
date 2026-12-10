from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from nasj_ai.wellness.datasets.config import SourceConfig
from nasj_ai.wellness.datasets.storage import verify_expected_sha256


def _source(source_name: str) -> SourceConfig:
    import yaml

    path = Path("data/sources") / f"{source_name}.yaml"
    return SourceConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("source_name", ["wisdm", "ppg_dalia"])
def test_public_dataset_source_hash_is_pinned(source_name: str) -> None:
    source = _source(source_name)
    assert source.expected_archive_sha256 is not None
    assert len(source.expected_archive_sha256) == 64


def test_archive_hash_verification_rejects_mismatch(tmp_path: Path) -> None:
    archive = tmp_path / "archive.zip"
    archive.write_bytes(b"synthetic archive")
    expected = hashlib.sha256(b"different archive").hexdigest()

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_expected_sha256(archive, expected)


def test_archive_hash_verification_accepts_matching_digest(tmp_path: Path) -> None:
    archive = tmp_path / "archive.zip"
    archive.write_bytes(b"synthetic archive")
    expected = hashlib.sha256(archive.read_bytes()).hexdigest()

    assert verify_expected_sha256(archive, expected) == expected
