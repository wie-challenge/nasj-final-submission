"""Standalone CLI for NASJ Wellness AI dataset operations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from nasj_ai.wellness.datasets.adapters.wisdm import import_wisdm, inspect_wisdm
from nasj_ai.wellness.datasets.config import SourceConfig, WisdmPipelineConfig, load_yaml_dict
from nasj_ai.wellness.datasets.generators.release import (
    SyntheticDatasetConfig,
    generate_synthetic_releases,
)
from nasj_ai.wellness.datasets.storage import (
    download_file,
    safe_extract_zip,
    verify_expected_sha256,
    verify_release,
)
from nasj_ai.wellness.datasets.validation import validate_activity_release


def _source_yaml(source: str) -> Path:
    normalized = source.replace("-", "_")
    return Path("data") / "sources" / f"{normalized}.yaml"


def _cmd_download(args: argparse.Namespace) -> int:
    source_key = args.source.replace("-", "_")
    src_cfg = SourceConfig.model_validate(load_yaml_dict(_source_yaml(source_key)))
    archive_dir = Path("data") / "raw" / source_key / "archive"
    archive_path = archive_dir / src_cfg.archive_filename
    download_file(src_cfg.download_url, archive_path, timeout_s=600.0)
    archive_sha256 = verify_expected_sha256(archive_path, src_cfg.expected_archive_sha256)
    extracted_dir = Path("data") / "raw" / source_key / "extracted"
    if not extracted_dir.exists():
        safe_extract_zip(archive_path, extracted_dir)
        for nested_name in ("wisdm-dataset.zip", "data.zip"):
            inner_zip = extracted_dir / nested_name
            if inner_zip.exists():
                safe_extract_zip(inner_zip, extracted_dir)
    print(
        json.dumps(
            {
                "source": source_key,
                "archive": str(archive_path),
                "size_bytes": archive_path.stat().st_size,
                "sha256": archive_sha256,
            },
            indent=2,
        )
    )
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    source_key = args.source.replace("-", "_")
    extracted_dir = Path("data") / "raw" / source_key / "extracted"
    if source_key == "wisdm":
        summary: dict[str, Any] = inspect_wisdm(extracted_dir)
    elif source_key == "ppg_dalia":
        from nasj_ai.wellness.datasets.adapters.ppg_dalia import inspect_ppg_dalia

        summary = inspect_ppg_dalia(extracted_dir)
    else:
        raise ValueError(f"Unsupported source: {args.source}")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    source_key = args.source.replace("-", "_")
    src_cfg = SourceConfig.model_validate(load_yaml_dict(_source_yaml(source_key)))
    raw_dir = Path("data") / "raw" / source_key
    archive_path = raw_dir / "archive" / src_cfg.archive_filename
    verify_expected_sha256(archive_path, src_cfg.expected_archive_sha256)
    extracted_dir = raw_dir / "extracted"
    output_dir = Path(args.output)

    if source_key == "wisdm":
        pipe_cfg = WisdmPipelineConfig.model_validate(load_yaml_dict(Path(args.config)))
        manifest = import_wisdm(
            extracted_dir=extracted_dir,
            archive_path=archive_path,
            source_cfg=src_cfg,
            pipeline_cfg=pipe_cfg,
            output_dir=output_dir,
            version=args.version,
            seed=args.seed,
        )
    elif source_key == "ppg_dalia":
        from nasj_ai.wellness.datasets.adapters.ppg_dalia import (
            PpgDaliaPipelineConfig,
            import_ppg_dalia,
        )

        dalia_cfg = PpgDaliaPipelineConfig.model_validate(load_yaml_dict(Path(args.config)))
        manifest = import_ppg_dalia(
            extracted_dir=extracted_dir,
            archive_path=archive_path,
            source_cfg=src_cfg,
            pipeline_cfg=dalia_cfg,
            output_dir=output_dir,
            version=args.version,
            seed=args.seed,
        )
    else:
        raise ValueError(f"Unsupported source: {args.source}")

    print(json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    cfg = SyntheticDatasetConfig.model_validate(load_yaml_dict(Path(args.config)))
    act_manifest, phys_manifest = generate_synthetic_releases(
        cfg=cfg,
        output_dir=Path(args.output),
        version=args.version,
        seed=args.seed,
    )
    print(
        json.dumps(
            {
                "activity": act_manifest.model_dump(mode="json"),
                "physiological": phys_manifest.model_dump(mode="json"),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    release_dir = Path(args.path)
    manifest = verify_release(release_dir)
    if manifest.dataset_name == "wisdm_watch_activity":
        validate_activity_release(release_dir)
    print(
        json.dumps(
            {
                "status": "valid",
                "dataset": manifest.dataset_name,
                "version": manifest.dataset_version,
            }
        )
    )
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    manifest = verify_release(Path(args.path))
    print(json.dumps({"status": "verified", "files": len(manifest.file_checksums)}))
    return 0


def _cmd_summary(args: argparse.Namespace) -> int:
    manifest = verify_release(Path(args.path))
    print(
        json.dumps(
            {
                "dataset_name": manifest.dataset_name,
                "dataset_version": manifest.dataset_version,
                "data_origin": manifest.data_origin,
                "num_sessions": manifest.num_sessions,
                "num_records": manifest.num_records,
                "label_distribution": manifest.label_distribution,
                "splits": {k: v.num_records for k, v in manifest.splits.items()},
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nasj_ai.wellness.datasets")
    sub = parser.add_subparsers(dest="command", required=True)

    p_dl = sub.add_parser("download", help="Download and extract a public dataset archive")
    p_dl.add_argument("--source", required=True, choices=["wisdm", "ppg-dalia"])
    p_dl.set_defaults(func=_cmd_download)

    p_insp = sub.add_parser("inspect", help="Inspect an extracted public dataset")
    p_insp.add_argument("--source", required=True, choices=["wisdm", "ppg-dalia"])
    p_insp.set_defaults(func=_cmd_inspect)

    p_imp = sub.add_parser("import", help="Import and normalize a public dataset release")
    p_imp.add_argument("--source", required=True, choices=["wisdm", "ppg-dalia"])
    p_imp.add_argument("--config", required=True)
    p_imp.add_argument("--output", default=None)
    p_imp.add_argument("--version", default="v0.1.0")
    p_imp.add_argument("--seed", type=int, default=42)
    p_imp.set_defaults(func=_cmd_import)

    p_gen = sub.add_parser("generate", help="Generate synthetic wellness datasets")
    p_gen.add_argument("--config", required=True)
    p_gen.add_argument("--output", required=True)
    p_gen.add_argument("--version", default="v0.1.0")
    p_gen.add_argument("--seed", type=int, default=42)
    p_gen.set_defaults(func=_cmd_generate)

    p_val = sub.add_parser("validate", help="Validate a dataset release")
    p_val.add_argument("--path", required=True)
    p_val.set_defaults(func=_cmd_validate)

    p_ver = sub.add_parser("verify", help="Verify manifest and file SHA-256 checksums")
    p_ver.add_argument("--path", required=True)
    p_ver.set_defaults(func=_cmd_verify)

    p_sum = sub.add_parser("summary", help="Print dataset summary from manifest")
    p_sum.add_argument("--path", required=True)
    p_sum.set_defaults(func=_cmd_summary)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "import" and args.output is None:
        source_key = args.source.replace("-", "_")
        sub = "activity" if source_key == "wisdm" else "physiological"
        args.output = str(Path("data") / "processed" / "wellness" / sub / source_key)
    return int(args.func(args))
