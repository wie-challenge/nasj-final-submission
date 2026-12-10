#!/usr/bin/env python3
"""Verify retained public wellness releases, source archives and split isolation."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from nasj_ai.wellness.datasets.storage import read_parquet, verify_release
from nasj_ai.wellness.datasets.validation import validate_activity_release


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _release(root: Path, relative: str, family: str) -> dict[str, Any]:
    path = root / relative
    manifest_path = path / "manifest.json"
    manifest_hash = sha256(manifest_path)
    manifest = validate_activity_release(path) if family == "activity" else verify_release(path)
    participants: dict[str, set[str]] = {}
    temporal_keys: dict[str, set[tuple[str, str, int, int]]] = {}
    for split, metadata in manifest.splits.items():
        table = read_parquet(path / metadata.filename)
        rows = table.to_pylist()
        found = {row["participant_id"] for row in rows}
        if found != set(metadata.participant_ids):
            raise ValueError(f"participant mismatch in {relative}/{split}")
        if any(row["split"] != split for row in rows):
            raise ValueError(f"split column mismatch in {relative}/{split}")
        participants[split] = found
        keys: set[tuple[str, str, int, int]] = set()
        for row in rows:
            if "start_timestamp_ms" in row:
                key = (
                    row["participant_id"],
                    row["source_segment_id"],
                    row["start_timestamp_ms"],
                    row["end_timestamp_ms"],
                )
            elif "timestamp_ms" in row:
                key = (
                    row["participant_id"],
                    row["sequence_id"],
                    row["timestamp_ms"],
                    row["timestamp_ms"] + 1,
                )
            else:
                raise ValueError(f"no temporal key available in {relative}/{split}")
            keys.add(key)
        temporal_keys[split] = keys
    names = sorted(participants)
    for index, left in enumerate(names):
        for right in names[index + 1 :]:
            if participants[left] & participants[right]:
                raise ValueError(f"participant leakage in {relative}: {left}/{right}")
            if temporal_keys[left] & temporal_keys[right]:
                raise ValueError(f"temporal row overlap in {relative}: {left}/{right}")
    return {
        "release": relative,
        "manifest_sha256": manifest_hash,
        "dataset_version": manifest.dataset_version,
        "records": manifest.num_records,
        "splits": {
            split: {"participants": len(participants[split]), "records": meta.num_records}
            for split, meta in manifest.splits.items()
        },
        "participant_disjoint": True,
        "temporal_overlap_across_splits": False,
        "manifest_content_reproducible": manifest.content_reproducible,
        "manifest_byte_reproducible": manifest.byte_reproducible,
        "reproducibility_status": "CONTENT_ONLY"
        if manifest.content_reproducible and not manifest.byte_reproducible
        else "BYTE_REPRODUCIBLE"
        if manifest.byte_reproducible
        else "NOT_DECLARED",
        "license": manifest.source_metadata.license if manifest.source_metadata else None,
        "checksummed_files": len(manifest.file_checksums),
    }


def qualify(root: Path, artifact_root: Path | None = None) -> dict[str, Any]:
    artifact_root = artifact_root or root
    source_checks = {}
    for source_name in ("wisdm", "ppg_dalia"):
        source_path = root / "data/sources" / f"{source_name}.yaml"
        source = yaml.safe_load(source_path.read_text(encoding="utf-8"))
        archive = artifact_root / "data/raw" / source_name / "archive" / source["archive_filename"]
        digest = sha256(archive)
        if digest != source["expected_archive_sha256"]:
            raise ValueError(f"source archive digest mismatch: {source_name}")
        source_checks[source_name] = {
            "archive_sha256": digest,
            "expected_sha256_match": True,
            "license": source["license"],
            "attribution_present": bool(source.get("attribution")),
            "source_url_present": bool(source.get("official_url")),
        }
    releases = []
    for family, prefix, versions in (
        ("activity", "data/processed/wellness/activity/wisdm", ("v0.1.0", "v0.1.1")),
        (
            "physiological",
            "data/processed/wellness/physiological/ppg_dalia",
            ("v0.1.0", "v0.1.1", "v0.1.2"),
        ),
    ):
        for version in versions:
            releases.append(_release(artifact_root, f"{prefix}/{version}", family))
    return {
        "schema_version": "nasj.wellness-dataset-qualification/1",
        "status": "ARTIFACT_INTEGRITY_AND_PARTITION_PASS",
        "source_archives": source_checks,
        "releases": releases,
        "known_limitations": [
            (
                "Content reproducibility is declared but byte-for-byte regeneration is not "
                "established (release manifests declare byte_reproducible=false)."
            ),
            (
                "No independent preprocessing regeneration was run; this check verifies retained "
                "outputs against their manifests and source archive digests."
            ),
            (
                "This validates participant and temporal row isolation in retained partitions; "
                "it does not prove source clinical validity or anomaly label suitability."
            ),
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--artifact-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = qualify(
        args.root.resolve(), args.artifact_root.resolve() if args.artifact_root else None
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": result["status"],
                "releases": len(result["releases"]),
                "output": str(args.output),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
