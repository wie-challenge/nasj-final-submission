"""Verify selected TinyML model bundle, cross-repo C++ export checksums, and promotion gate."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import cast

from nasj_ai.mlops.registry import assert_model_approved_for_deployment

EXPECTED_FP32_HEADER_SHA256 = "870ffa93aa8869ddde8f3cbc3e6b03efcc92737fe95e403acfea83a42aa52888"
EXPECTED_INT8_HEADER_SHA256 = "d6e1bb9d9db223149027035c04952627bbfd551213e53a8b2ad448ee51eac4cf"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_selected_bundle(bundle_dir: Path) -> dict[str, object]:
    manifest_path = bundle_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checksums = manifest.get("file_checksums", {})
    if not isinstance(checksums, dict) or not checksums:
        raise ValueError("manifest.json missing file_checksums")

    for filename, expected_sha in checksums.items():
        target = bundle_dir / filename
        if not target.is_file():
            raise FileNotFoundError(f"Missing bundle file: {target}")
        actual_sha = sha256_file(target)
        if actual_sha != expected_sha:
            raise ValueError(f"Checksum mismatch for {filename}: {actual_sha} != {expected_sha}")
    return cast(dict[str, object], manifest)


def verify_iot_exports(iot_embedded_dir: Path) -> None:
    fp32 = iot_embedded_dir / "models" / "model_fp32.hpp"
    int8 = iot_embedded_dir / "models" / "model_int8.hpp"
    if not fp32.is_file() or not int8.is_file():
        raise FileNotFoundError(f"Missing C++ model headers in {iot_embedded_dir / 'models'}")
    actual_fp32 = sha256_file(fp32)
    actual_int8 = sha256_file(int8)
    if actual_fp32 != EXPECTED_FP32_HEADER_SHA256:
        raise ValueError(
            f"model_fp32.hpp SHA-256 mismatch: {actual_fp32} != {EXPECTED_FP32_HEADER_SHA256}"
        )
    if actual_int8 != EXPECTED_INT8_HEADER_SHA256:
        raise ValueError(
            f"model_int8.hpp SHA-256 mismatch: {actual_int8} != {EXPECTED_INT8_HEADER_SHA256}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bundle-dir",
        type=Path,
        default=Path("models/artifacts/wellness/activity/selected/v0.2.0"),
    )
    parser.add_argument(
        "--iot-embedded-dir",
        type=Path,
        default=Path("../iot/embedded"),
    )
    args = parser.parse_args()

    manifest = verify_selected_bundle(args.bundle_dir)
    verify_iot_exports(args.iot_embedded_dir)

    # Confirm unapproved prototype model cannot pass deployment promotion gate
    try:
        assert_model_approved_for_deployment(manifest)
    except PermissionError:
        pass
    else:
        raise AssertionError("Unapproved prototype model unexpectedly passed promotion gate")

    print(
        json.dumps(
            {
                "artifact_name": manifest["artifact_name"],
                "artifact_version": manifest["artifact_version"],
                "primary_run_name": manifest["primary_run_name"],
                "approval_status": manifest["approval_status"],
                "fp32_header_sha256": EXPECTED_FP32_HEADER_SHA256,
                "promotion_gate_blocked_unapproved": True,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
