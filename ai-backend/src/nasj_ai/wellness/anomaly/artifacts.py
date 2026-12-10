"""Immutable research artifact packaging for Phase 4A statistical anomaly baselines."""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nasj_ai.mlops.lineage import DatasetLineageRecord
from nasj_ai.wellness.anomaly.preprocessing import ReferenceNormalizationParams
from nasj_ai.wellness.datasets.storage import publish_release, sha256_file, write_json


def package_statistical_baseline(
    *,
    output_dir: Path,
    version: str,
    selected_detector_name: str,
    detector_config: dict[str, Any],
    norm_params: ReferenceNormalizationParams,
    calibration_report: dict[str, Any],
    comparison_report: dict[str, Any],
    benchmark_report: dict[str, Any],
    evaluation_protocol: dict[str, Any],
    lineage: DatasetLineageRecord,
    mlflow_run_ids: dict[str, str],
) -> Path:
    """Atomically package immutable Phase 4A statistical baseline release."""
    release_dir = output_dir / version
    if release_dir.exists():
        raise FileExistsError(f"Anomaly baseline release already exists: {release_dir}")

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f".staging_{version}_") as tmp:
        staging = Path(tmp)
        write_json(detector_config, staging / "detector_config.json")
        write_json(
            {
                "schema_version": "1.0.0",
                "approved_features": norm_params.feature_names,
                "units": {"motion_energy": "g_rms_deviation", "eda_us": "uS"},
                "sampling_frequency_hz": 1.0,
            },
            staging / "feature_schema.json",
        )
        write_json(norm_params.model_dump(mode="json"), staging / "normalization_parameters.json")
        write_json(calibration_report, staging / "calibration_report.json")
        write_json(comparison_report, staging / "comparison_report.json")
        write_json(benchmark_report, staging / "benchmark_report.json")
        write_json(evaluation_protocol, staging / "evaluation_protocol.json")

        card = (
            f"# NASJ Wellness Statistical Anomaly Baseline ({version})\n\n"
            f"- **Selected Baseline**: `{selected_detector_name}`\n"
            f"- **Dataset**: `{lineage.dataset_identity}`\n"
            f"- **Approved Features**: `{', '.join(norm_params.feature_names)}`\n"
            f"- **Approval Status**: `research_only_unapproved` (not for production/medical use)\n"
            "- **Limitations**: Thresholds and deviations are research parameters on PPG-DaLiA; "
            "flags on unmodified recordings are background flags, "
            "not medical diagnoses or stress/fatigue.\n"
        )
        (staging / "model_card.md").write_text(card, encoding="utf-8")

        files = [
            "detector_config.json",
            "feature_schema.json",
            "normalization_parameters.json",
            "calibration_report.json",
            "comparison_report.json",
            "benchmark_report.json",
            "evaluation_protocol.json",
            "model_card.md",
        ]
        checksums = {fname: sha256_file(staging / fname) for fname in files}
        manifest = {
            "artifact_name": "nasj-wellness-statistical-anomaly-baseline",
            "artifact_version": version,
            "created_at": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
            "approval_status": "research_only_unapproved",
            "selected_detector": selected_detector_name,
            "dataset_lineage": lineage.model_dump(mode="json"),
            "mlflow_run_ids": mlflow_run_ids,
            "file_checksums": checksums,
            "known_limitations": [
                "PPG-DaLiA Empatica E4 EDA (uS) is not equivalent to uncalibrated bracelet GSR.",
                "Only 3 calibration participants; held-out evaluation split reserved for Phase 4C.",
                "Research-only numerical deviations; not medical or stress/fatigue indicators.",
            ],
        }
        write_json(manifest, staging / "manifest.json")
        publish_release(staging, release_dir)

    return release_dir
