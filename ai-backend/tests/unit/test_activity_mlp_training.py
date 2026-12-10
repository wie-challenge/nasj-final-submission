from pathlib import Path

import pytest

from nasj_ai.wellness.datasets.adapters.wisdm import STANDARD_GRAVITY_MS2, import_wisdm
from nasj_ai.wellness.datasets.config import SourceConfig, WisdmPipelineConfig, WisdmSplitConfig
from nasj_ai.wellness.tinyml.mlp import MLPCandidateConfig, MLPTrainingConfig
from nasj_ai.wellness.tinyml.mlp_training import run_mlp_training_suite


def test_offline_mlp_training_suite_and_mlflow_logging(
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

    cfg = MLPTrainingConfig(
        tracking_uri=(tmp_path / "mlruns").as_uri(),
        sensitivity_seeds=[7],
        artifact_output_dir=str(tmp_path / "models_mlp"),
        artifact_version="v0.1.0",
        confidence_thresholds=[0.4, 0.7],
        compact_max_params=3500,
        candidates=[
            MLPCandidateConfig(
                run_name="mlp-unit-a",
                hidden_layer_sizes=[16],
                batch_size=16,
                max_iter=20,
                use_sample_weight=True,
                include_temporal_features=True,
            ),
            MLPCandidateConfig(
                run_name="mlp-unit-b",
                hidden_layer_sizes=[16, 8],
                batch_size=16,
                max_iter=20,
                use_sample_weight=False,
                include_temporal_features=False,
            ),
        ],
    )
    res = run_mlp_training_suite(cfg=cfg, dataset_dir=out_dir / "v0.1.0")
    assert len(res["candidates"]) == 2
    assert Path(res["packaged_artifacts"]["best_overall"]).exists()
    assert Path(res["packaged_artifacts"]["best_compact"]).exists()
