#!/usr/bin/env python3
"""Vendor the canonical wellness contract into a consumer repository (build-time only).

Consumers never read the docs repository at runtime or follow a mutable branch. This script
is the deterministic way to refresh a vendored copy during development:

    python3 contracts/wellness/scripts/sync_contracts.py --dest ../website/packages/contracts/contracts/wellness

It copies exactly the manifest artifact set plus ``v1/manifest.json`` and then verifies the
result. The destination is a plain directory; committing the copied files is the consumer's
responsibility.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_manifest  # noqa: E402
import verify_manifest  # noqa: E402

SOURCE = Path(__file__).resolve().parents[1]


def sync(destination: Path) -> list[Path]:
    manifest = build_manifest.build_manifest()
    copied: list[Path] = []
    for entry in manifest["files"]:
        relative = entry["path"]
        source = SOURCE / relative
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.append(target)
    manifest_target = destination / "v1" / "manifest.json"
    manifest_target.write_text(build_manifest.serialized(manifest), encoding="utf-8")
    copied.append(manifest_target)
    return copied


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args(argv)

    destination = args.dest.resolve()
    if destination == SOURCE:
        print("destination is the canonical source", file=sys.stderr)
        return 1
    copied = sync(destination)
    problems = verify_manifest.verify(destination)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    print(f"synced {len(copied)} files to {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
