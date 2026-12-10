from pathlib import Path

import pytest

from nasj_ai.wellness.datasets.adapters.wisdm import (
    RAD_TO_DEG,
    STANDARD_GRAVITY_MS2,
    import_wisdm,
    inspect_wisdm,
    parse_wisdm_sensor_file,
)
from nasj_ai.wellness.datasets.config import SourceConfig, WisdmPipelineConfig, WisdmSplitConfig
from nasj_ai.wellness.datasets.storage import read_parquet, verify_release
from nasj_ai.wellness.datasets.validation import validate_activity_release


def _write_wisdm_fixture(base_dir: Path) -> Path:
    watch_dir = base_dir / "wisdm-dataset" / "raw" / "watch"
    (watch_dir / "accel").mkdir(parents=True, exist_ok=True)
    (watch_dir / "gyro").mkdir(parents=True, exist_ok=True)

    # 3 participants, 5 seconds (101 samples at 20 Hz = 50,000,000 ns step) per activity
    activities = ["A", "D", "F", "B"]
    for pid in ("1600", "1601", "1602"):
        accel_lines: list[str] = []
        gyro_lines: list[str] = []
        base_ns = 1_000_000_000_000
        for act_idx, act in enumerate(activities):
            t0 = base_ns + act_idx * 10_000_000_000
            for i in range(101):
                ts = t0 + i * 50_000_000
                accel_lines.append(f"{pid},{act},{ts},0.0,0.0,{STANDARD_GRAVITY_MS2};")
                gyro_lines.append(f"{pid},{act},{ts},0.1,0.0,-0.1;")
        # Inject one malformed line and one duplicate timestamp in 1600
        if pid == "1600":
            accel_lines.append("1600,A,bad_ts,0,0,9.8;")
            accel_lines.append(accel_lines[0])
        (watch_dir / "accel" / f"data_{pid}_accel_watch.txt").write_text(
            "\n".join(accel_lines) + "\n", encoding="utf-8"
        )
        (watch_dir / "gyro" / f"data_{pid}_gyro_watch.txt").write_text(
            "\n".join(gyro_lines) + "\n", encoding="utf-8"
        )
    return base_dir


def _fixture_configs() -> tuple[SourceConfig, WisdmPipelineConfig]:
    source = SourceConfig(
        dataset_name="wisdm",
        original_source_id="uci_507_wisdm",
        official_url="https://archive.ics.uci.edu/dataset/507/wisdm",
        download_url="https://archive.ics.uci.edu/static/public/507/wisdm.zip",
        dataset_release="2019",
        license="CC BY 4.0",
        attribution="WISDM",
        archive_filename="wisdm.zip",
        original_units={"acceleration": "m/s^2", "angular_velocity": "rad/s", "timestamp": "ns"},
        normalized_units={"acceleration": "g", "angular_velocity": "deg/s", "timestamp": "ms"},
        activity_key={"A": "walking", "B": "jogging", "D": "sitting", "F": "typing"},
    )
    pipeline = WisdmPipelineConfig(
        splits=WisdmSplitConfig(train=1, validation=1, test=1),
        label_mapping={
            "A": "walking",
            "B": "other",
            "D": "stationary_proxy",
            "F": "manual_work_proxy",
        },
        known_limitations=["Synthetic fixture for unit testing."],
    )
    return source, pipeline


def test_parse_wisdm_handles_malformed_and_duplicates(tmp_path: Path) -> None:
    ext = _write_wisdm_fixture(tmp_path / "extracted")
    af = ext / "wisdm-dataset" / "raw" / "watch" / "accel" / "data_1600_accel_watch.txt"
    segs, stats = parse_wisdm_sensor_file(af)
    assert stats.malformed_lines == 1
    assert stats.reordered_timestamps == 1
    assert set(segs.keys()) == {"A", "D", "F", "B"}
    summary = inspect_wisdm(ext)
    assert summary["unique_participants"] == 3
    assert summary["accel_malformed"] == 1


def test_import_wisdm_roundtrip_units_splits_and_integrity(tmp_path: Path) -> None:
    ext = _write_wisdm_fixture(tmp_path / "extracted")
    archive = tmp_path / "wisdm.zip"
    archive.write_bytes(b"fixture-archive")
    source, pipeline = _fixture_configs()
    out_dir = tmp_path / "processed" / "wisdm"

    manifest = import_wisdm(
        extracted_dir=ext,
        archive_path=archive,
        source_cfg=source,
        pipeline_cfg=pipeline,
        output_dir=out_dir,
        version="v0.1.0",
        seed=42,
    )
    assert manifest.data_origin == "public_research"
    assert set(manifest.splits.keys()) == {"train", "validation", "test"}

    release_dir = out_dir / "v0.1.0"
    verified = validate_activity_release(release_dir)
    assert verified.num_records == manifest.num_records

    # Check unit conversion and window length (2s @ 20Hz = 40 samples)
    train_tbl = read_parquet(release_dir / "train.parquet")
    az0 = train_tbl["accel_z_g"][0].as_py()
    gx0 = train_tbl["gyro_x_dps"][0].as_py()
    assert len(az0) == 40
    assert abs(az0[0] - 1.0) < 1e-6
    assert abs(gx0[0] - 0.1 * RAD_TO_DEG) < 1e-5

    # Prevent accidental overwrite
    with pytest.raises(FileExistsError):
        import_wisdm(
            extracted_dir=ext,
            archive_path=archive,
            source_cfg=source,
            pipeline_cfg=pipeline,
            output_dir=out_dir,
            version="v0.1.0",
            seed=42,
        )

    # Detect corrupted parquet file
    (release_dir / "test.parquet").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        verify_release(release_dir)
