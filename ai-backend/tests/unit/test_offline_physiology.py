import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from nasj_ai.mlops.registry_gate import RESEARCH_MODEL_NAMES
from nasj_ai.wellness.compatibility import MODELS
from nasj_ai.wellness.offline_physiology import features as f
from nasj_ai.wellness.offline_physiology import runtime as r


def observation(i: int, **changes: Any) -> f.Observation:
    row = {
        "participant_key": "fixture-person",
        "session_key": "fixture-session",
        "timestamp_s": i,
        "hr_bpm": 70.0,
        "eda_us": 2.0,
        "motion_energy_g": 0.1,
        "acc_magnitude_g": 1.0,
        "acc_valid": True,
        "multivariate_valid": True,
    }
    return f.Observation.model_validate(row | changes)


def batch(rows: tuple[f.Observation, ...], **kwargs: Any) -> f.ObservationBatch:
    data = {
        "schema_version": "nasj.kumo-engineered-physiology/1",
        "sampling_hz": 1,
        "feature_order": f.FEATURES,
        "units": f.UNITS,
        "provenance": "synthetic_fixture",
        "time_axis": "aligned_session_relative_seconds",
        "calibration": "synthetic_calibrated_eda",
        "profile": "historical_base",
        "observations": rows,
    }
    return f.ObservationBatch.model_validate(data | kwargs)


@pytest.fixture
def frozen() -> f.FrozenPreprocessing:
    return f.FrozenPreprocessing(
        identity=f.RuntimeIdentity(
            checkpoint_sha256="a" * 64,
            adapter_sha256="b" * 64,
            reconstruction_policy_sha256="c" * 64,
            thresholds_sha256="d" * 64,
            config_sha256="e" * 64,
        ),
        minimum=(50.0, 1.0, 0.0, 0.5, *((0.0,) * 36)),
        maximum=(100.0, 3.0, 0.2, 1.5, *((0.0,) * 36)),
        scale_factor=1.0,
        threshold=0.125,
    )


def prepared(frozen: f.FrozenPreprocessing) -> f.PreparedWindow:
    window = f.windows(batch(tuple(observation(i) for i in range(100))))[0]
    assert isinstance(window, f.ValidatedWindow)
    return f.prepare(window, frozen)


