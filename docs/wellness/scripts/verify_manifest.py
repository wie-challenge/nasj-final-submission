#!/usr/bin/env python3
"""Verify a vendored wellness contract against its committed manifest.

Consumers vendor ``contracts/wellness/v1`` and run this script in CI. Any byte change,
missing file or unexpected artifact fails the check.

    python3 contracts/wellness/scripts/verify_manifest.py
    python3 contracts/wellness/scripts/verify_manifest.py --root path/to/contracts/wellness
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(root: Path, *, strict_extra: bool = True) -> list[str]:
    manifest_path = root / "v1" / "manifest.json"
    if not manifest_path.exists():
        return [f"missing manifest: {manifest_path}"]

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems: list[str] = []
    listed: set[Path] = set()

    for entry in manifest.get("files", []):
        relative = entry["path"]
        path = (root / relative).resolve()
        listed.add(path)
        if not path.exists():
            problems.append(f"missing artifact: {relative}")
            continue
        digest = sha256_file(path)
        if digest != entry["sha256"]:
            problems.append(f"checksum mismatch: {relative}")
        if path.stat().st_size != entry.get("bytes"):
            problems.append(f"size mismatch: {relative}")

    if strict_extra:
        candidates = sorted((root / "v1").glob("*.schema.json"))
        candidates.extend(sorted((root / "v1" / "fixtures").rglob("*.json")))
        for path in candidates:
            if path.resolve() not in listed:
                problems.append(f"unlisted artifact: {path.relative_to(root).as_posix()}")

    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument(
        "--allow-extra",
        action="store_true",
        help="do not fail on canonical artifacts absent from the manifest",
    )
    args = parser.parse_args(argv)

    problems = verify(args.root.resolve(), strict_extra=not args.allow_extra)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"manifest-verification-failed ({len(problems)} problems)", file=sys.stderr)
        return 1
    print(f"manifest-verified {args.root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
