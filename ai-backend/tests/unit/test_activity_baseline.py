from pathlib import Path

import numpy as np
import pytest

from nasj_ai.wellness.tinyml.baseline import (
    ImprovedMotionDetectorBaseline,
    MajorityClassBaseline,
    SimulatorMotionRuleBaseline,
)
from nasj_ai.wellness.tinyml.config import CandidateMotionThreshold
from nasj_ai.wellness.tinyml.data import load_activity_split


def test_majority_class_baseline() -> None:
    clf = MajorityClassBaseline()
    assert clf.fit(["other", "walking", "other", "stationary_proxy"]) == "other"
    assert clf.predict(3) == ["other", "other", "other"]


def test_simulator_motion_rule_reproduction_and_unknown_handling() -> None:
    windows = np.zeros((3, 40, 6), dtype=np.float64)
    # Window 0: stationary [0, 0, 1.0] g
    windows[0, :, 2] = 1.0
    # Window 1: active [0, 0, 1.25] g (matches iot/simulator fixture)
    windows[1, :, 2] = 1.25
    # Window 2: nonfinite -> unknown
    windows[2, :, 2] = 1.0
    windows[2, 10, 0] = np.nan

    rule = SimulatorMotionRuleBaseline(motion_deviation_g=0.1, active_fraction_threshold=0.2)
    assert rule.predict(windows) == ["low_motion", "active_motion", "unknown"]

    mask = np.array([True, False, True])
    assert rule.predict(windows, valid_mask=mask) == ["low_motion", "unknown", "unknown"]


def test_improved_motion_detector_detects_gyro_craft_motion() -> None:
    windows = np.zeros((2, 40, 6), dtype=np.float64)
    windows[0, :, 2] = 1.0  # pure rest
    windows[1, :, 2] = 1.0 + 0.03 * np.sin(np.linspace(0, 6, 40))  # low accel dev
    windows[1, :, 3] = 25.0  # wrist rotation

    cand = CandidateMotionThreshold(
        name="test_cand",
        accel_dev_g=0.08,
        min_active_fraction=0.2,
        min_gyro_mag_dps=15.0,
        min_accel_std_g=0.015,
    )
    det = ImprovedMotionDetectorBaseline(cand)
    assert det.predict(windows) == ["low_motion", "active_motion"]


def test_load_activity_split_blocks_test_by_default(tmp_path: Path) -> None:
    with pytest.raises(PermissionError, match="held-out 'test' split is blocked"):
        load_activity_split(tmp_path, "test")
