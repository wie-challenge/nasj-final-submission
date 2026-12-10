"""Safely stage and inventory an owner-downloaded EmpaticaE4Stress v2 archive."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from nasj_ai.wellness.datasets.storage import safe_extract_zip, sha256_file, write_json

EXPECTED_FILES = {"ACC.csv", "BVP.csv", "EDA.csv", "HR.csv", "IBI.csv", "TEMP.csv"}


def inspect_extracted_dataset(root: Path) -> dict[str, object]:
    subject_dirs = sorted(root.rglob("subject_*"))
    subject_dirs = [path for path in subject_dirs if path.is_dir()]
    if len(subject_dirs) != 29:
        raise ValueError(f"Expected 29 subject folders, found {len(subject_dirs)}")

    participants: list[dict[str, object]] = []
    for subject_dir in subject_dirs:
        present = {path.name for path in subject_dir.glob("*.csv")}
        missing = EXPECTED_FILES - present
        if missing:
            raise ValueError(f"{subject_dir.name} is missing expected files: {sorted(missing)}")
        files: dict[str, dict[str, object]] = {}
        for filename in sorted(EXPECTED_FILES):
            path = subject_dir / filename
            with path.open(newline="", encoding="utf-8-sig") as handle:
                reader = csv.reader(handle)
                first = next(reader, [])
                second = next(reader, [])
            files[filename] = {
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
                "header_rows": [first, second],
            }
        participants.append({"participant_id": subject_dir.name, "files": files})

    return {"participant_count": len(participants), "participants": participants}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Owner-downloaded official v2 ZIP archive")
    parser.add_argument("output_dir", type=Path, help="Raw dataset directory outside Git")
    args = parser.parse_args()
    archive = args.archive.resolve(strict=True)
    output_dir = args.output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite non-empty output directory: {output_dir}")

    extracted = output_dir / "source"
    members = safe_extract_zip(archive, extracted)
    structure = inspect_extracted_dataset(extracted)
    receipt = {
        "dataset_name": "empatica_e4_stress",
        "dataset_version": "2",
        "doi": "10.17632/kb42z77m2g.2",
        "official_url": "https://data.mendeley.com/datasets/kb42z77m2g/2",
        "license_reported_by_source": "CC BY 4.0",
        "archive_filename": archive.name,
        "archive_sha256": sha256_file(archive),
        "archive_size_bytes": archive.stat().st_size,
        "imported_at": datetime.now(UTC).isoformat(),
        "archive_member_count": len(members),
        "archive_members": sorted(members),
        "structure": structure,
        "protocol_annotations_verified": False,
        "status": "raw_source_inventory_only",
    }
    write_json(receipt, output_dir / "source_import_manifest.json")
    print(
        json.dumps({"output_dir": str(output_dir), "participants": structure["participant_count"]})
    )


if __name__ == "__main__":
    main()
