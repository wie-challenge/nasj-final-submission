import pickle
from pathlib import Path

import numpy as np
import pytest

from nasj_ai.wellness.datasets.adapters.ppg_dalia import (
    PPG_DALIA_OPERATIONAL_SCHEMA,
    PpgDaliaPipelineConfig,
    PpgDaliaSplitConfig,
    import_ppg_dalia,
    inspect_ppg_dalia,
    safe_load_ppg_dalia_pkl,
)
from nasj_ai.wellness.datasets.config import SourceConfig
from nasj_ai.wellness.datasets.storage import read_parquet


def _write_ppg_dalia_fixture(base_dir: Path) -> Path:
    root = base_dir / "PPG_FieldStudy"
    duration_s = 30
    t_bvp = np.arange(duration_s * 64) / 64.0
    bvp = np.sin(2.0 * np.pi * 1.2 * t_bvp)  # ~72 BPM

    for idx in (1, 2, 3):
        s_dir = root / f"S{idx}"
        s_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "signal": {
                "wrist": {
                    "BVP": bvp.reshape(-1, 1),
                    "ACC": np.tile([0.0, 0.0, 1.0], (duration_s * 32, 1)),
                    "EDA": np.full((duration_s * 4, 1), 1.5),
                    "TEMP": np.full((duration_s * 4, 1), 32.0),
                },
                "chest": {
                    "ECG": np.zeros((duration_s * 700, 1)),
                },
            },
            "label": np.full(duration_s // 2, 72.0),
            "activity": np.ones(duration_s * 4, dtype=np.int32),
        }
        (s_dir / f"S{idx}.pkl").write_bytes(pickle.dumps(payload))
    return base_dir


def test_restricted_unpickler_blocks_arbitrary_globals(tmp_path: Path) -> None:
    class Exploit:
        def __reduce__(self) -> tuple[object, tuple[str]]:
            import os

            return (os.system, ("echo blocked",))

    bad_pkl = tmp_path / "bad.pkl"
    bad_pkl.write_bytes(pickle.dumps(Exploit()))
    with pytest.raises(pickle.UnpicklingError, match="Blocked unsafe pickle global"):
        safe_load_ppg_dalia_pkl(bad_pkl)


def test_import_ppg_dalia_fixture_and_feature_separation(tmp_path: Path) -> None:
    ext = _write_ppg_dalia_fixture(tmp_path / "extracted")
    summary = inspect_ppg_dalia(ext)
    assert summary["num_participants"] == 3

    archive = tmp_path / "ppg+dalia.zip"
    archive.write_bytes(b"fixture")
    source_cfg = SourceConfig(
        dataset_name="ppg_dalia",
        original_source_id="uci_495_ppg_dalia",
        official_url="https://archive.ics.uci.edu/dataset/495/ppg%20dalia",
        download_url="https://archive.ics.uci.edu/static/public/495/ppg+dalia.zip",
        dataset_release="2019",
        license="CC BY 4.0",
        attribution="PPG-DaLiA",
        archive_filename="ppg+dalia.zip",
        original_units={"wrist_bvp": "arbitrary_e4_bvp", "wrist_acc": "1/64_g"},
        normalized_units={"heart_rate_est_bpm": "bpm", "motion_energy": "g_rms_deviation"},
    )
    pipe_cfg = PpgDaliaPipelineConfig(
        splits=PpgDaliaSplitConfig(reference=1, calibration=1, evaluation=1),
        injection_types=["sudden_change", "flatline", "missing_interval"],
        known_limitations=["Offline fixture for unit testing."],
    )
    out_dir = tmp_path / "processed" / "ppg_dalia"
    manifest = import_ppg_dalia(
        extracted_dir=ext,
        archive_path=archive,
        source_cfg=source_cfg,
        pipeline_cfg=pipe_cfg,
        output_dir=out_dir,
        version="v0.1.0",
        seed=42,
    )
    assert manifest.data_origin == "public_research"

    release_dir = out_dir / "v0.1.0"
    eval_tbl = read_parquet(release_dir / "evaluation.parquet")
    ann_tbl = read_parquet(release_dir / "evaluation_annotations.parquet")
    assert tuple(eval_tbl.column_names) == tuple(PPG_DALIA_OPERATIONAL_SCHEMA.names)
    assert "reference_hr_bpm" not in eval_tbl.column_names
    assert "anomaly_label" not in eval_tbl.column_names
    assert "reference_hr_bpm" in ann_tbl.column_names
    assert "anomaly_label" in ann_tbl.column_names

    # Ensure original and derived sequences in evaluation belong to the same participant
    eval_pids = set(eval_tbl["participant_id"].to_pylist())
    ref_pids = set(read_parquet(release_dir / "reference.parquet")["participant_id"].to_pylist())
    cal_pids = set(read_parquet(release_dir / "calibration.parquet")["participant_id"].to_pylist())
    assert eval_pids.isdisjoint(ref_pids)
    assert eval_pids.isdisjoint(cal_pids)
    assert ref_pids.isdisjoint(cal_pids)

    # Verify ACC is already in g (resting [0, 0, 1.0] -> motion_energy ~ 0.0)
    ref_tbl = read_parquet(release_dir / "reference.parquet")
    assert max(ref_tbl["motion_energy"].to_pylist()) < 1e-6

    # Verify metadata tampering is detected by verify_release
    from nasj_ai.wellness.datasets.storage import verify_release

    (release_dir / "quality_report.json").write_text('{"tampered": true}', encoding="utf-8")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        verify_release(release_dir)
