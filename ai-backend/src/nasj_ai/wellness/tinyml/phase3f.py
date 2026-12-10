"""Reproducible CLI for Phase 3F embedded export, quantization, parity, and packaging."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from nasj_ai.wellness.tinyml.embedded_evaluation import execute_phase3f_pipeline
from nasj_ai.wellness.tinyml.embedded_export import (
    export_headers_to_iot,
    verify_selected_parent_bundle,
)
from nasj_ai.wellness.tinyml.quantization import (
    calibrate_quantized_models,
    evaluate_quantization_candidates,
)

DEFAULT_SELECTED_DIR = Path("models/artifacts/wellness/activity/selected/v0.2.0")
DEFAULT_DATASET_DIR = Path("data/processed/wellness/activity/wisdm/v0.1.1")
DEFAULT_IOT_EMBEDDED_DIR = Path("../iot/embedded")
DEFAULT_EMBEDDED_OUTPUT_DIR = Path("models/artifacts/wellness/activity/embedded")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NASJ Wellness AI Phase 3F CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p1 = sub.add_parser("verify-parent", help="Verify frozen v0.2.0 parent model bundle")
    p1.add_argument("--bundle-dir", type=Path, default=DEFAULT_SELECTED_DIR)

    p2 = sub.add_parser("export-models", help="Calibrate and export FP32/INT8 headers to iot")
    p2.add_argument("--bundle-dir", type=Path, default=DEFAULT_SELECTED_DIR)
    p2.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p2.add_argument("--iot-models-dir", type=Path, default=DEFAULT_IOT_EMBEDDED_DIR / "models")

    p3 = sub.add_parser("evaluate-quantization", help="Evaluate FP32 vs INT8 on validation split")
    p3.add_argument("--bundle-dir", type=Path, default=DEFAULT_SELECTED_DIR)
    p3.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)

    p4 = sub.add_parser("run-all", help="Execute full Phase 3F pipeline + MLflow + packaging")
    p4.add_argument("--bundle-dir", type=Path, default=DEFAULT_SELECTED_DIR)
    p4.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p4.add_argument("--iot-embedded-dir", type=Path, default=DEFAULT_IOT_EMBEDDED_DIR)
    p4.add_argument("--output-dir", type=Path, default=DEFAULT_EMBEDDED_OUTPUT_DIR)
    p4.add_argument("--version", type=str, default="v0.1.0")
    p4.add_argument("--tracking-uri", type=str, default="http://127.0.0.1:5000")
    p4.add_argument("--offline", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "verify-parent":
        info = verify_selected_parent_bundle(args.bundle_dir)
        print(
            json.dumps(
                {
                    "status": "verified",
                    "manifest_sha256": info["manifest_sha256"],
                    "npz_sha256": info["npz_sha256"],
                },
                indent=2,
            )
        )
        return 0

    if args.command == "export-models":
        info = verify_selected_parent_bundle(args.bundle_dir)
        qparams = calibrate_quantized_models(
            selected_bundle_dir=args.bundle_dir, dataset_dir=args.dataset_dir
        )
        hashes = export_headers_to_iot(
            parent_info=info, quant_params=qparams, iot_models_dir=args.iot_models_dir
        )
        print(json.dumps({"status": "exported", "headers": hashes}, indent=2))
        return 0

    if args.command == "evaluate-quantization":
        qparams = calibrate_quantized_models(
            selected_bundle_dir=args.bundle_dir, dataset_dir=args.dataset_dir
        )
        res = evaluate_quantization_candidates(params=qparams, dataset_dir=args.dataset_dir)
        print(json.dumps(res["target_checks"], indent=2))
        return 0

    if args.command == "run-all":
        res = execute_phase3f_pipeline(
            selected_bundle_dir=args.bundle_dir,
            dataset_dir=args.dataset_dir,
            iot_embedded_dir=args.iot_embedded_dir,
            embedded_output_dir=args.output_dir,
            version=args.version,
            tracking_uri=args.tracking_uri,
            log_to_mlflow=not args.offline,
        )
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