@pytest.mark.parametrize(
    "change",
    [
        {"units": ("bpm", "ADC", "g", "g")},
        {"units": ("bpm", "microsiemens", "g^2", "g")},
        {"calibration": "uncalibrated"},
        {"calibration": "calibrated_eda"},
        {"schema_version": "nasj.physio/2"},
        {"feature_order": ("eda_us", "hr_bpm", "motion_energy_g", "acc_magnitude_g")},
        {"sampling_hz": 20},
        {"time_axis": "unqualified_absolute_clock"},
    ],
)
def test_rejects_ambiguous_schemas(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        batch((observation(0),), **change)


def test_imu_and_missing_timestamp_are_not_engineered_rows() -> None:
    with pytest.raises(ValidationError):
        f.Observation.model_validate({"acceleration": 1.0, "gyroscope": 20.0})
    data = observation(1).model_dump()
    del data["timestamp_s"]
    with pytest.raises(ValidationError):
        f.Observation.model_validate(data)
    data["timestamp_s"] = 1.5
    with pytest.raises(ValidationError):
        f.Observation.model_validate(data)


@pytest.mark.parametrize(
    ("change", "reason", "missing"),
    [
        ({"hr_bpm": None}, "nonfinite", ("hr_bpm",)),
        ({"eda_us": None}, "nonfinite", ("eda_us",)),
        ({"hr_bpm": float("nan")}, "nonfinite", ()),
        ({"eda_us": float("inf")}, "nonfinite", ()),
        ({"hr_bpm": 0.0}, "nonpositive_hr", ()),
        ({"eda_us": -0.1}, "nonpositive_eda", ()),
        ({"acc_valid": False}, "invalid_motion", ()),
        ({"motion_energy_g": float("inf")}, "nonfinite", ()),
    ],
)
def test_frozen_rejections(change: dict[str, Any], reason: str, missing: tuple[str, ...]) -> None:
    rows = tuple(observation(i, **(change if i == 0 else {})) for i in range(100))
    window = f.windows(batch(rows))[0]
    assert isinstance(window, f.UnavailableWindow)
    assert window.status == "REJECTED_INPUT" and reason in window.reasons
    assert window.missing_channels == missing


def test_historical_flatline_and_external_quality_are_distinct() -> None:
    rows = tuple(observation(i, multivariate_valid=i != 1) for i in range(100))
    base = f.windows(batch(rows))[0]
    assert isinstance(base, f.ValidatedWindow) and base.eda_flatline_diagnostic
    natural = f.windows(batch(rows, profile="external_natural"))[0]
    assert isinstance(natural, f.UnavailableWindow)
    assert natural.reasons == ("multivariate_invalid",)
    with pytest.raises(ValidationError):
        batch((observation(0, multivariate_valid=None),), profile="external_natural")
    inconsistent = (observation(0, hr_bpm=0.0),) + rows[2:] + (observation(100),)
    natural = f.windows(
        batch(
            inconsistent[:1] + tuple(observation(i) for i in range(1, 100)),
            profile="external_natural",
        )
    )[0]
    assert isinstance(natural, f.UnavailableWindow)
    assert natural.reasons == ("nonpositive_hr", "natural_quality_inconsistent")


def test_window_stride_gap_causality_and_boundaries() -> None:
    rows = tuple(observation(i + 10, hr_bpm=70 + i / 10) for i in range(110))
    outputs = f.windows(batch(rows))
    assert [w.endpoint_s for w in outputs] == [109, 114, 119]
    first = outputs[0]
    assert isinstance(first, f.ValidatedWindow)
    assert len(first.rows) == 100
    assert first.rows[0] == tuple(np.asarray(rows[0].values(), dtype=np.float32))
    assert first.rows[-1] == tuple(np.asarray(rows[99].values(), dtype=np.float32))
    changed_future = rows[:100] + (observation(110, hr_bpm=999),) + rows[101:]
    assert f.windows(batch(changed_future))[0] == first
    gapped = f.windows(batch(rows[:50] + rows[51:]))
    assert all(
        isinstance(w, f.UnavailableWindow) and w.reasons == ("sampling_gap",) for w in gapped
    )
    for changes in ({"session_key": "other-session"}, {"participant_key": "other-person"}):
        split = rows[:60] + tuple(observation(i, **changes) for i in range(60, 110))
        results = f.windows(batch(split))
        assert len(results) == 2 and all(isinstance(w, f.UnavailableWindow) for w in results)
    with pytest.raises(ValueError, match="Duplicate"):
        f.windows(batch(rows[:1] + rows))
    with pytest.raises(ValueError, match="out-of-order"):
        f.windows(batch((observation(10), observation(9))))
    with pytest.raises(ValueError, match="Noncontiguous"):
        f.windows(batch((observation(0), observation(0, session_key="other"), observation(1))))


def test_frozen_math_values_and_hidden_target_independence(frozen: f.FrozenPreprocessing) -> None:
    rows = tuple(observation(i) for i in range(100))
    changed = rows[:90] + tuple(observation(i, hr_bpm=110, eda_us=4) for i in range(90, 100))
    w1 = f.windows(batch(rows))[0]
    w2 = f.windows(batch(changed))[0]
    assert isinstance(w1, f.ValidatedWindow) and isinstance(w2, f.ValidatedWindow)
    a, b = f.prepare(w1, frozen), f.prepare(w2, frozen)
    independent = [0.4] * 90 + [0.5] * 290
    mean = sum(independent) / len(independent)
    std = (sum((x - mean) ** 2 for x in independent) / (len(independent) - 1)) ** 0.5 + 1e-5
    assert float(a.mean) == pytest.approx(mean)
    assert float(a.std) == pytest.approx(std)
    assert float(a.conditioning[0, 0]) == pytest.approx((0.4 - mean) / std, abs=2e-6)
    np.testing.assert_array_equal(a.conditioning, b.conditioning)
    assert a.mean == b.mean and a.std == b.std
    np.testing.assert_allclose(b.latest_targets, [1.2, 1.5], rtol=1e-6)
    assert a.observed.sum() == 400 and a.conditional.sum() == 380 and a.target.sum() == 20
    assert not a.observed[4:].any() and not a.conditioning[4:].any()
    assert np.all(a.conditional[2:4]) and a.target[:2, 90:].all()
    assert not a.conditioning[:2, 90:].any()
    request = r.request_for(a, frozen.identity, 42)
    changed_conditioning = [list(row) for row in request.conditioning]
    changed_conditioning[4][0] = 1.0
    invalid_json = json.dumps(
        request.model_dump(mode="json") | {"conditioning": changed_conditioning}
    )
    with pytest.raises(ValidationError, match="hidden target"):
        r.ReconstructionRequest.model_validate_json(invalid_json)


class MockWorker:
    """Synthetic message fixture. It never opens checkpoints or executes model code."""

    def __init__(self, frozen: f.FrozenPreprocessing, window: f.PreparedWindow, mode: str = "ok"):
        self.frozen = frozen
        self.window = window
        self.mode = mode
        self.requests: list[r.ReconstructionRequest] = []

    def exchange(self, payload: bytes, *, timeout_seconds: float, max_response_bytes: int) -> bytes:
        data = json.loads(payload)
        identity = self.frozen.identity.model_dump()
        if self.mode == "timeout":
            subprocess.run(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                timeout=timeout_seconds,
                check=True,
            )
        if self.mode == "worker_failure":
            raise OSError("synthetic failure")
        if data["operation"] == "capabilities":
            r.CapabilitiesRequest.model_validate_json(payload)
            key = {
                "checkpoint": "checkpoint_sha256",
                "adapter": "adapter_sha256",
                "threshold": "thresholds_sha256",
            }.get(self.mode)
            if key:
                identity[key] = "f" * 64
            return json.dumps(
                {
                    "operation": "capabilities",
                    "identity": identity,
                    "protocol_version": "unsupported"
                    if self.mode == "version"
                    else r.PROTOCOL_VERSION,
                    "worker_kind": "offline_kumo" if self.mode == "real" else "synthetic_test",
                    "research_only": True,
                    "samples": 3,
                    "dpm_steps": 20,
                    "window": 100,
                    "channels": 40,
                    "response_units": "condition_normalized_targets",
                }
            ).encode()
        request = r.ReconstructionRequest.model_validate_json(payload)
        self.requests.append(request)
        if self.mode == "oversized_response":
            return b"x" * (max_response_bytes + 1)
        if self.mode == "invalid_response":
            return b"{}"
        trajectories = [
            [
                [(float(v) + delta - float(self.window.mean)) / float(self.window.std)] * 10
                for v in self.window.latest_targets
            ]
            for delta in (0.0, 0.25, 0.5)
        ]
        if self.mode == "nonfinite":
            trajectories[0][0][9] = float("inf")
        return json.dumps(
            {
                "operation": "reconstruct",
                "identity": identity,
                "protocol_version": r.PROTOCOL_VERSION,
                "worker_kind": "synthetic_test",
                "request_id": "f" * 64 if self.mode == "response_mismatch" else request.request_id,
                "response_units": "condition_normalized_targets",
                "trajectories": trajectories,
            }
        ).encode()


def test_synthetic_score_median_threshold_and_missing(frozen: f.FrozenPreprocessing) -> None:
    window = prepared(frozen)
    mock = MockWorker(frozen, window)
    score = r.SyntheticClient(frozen, mock, r.Limits()).run(window, sampling_seed=41)
    assert score.synthetic and score.status == "THRESHOLD_EXCEEDED"
    assert score.hr_residual == pytest.approx(0.25) and score.eda_residual == pytest.approx(0.25)
    assert score.combined_score == pytest.approx(0.25) and score.threshold_exceeded
    assert mock.requests[0].sampling_seed == 41
    assert score.combined_score is not None
    equal = frozen.model_copy(update={"threshold": score.combined_score})
    boundary = r.SyntheticClient(equal, mock, r.Limits()).run(window, sampling_seed=41)
    assert boundary.status == "VALID_RESEARCH_SCORE" and boundary.threshold_exceeded is False
    missing = f.UnavailableWindow(
        "REJECTED_INPUT", 99, ("nonfinite",), missing_channels=("hr_bpm",)
    )
    unavailable = r.SyntheticClient(frozen, mock, r.Limits()).run(missing, sampling_seed=41)
    assert unavailable.status == "REJECTED_INPUT" and unavailable.threshold_exceeded is None
    assert unavailable.missing_channels == ("hr_bpm",)


@pytest.mark.parametrize(
    ("mode", "status", "reason"),
    [
        ("worker_failure", "EXECUTION_FAILURE", "worker_failure"),
        ("checkpoint", "INCOMPATIBLE_RUNTIME", "worker_or_identity_mismatch"),
        ("threshold", "INCOMPATIBLE_RUNTIME", "worker_or_identity_mismatch"),
        ("adapter", "INCOMPATIBLE_RUNTIME", "worker_or_identity_mismatch"),
        ("version", "INCOMPATIBLE_RUNTIME", "invalid_capabilities"),
        ("real", "INCOMPATIBLE_RUNTIME", "worker_or_identity_mismatch"),
        ("invalid_response", "EXECUTION_FAILURE", "invalid_worker_message"),
        ("nonfinite", "EXECUTION_FAILURE", "invalid_worker_message"),
        ("oversized_response", "EXECUTION_FAILURE", "invalid_worker_message"),
        ("response_mismatch", "EXECUTION_FAILURE", "response_identity_mismatch"),
    ],
)
def test_worker_failures_are_not_negative_scores(
    frozen: f.FrozenPreprocessing, mode: str, status: str, reason: str
) -> None:
    window = prepared(frozen)
    result = r.SyntheticClient(frozen, MockWorker(frozen, window, mode), r.Limits()).run(
        window, sampling_seed=27
    )
    assert result.status == status and result.diagnostic == reason
    assert result.combined_score is None and result.threshold_exceeded is None


def test_timeout_and_unavailable(frozen: f.FrozenPreprocessing) -> None:
    window = prepared(frozen)

    class TimeoutMock(MockWorker):
        def exchange(self, payload: bytes, **limits: Any) -> bytes:
            try:
                return super().exchange(payload, **limits)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError from exc

    worker = TimeoutMock(frozen, window, "timeout")
    timeout = r.SyntheticClient(frozen, worker, r.Limits(timeout_seconds=0.03)).run(
        window, sampling_seed=1
    )
    assert timeout.diagnostic == "timeout" and timeout.threshold_exceeded is None
    missing = r.SyntheticClient(frozen, None, r.Limits()).run(window, sampling_seed=1)
    assert missing.status == "RUNTIME_UNAVAILABLE" and missing.threshold_exceeded is None


def test_bounds_concurrency_and_research_only(frozen: f.FrozenPreprocessing) -> None:
    window = prepared(frozen)
    with pytest.raises(ValueError, match="byte limit"):
        f.parse_observations(b" " * (f.MAX_INPUT_BYTES + 1))
    with pytest.raises(ValidationError):
        batch((observation(0),) * (f.MAX_OBSERVATIONS + 1))
    worker = MockWorker(frozen, window)
    tiny = r.SyntheticClient(frozen, worker, r.Limits(max_request_bytes=1024))
    assert tiny.run(window, sampling_seed=9).diagnostic == "request_too_large"
    actual = batch(
        tuple(observation(i) for i in range(100)),
        provenance="engineered_research",
        calibration="calibrated_eda",
    )
    actual_window = f.windows(actual)[0]
    assert isinstance(actual_window, f.ValidatedWindow)
    denied = r.SyntheticClient(frozen, worker, r.Limits()).run(
        f.prepare(actual_window, frozen), sampling_seed=9
    )
    assert denied.diagnostic == "synthetic_inputs_only" and not worker.requests
    entered, resume = Event(), Event()

    class ConcurrentMock(MockWorker):
        def exchange(self, payload: bytes, **limits: Any) -> bytes:
            entered.set()
            assert resume.wait(2)
            return super().exchange(payload, **limits)

    client = r.SyntheticClient(frozen, ConcurrentMock(frozen, window), r.Limits())
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.run, window, sampling_seed=2)
        try:
            assert entered.wait(1)
            assert client.run(window, sampling_seed=2).diagnostic == "concurrency_limit"
        finally:
            resume.set()
        assert pending.result().status == "THRESHOLD_EXCEEDED"
    assert RESEARCH_MODEL_NAMES.isdisjoint(MODELS.keys())
    modules = [Path(f.__file__), Path(r.__file__)]
    assert all("import torch" not in path.read_text() for path in modules)


def test_archived_seed_key() -> None:
    fixture_seed = int(hashlib.sha256(b"test:fixture:109").hexdigest()[:8], 16) % (2**31 - 1)
    assert r.historical_seed("test", "fixture", 109) == fixture_seed
    assert r.historical_seed("validation", "fixture", 109) != fixture_seed
    assert r.historical_seed("external", "fixture", 109) != fixture_seed


def test_worker_rejects_duplicate_json_fields(frozen: f.FrozenPreprocessing) -> None:
    window = prepared(frozen)

    class DuplicateResponse(MockWorker):
        def exchange(self, payload: bytes, **limits: Any) -> bytes:
            raw = super().exchange(payload, **limits)
            if json.loads(payload)["operation"] == "reconstruct":
                return raw.replace(b'{"operation":', b'{"operation":"reconstruct","operation":', 1)
            return raw

    result = r.SyntheticClient(frozen, DuplicateResponse(frozen, window), r.Limits()).run(
        window, sampling_seed=7
    )
    assert result.status == "EXECUTION_FAILURE"
    assert result.threshold_exceeded is None
