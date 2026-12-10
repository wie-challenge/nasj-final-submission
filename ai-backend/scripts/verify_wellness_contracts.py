#!/usr/bin/env python3
"""Fail if the vendored wellness contract no longer matches its committed manifest.

The AI backend never reads the docs repository at runtime. It vendors
``contracts/wellness/v1`` and this check recomputes every SHA-256 in
``v1/manifest.json``, so an accidental edit, a partial copy or a stale release fails CI.
Standard library only; no third-party dependency.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_ROOT = ROOT / "contracts" / "wellness"
V1 = CONTRACT_ROOT / "v1"
EXPECTED_RELEASE = "1.1.0"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify() -> list[str]:
    manifest_path = V1 / "manifest.json"
    if not manifest_path.exists():
        return [f"missing manifest: {manifest_path}"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems: list[str] = []
    if manifest.get("release") != EXPECTED_RELEASE:
        problems.append(f"release drift: {manifest.get('release')} != {EXPECTED_RELEASE}")

    listed: set[Path] = set()
    for entry in manifest.get("files", []):
        relative = str(entry["path"])
        path = CONTRACT_ROOT / relative
        listed.add(path.resolve())
        if not path.exists():
            problems.append(f"missing artifact: {relative}")
            continue
        if sha256_file(path) != entry["sha256"]:
            problems.append(f"checksum mismatch: {relative}")
        if path.stat().st_size != entry.get("bytes"):
            problems.append(f"size mismatch: {relative}")

    candidates = sorted(V1.glob("*.schema.json"))
    candidates.extend(sorted((V1 / "fixtures").rglob("*.json")))
    for path in candidates:
        if path.resolve() not in listed:
            problems.append(f"unlisted artifact: {path.relative_to(CONTRACT_ROOT).as_posix()}")
    return problems


def main() -> int:
    problems = verify()
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"wellness-contract-verification-failed ({len(problems)} problems)", file=sys.stderr)
        return 1
    print(f"wellness-contract-verified {CONTRACT_ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
