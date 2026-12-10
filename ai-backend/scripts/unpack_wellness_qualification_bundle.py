"""Install a checksum-verified wellness research bundle into ignored paths."""

from __future__ import annotations

import argparse
from pathlib import Path

from nasj_ai.mlops.qualification_bundle import install_bundle


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--repository-root", type=Path)
    args = parser.parse_args()
    repository_root = args.repository_root or Path(__file__).resolve().parents[1]
    install_bundle(
        args.archive.resolve(),
        repository_root.resolve(),
        expected_sha256=args.expected_sha256,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
