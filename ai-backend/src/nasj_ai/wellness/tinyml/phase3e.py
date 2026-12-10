"""Reproducible CLI for Phase 3E comparative model selection and final held-out evaluation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from nasj_ai.wellness.datasets.storage import sha256_file, write_json
from nasj_ai.wellness.tinyml.data import load_activity_split
from nasj_ai.wellness.tinyml.final_eval import (
    package_selected_model_bundle,
    register_evaluated_candidate,
    run_final_test_evaluation,
)
from nasj_ai.wellness.tinyml.selection import (
    CANDIDATE_SPECS,
    DEFAULT_DATASET_DIR,
    DEFAULT_MLP_CONFIG_PATH,
    build_and_verify_golden_fixtures,
    evaluate_split_all_candidates,
    freeze_selection_policy,
    recover_and_verify_candidates,
)

DEFAULT_WORK_DIR = Path("models/artifacts/wellness/activity/phase3e_reports")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NASJ Wellness AI Phase 3E CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p1 = sub.add_parser("verify-candidates", help="Verify A/B/C and recover/reproduce D/E")
    p1.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p1.add_argument("--mlp-config", type=Path, default=DEFAULT_MLP_CONFIG_PATH)
    p1.add_argument("--tracking-uri", type=str, default="http://127.0.0.1:5000")
    p1.add_argument("--output", type=Path, default=DEFAULT_WORK_DIR / "candidate_recovery.json")
    p1.add_argument("--offline", action="store_true")

    p2 = sub.add_parser("compare-validation", help="Run validation-only comparative evaluation")
    p2.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p2.add_argument("--output", type=Path, default=DEFAULT_WORK_DIR / "validation_comparison.json")
    p2.add_argument("--golden-output", type=Path, default=DEFAULT_WORK_DIR / "golden_fixtures.json")

    p3 = sub.add_parser("freeze-selection", help="Freeze model-selection policy before test access")
    p3.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p3.add_argument(
        "--recovery-json", type=Path, default=DEFAULT_WORK_DIR / "candidate_recovery.json"
    )
    p3.add_argument("--output", type=Path, default=DEFAULT_WORK_DIR / "model_selection.json")
    p3.add_argument("--confidence-threshold", type=float, default=0.0)

    p4 = sub.add_parser("evaluate-test", help="Run authorized final held-out test evaluation")
    p4.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p4.add_argument(
        "--selection-record", type=Path, default=DEFAULT_WORK_DIR / "model_selection.json"
    )
    p4.add_argument(
        "--validation-report", type=Path, default=DEFAULT_WORK_DIR / "validation_comparison.json"
    )
    p4.add_argument("--output", type=Path, default=DEFAULT_WORK_DIR / "test_evaluation.json")
    p4.add_argument("--tracking-uri", type=str, default="http://127.0.0.1:5000")
    p4.add_argument("--allow-test", action="store_true")
    p4.add_argument("--offline", action="store_true")

    p5 = sub.add_parser("package-selected", help="Package immutable selected prototype bundle")
    p5.add_argument(
        "--selection-record", type=Path, default=DEFAULT_WORK_DIR / "model_selection.json"
    )
    p5.add_argument(
        "--validation-report", type=Path, default=DEFAULT_WORK_DIR / "validation_comparison.json"
    )
    p5.add_argument("--test-report", type=Path, default=DEFAULT_WORK_DIR / "test_evaluation.json")
    p5.add_argument(
        "--golden-fixtures", type=Path, default=DEFAULT_WORK_DIR / "golden_fixtures.json"
    )
    p5.add_argument(
        "--output-dir", type=Path, default=Path("models/artifacts/wellness/activity/selected")
    )
    p5.add_argument("--version", type=str, default="v0.2.0")

    p6 = sub.add_parser("register-candidate", help="Register evaluated prototype in MLflow")
    p6.add_argument(
        "--bundle-dir",
        type=Path,
        default=Path("models/artifacts/wellness/activity/selected/v0.2.0"),
    )
    p6.add_argument("--tracking-uri", type=str, default="http://127.0.0.1:5000")
    p6.add_argument("--alias", type=str, default="prototype-candidate")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "verify-candidates":
        res = recover_and_verify_candidates(
            dataset_dir=args.dataset_dir,
            mlp_config_path=args.mlp_config,
            tracking_uri=args.tracking_uri,
            log_to_mlflow=not args.offline,
        )
        write_json(res, args.output)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "output": str(args.output),
                    "summary": res["verification_summary"],
                },
                indent=2,
            )
        )
        return 0

    if args.command == "compare-validation":
        val_data = load_activity_split(
            args.dataset_dir, "validation", expected_window_length=40, allow_test=False
        )
        raw = evaluate_split_all_candidates(val_data, frozen_threshold=0.0)
        for v in raw.values():
            v.pop("_preds", None)
        report = {
            "dataset_identity": val_data.lineage.dataset_identity,
            "num_validation_windows": len(val_data.windows),
            "num_validation_participants": len(set(val_data.participant_ids)),
            "candidates": raw,
        }
        write_json(report, args.output)

        golden = build_and_verify_golden_fixtures(
            mlp_bundle_dir=Path(CANDIDATE_SPECS["candidate_d_mlp_compact_l2"]["artifact_dir"]),
            val_windows=val_data.windows,
            val_labels=val_data.labels,
        )
        write_json(golden, args.golden_output)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "validation_report": str(args.output),
                    "golden_fixtures": str(args.golden_output),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "freeze-selection":
        recovery = json.loads(args.recovery_json.read_text(encoding="utf-8"))
        out = freeze_selection_policy(
            recovery_summary=recovery,
            dataset_dir=args.dataset_dir,
            output_path=args.output,
            confidence_threshold=args.confidence_threshold,
        )
        print(
            json.dumps(
                {"status": "frozen", "path": str(out), "sha256": sha256_file(out)},
                indent=2,
            )
        )
        return 0

    if args.command == "evaluate-test":
        res = run_final_test_evaluation(
            selection_record_path=args.selection_record,
            validation_report_path=args.validation_report,
            dataset_dir=args.dataset_dir,
            allow_test=args.allow_test,
            tracking_uri=args.tracking_uri,
            log_to_mlflow=not args.offline,
        )
        write_json(res, args.output)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "output": str(args.output),
                    "primary_acceptance": res["primary_acceptance"],
                    "mlflow_eval_runs": res["mlflow_eval_runs"],
                },
                indent=2,
            )
        )
        return 0

    if args.command == "package-selected":
        out = package_selected_model_bundle(
            selection_record_path=args.selection_record,
            validation_report_path=args.validation_report,
            test_report_path=args.test_report,
            golden_fixtures_path=args.golden_fixtures,
            output_dir=args.output_dir,
            version=args.version,
        )
        print(
            json.dumps(
                {
                    "status": "packaged",
                    "bundle_dir": str(out),
                    "manifest_sha256": sha256_file(out / "manifest.json"),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "register-candidate":
        res = register_evaluated_candidate(
            selected_bundle_dir=args.bundle_dir,
            tracking_uri=args.tracking_uri,
            alias=args.alias,
        )
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
