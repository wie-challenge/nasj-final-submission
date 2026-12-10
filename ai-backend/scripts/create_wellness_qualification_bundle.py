"""Build a deterministic, content-manifested archive for local/hosted qualification."""

from __future__ import annotations

import argparse
from pathlib import Path

from nasj_ai.mlops.qualification_bundle import create_bundle


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--iot-header", type=Path, required=True)
    parser.add_argument("--max-uncompressed-bytes", type=int, default=1_000_000_000)
    args = parser.parse_args()
    result = create_bundle(
        repository_root=Path(__file__).resolve().parents[1],
        iot_header=args.iot_header,
        output=args.output,
        max_uncompressed_bytes=args.max_uncompressed_bytes,
    )
    print(f"archive={result['archive']['path']}")
    print(f"size_bytes={result['archive']['size_bytes']}")
    print(f"sha256={result['archive']['sha256']}")
    print(f"manifest={args.output.resolve()}.manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
