#!/usr/bin/env python3
"""Build or check the immutable wellness contract manifest.

The manifest hashes the artifact set consumers vendor: every ``v1/*.schema.json`` and
every file under ``v1/fixtures/``. It is deterministic: re-running the builder on
unchanged inputs produces byte-identical output.

    python3 contracts/wellness/scripts/build_manifest.py
    python3 contracts/wellness/scripts/build_manifest.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "v1"
MANIFEST = V1 / "manifest.json"
CONTRACT_ROOT = ROOT.parent.parent  # repository root, for human-readable paths

METADATA: dict[str, Any] = {
    "contract": "nasj-wellness",
    "release": "1.1.0",
    "wire_versions": {
        "device_event": "1.1.0",
        "accepted_event": "1.1.0",
        "processing_result": "1.1.0",
        "daily_summary": "1.1.0",
        "weekly_summary": "1.1.0",
        "device_status": "1.1.0",
        "settings": "1.1.0",
    },
    "json_schema_dialect": "https://json-schema.org/draft/2020-12/schema",
    "digest_algorithm": "jcs-sha256",
    "algorithm_version": "wellness-aggregation/1.1.0",
    "default_timezone": "Africa/Tunis",
    "generated_by": "contracts/wellness/scripts/build_manifest.py",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def artifact_paths() -> list[Path]:
    paths = sorted(V1.glob("*.schema.json"))
    paths.extend(sorted((V1 / "fixtures").rglob("*.json")))
    return [path for path in paths if path.resolve() != MANIFEST.resolve()]


def build_manifest() -> dict[str, Any]:
    files = []
    for path in artifact_paths():
        relative = path.relative_to(ROOT).as_posix()
        files.append(
            {
                "path": relative,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    manifest = dict(METADATA)
    manifest["files"] = files
    return manifest


def serialized(manifest: dict[str, Any]) -> str:
    return json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the committed manifest matches the artifacts instead of writing it",
    )
    args = parser.parse_args(argv)

    expected = serialized(build_manifest())
    if args.check:
        if not MANIFEST.exists():
            print(f"manifest missing: {MANIFEST}", file=sys.stderr)
            return 1
        if MANIFEST.read_text(encoding="utf-8") != expected:
            print(
                "manifest drift: committed manifest does not match the canonical artifacts",
                file=sys.stderr,
            )
            return 1
        print(f"manifest-ok {MANIFEST.relative_to(CONTRACT_ROOT).as_posix()}")
        return 0

    MANIFEST.write_text(expected, encoding="utf-8")
    counted = len(build_manifest()["files"])
    print(f"wrote {MANIFEST.relative_to(CONTRACT_ROOT).as_posix()} ({counted} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
