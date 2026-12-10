#!/usr/bin/env python3
"""Fetch the pinned Kumo research checkpoint and verify it before packaging."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import urllib.request
from pathlib import Path

MODEL_REPO = "nvidia/Kumo-Anomaly"
MODEL_REVISION = "5724bc9d0459c1cc8b114a67288925298ed380c8"
FILES = {
    "final_model.pth": {
        "sha256": "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5",
        "size_bytes": 29_600_287,
    },
    "curriculum_medium.yaml": {
        "sha256": "55126057a54e61f949d395d1d6e7d635ddb988e3273f4c23e120a3c30d833ffa",
        "size_bytes": 2_796,
    },
}


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_file(name: str, destination: Path) -> dict[str, object]:
    expected = FILES[name]
    url = f"https://huggingface.co/{MODEL_REPO}/resolve/{MODEL_REVISION}/{name}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file():
        actual_size = destination.stat().st_size
        actual_digest = digest_file(destination)
        if actual_size == expected["size_bytes"] and actual_digest == expected["sha256"]:
            return {"size_bytes": actual_size, "sha256": actual_digest}

    fd, temp_name = tempfile.mkstemp(prefix=f".{name}.", dir=destination.parent)
    temp_path = Path(temp_name)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "nasj-ai-model-fetch/1"})
        with os.fdopen(fd, "wb") as output, urllib.request.urlopen(request, timeout=60) as response:
            if response.status != 200:
                raise RuntimeError(f"Model source returned HTTP {response.status}: {name}")
            while block := response.read(1024 * 1024):
                output.write(block)
        actual_size = temp_path.stat().st_size
        actual_digest = digest_file(temp_path)
        if actual_size != expected["size_bytes"] or actual_digest != expected["sha256"]:
            raise ValueError(f"Pinned Kumo artifact integrity check failed: {name}")
        temp_path.replace(destination)
        return {"size_bytes": actual_size, "sha256": actual_digest}
    finally:
        temp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459"),
        help="Directory where the pinned checkpoint and config are written.",
    )
    args = parser.parse_args()
    records = {name: fetch_file(name, args.output / name) for name in FILES}
    manifest = {
        "source_url": f"https://huggingface.co/{MODEL_REPO}",
        "revision": MODEL_REVISION,
        "license": "Apache-2.0",
        "files": records,
    }
    (args.output / "source_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
