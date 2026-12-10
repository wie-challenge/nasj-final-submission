"""The compatibility matrix must keep EDA models off the IMU-only bracelet and fail closed."""

from __future__ import annotations

from dataclasses import replace

from nasj_ai.wellness.compatibility import (
    DEVICES,
    MODELS,
    check_compatibility,
    compatibility_matrix,
    render_markdown,
)

BRACELET = DEVICES["nasj-bracelet-phase6a"]


def test_nothing_is_currently_compatible() -> None:
    assert all(not result.compatible for result in compatibility_matrix())


def test_eda_models_are_blocked_by_missing_channel_not_only_by_status() -> None:
    for model_id in ("statistical-anomaly-v0.1.0", "kumo-anomaly-1.0.1"):
        approved = replace(MODELS[model_id], status="approved")
        result = check_compatibility(
            approved,
            replace(BRACELET, hardware_verified=True),
            allow_unvalidated_derivations=True,
        )
        assert "channel eda_us is not available on nasj-bracelet-phase6a" in result.blockers


def test_kumo_is_never_a_realtime_device_model() -> None:
    result = check_compatibility(MODELS["kumo-anomaly-1.0.1"], BRACELET)
    assert "retrospective model cannot produce real-time device alerts" in result.blockers


def test_activity_mlp_inputs_match_bracelet_once_approved_and_hardware_validated() -> None:
    approved = replace(MODELS["activity-mlp-compact-l2-v1"], status="approved")
    assert check_compatibility(approved, BRACELET).blockers == (
        "device hardware has not been physically validated",
    )
    assert check_compatibility(approved, replace(BRACELET, hardware_verified=True)).compatible


def test_unit_or_rate_mismatch_is_a_blocker() -> None:
    approved = replace(MODELS["activity-mlp-compact-l2-v1"], status="approved")
    slow = replace(
        BRACELET,
        hardware_verified=True,
        channels=tuple(replace(c, sampling_hz=10.0) for c in BRACELET.channels),
    )
    blockers = check_compatibility(approved, slow).blockers
    assert any("10.0 Hz < required 20.0 Hz" in b for b in blockers)


def test_simulator_never_satisfies_physiological_inputs() -> None:
    result = check_compatibility(
        MODELS["statistical-anomaly-v0.1.0"], DEVICES["nasj-wearable-simulator"]
    )
    assert any("eda_us is not available" in b for b in result.blockers)


def test_markdown_matrix_lists_every_pair() -> None:
    table = render_markdown()
    assert table.count("\n") == 2 + len(MODELS) * len(DEVICES)
