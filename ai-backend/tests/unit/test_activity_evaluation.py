from pathlib import Path

import pytest

from nasj_ai.wellness.datasets.adapters.wisdm import STANDARD_GRAVITY_MS2, import_wisdm
from nasj_ai.wellness.datasets.config import SourceConfig, WisdmPipelineConfig, WisdmSplitConfig
from nasj_ai.wellness.tinyml.config import ActivityBaselineConfig, CandidateMotionThreshold
from nasj_ai.wellness.tinyml.evaluation import (
    compute_multiclass_metrics,
    evaluate_motion_detector,
)
from nasj_ai.wellness.tinyml.experiment import run_activity_baselines


def test_multiclass_and_motion_evaluation_metrics() -> None:
    y_true = ["walking", "manual_work_proxy", "stationary_proxy", "other"]
    y_pred = ["other", "other", "other", "other"]
    mc = compute_multiclass_metrics(y_true, y_pred)
    assert mc["accuracy"] == 0.25
    assert mc["balanced_accuracy"] == 0.25
    assert len(mc["confusion_matrix"]) == 4

    m_pred = ["active_motion", "low_motion", "low_motion", "active_motion"]
    pids = ["p1", "p1", "p1", "p1"]
    mot = evaluate_motion_detector(y_true, m_pred, pids)
    assert mot["active_motion_recall"] == 0.5
    assert mot["low_motion_recall"] == 1.0
    assert mot["manual_work_low_motion_failure_rate"] == 1.0
    assert mot["other_class_breakdown"]["active_motion"] == 1.0


def test_offline_baseline_experiment_with_synthetic_wisdm_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    ext = tmp_path / "extracted"
    watch_dir = ext / "wisdm-dataset" / "raw" / "watch"
    (watch_dir / "accel").mkdir(parents=True, exist_ok=True)
    (watch_dir / "gyro").mkdir(parents=True, exist_ok=True)

    for pid in ("1600", "1601", "1602"):
        a_lines, g_lines = [], []
        base_ns = 1_000_000_000_000
        for act_idx, (act, az, gx) in enumerate(
            [("A", 12.0, 1.0), ("D", STANDARD_GRAVITY_MS2, 0.0), ("F", 10.2, 0.5), ("B", 14.0, 1.5)]
        ):
            t0 = base_ns + act_idx * 10_000_000_000
            for i in range(60):
                ts = t0 + i * 50_000_000
                a_lines.append(f"{pid},{act},{ts},0.0,0.0,{az};")
                g_lines.append(f"{pid},{act},{ts},{gx},0.0,0.0;")
        (watch_dir / "accel" / f"data_{pid}_accel_watch.txt").write_text(
            "\n".join(a_lines) + "\n", encoding="utf-8"
        )
        (watch_dir / "gyro" / f"data_{pid}_gyro_watch.txt").write_text(
            "\n".join(g_lines) + "\n", encoding="utf-8"
        )

    archive = tmp_path / "wisdm.zip"
    archive.write_bytes(b"fixture")
    src = SourceConfig(
        dataset_name="wisdm",
        original_source_id="uci_507",
        official_url="https://archive.ics.uci.edu/dataset/507/wisdm",
        download_url="https://archive.ics.uci.edu/static/public/507/wisdm.zip",
        dataset_release="2019",
        license="CC BY 4.0",
        attribution="WISDM",
        archive_filename="wisdm.zip",
        original_units={"acceleration": "m/s^2"},
        normalized_units={"acceleration": "g"},
        activity_key={"A": "walking", "B": "jogging", "D": "sitting", "F": "typing"},
    )
    pipe = WisdmPipelineConfig(
        splits=WisdmSplitConfig(train=1, validation=1, test=1),
        label_mapping={
            "A": "walking",
            "B": "other",
            "D": "stationary_proxy",
            "F": "manual_work_proxy",
        },
        known_limitations=["Offline fixture."],
    )
    out_dir = tmp_path / "processed"
    import_wisdm(
        extracted_dir=ext,
        archive_path=archive,
        source_cfg=src,
        pipeline_cfg=pipe,
        output_dir=out_dir,
        version="v0.1.0",
        seed=42,
    )

    cfg = ActivityBaselineConfig(
        tracking_uri=(tmp_path / "mlruns").as_uri(),
        candidate_thresholds=[
            CandidateMotionThreshold(
                name="c1",
                accel_dev_g=0.08,
                min_active_fraction=0.15,
                min_gyro_mag_dps=10.0,
                min_accel_std_g=0.0,
            )
        ],
    )
    res = run_activity_baselines(cfg=cfg, dataset_dir=out_dir / "v0.1.0")
    assert set(res["runs"].keys()) == {
        "baseline_a_majority",
        "baseline_b_simulator",
        "baseline_c_improved",
    }
