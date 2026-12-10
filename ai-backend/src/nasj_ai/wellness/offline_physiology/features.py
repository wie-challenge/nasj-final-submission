"""The engineered-observation, window and tensor stages of the K06 interface."""

from collections import deque
from dataclasses import dataclass
from typing import Annotated, Literal, Self

import numpy as np
import numpy.typing as npt
from pydantic import ConfigDict, Field, model_validator

from nasj_ai.schemas.common import StrictModel

WINDOW = 100
HISTORY = 90
HORIZON = 10
STRIDE = 5
CHANNELS = 40
FEATURES = ("hr_bpm", "eda_us", "motion_energy_g", "acc_magnitude_g")
UNITS = ("bpm", "microsiemens", "g", "g")
MAX_OBSERVATIONS = 4096
MAX_INPUT_BYTES = 2 * 1024 * 1024
FloatArray = npt.NDArray[np.float32]
BoolArray = npt.NDArray[np.bool_]
RelativeSecond = Annotated[int, Field(ge=0, le=2**31 - 1)]
Label = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")]


class Contract(StrictModel):
    model_config = ConfigDict(strict=True)


class Observation(Contract):
    """One already engineered and timestamp-aligned row. Null means missing."""

    participant_key: Label
    session_key: Label
    timestamp_s: RelativeSecond
    hr_bpm: float | None
    eda_us: float | None
    motion_energy_g: float | None
    acc_magnitude_g: float | None
    acc_valid: bool
    multivariate_valid: bool | None = None

    def values(self) -> tuple[float | None, ...]:
        return self.hr_bpm, self.eda_us, self.motion_energy_g, self.acc_magnitude_g


class ObservationBatch(Contract):
    schema_version: Literal["nasj.kumo-engineered-physiology/1"]
    sampling_hz: Literal[1]
    feature_order: tuple[
        Literal["hr_bpm"], Literal["eda_us"], Literal["motion_energy_g"], Literal["acc_magnitude_g"]
    ]
    units: tuple[Literal["bpm"], Literal["microsiemens"], Literal["g"], Literal["g"]]
    provenance: Literal["synthetic_fixture", "engineered_research"]
    time_axis: Literal["aligned_session_relative_seconds"]
    calibration: Literal["calibrated_eda", "synthetic_calibrated_eda"]
    profile: Literal["historical_base", "external_natural"]
    observations: Annotated[tuple[Observation, ...], Field(max_length=MAX_OBSERVATIONS)]

    @model_validator(mode="after")
    def check_provenance(self) -> Self:
        if (self.provenance == "synthetic_fixture") != (
            self.calibration == "synthetic_calibrated_eda"
        ):
            raise ValueError("Calibration declaration conflicts with input provenance")
        if self.profile == "external_natural" and any(
            item.multivariate_valid is None for item in self.observations
        ):
            raise ValueError("Natural profile requires archived multivariate validity metadata")
        return self


def parse_observations(raw: bytes) -> ObservationBatch:
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("Input byte limit exceeded")
    return ObservationBatch.model_validate_json(raw)


@dataclass(frozen=True, slots=True)
class ValidatedWindow:
    """One causal scoring window. Constructed only after the archived quality gate."""

    endpoint_s: int
    rows: tuple[tuple[float, ...], ...]
    eda_flatline_diagnostic: bool
    provenance: Literal["synthetic_fixture", "engineered_research"]
    scope: tuple[str, str]


@dataclass(frozen=True, slots=True)
class UnavailableWindow:
    status: Literal["REJECTED_INPUT", "INSUFFICIENT_DATA"]
    endpoint_s: int | None
    reasons: tuple[str, ...]
    eda_flatline_diagnostic: bool = False
    scope: tuple[str, str] | None = None
    missing_channels: tuple[str, ...] = ()


def _quality(
    rows: tuple[Observation, ...], batch: ObservationBatch
) -> ValidatedWindow | UnavailableWindow:
    # This is the archived scoring gate, after schema and cadence validation.
    with np.errstate(over="ignore", invalid="ignore"):
        values = np.asarray([row.values() for row in rows], dtype=np.float32)
    reason = []
    if not np.isfinite(values).all():
        reason.append("nonfinite")
    if (values[:, 0] <= 0).any():
        reason.append("nonpositive_hr")
    if (values[:, 1] <= 0).any():
        reason.append("nonpositive_eda")
    if not all(row.acc_valid for row in rows):
        reason.append("invalid_motion")
    if batch.profile == "external_natural":
        if not all(row.multivariate_valid for row in rows):
            reason.append("multivariate_invalid")
        elif reason:
            reason.append("natural_quality_inconsistent")
    tail = values[-HORIZON:, 1]
    flatline = bool(np.isfinite(tail).all() and (tail == tail[0]).all())
    scope = rows[-1].participant_key, rows[-1].session_key
    if reason:
        missing = tuple(
            name
            for index, name in enumerate(FEATURES)
            if any(row.values()[index] is None for row in rows)
        )
        return UnavailableWindow(
            "REJECTED_INPUT", rows[-1].timestamp_s, tuple(reason), flatline, scope, missing
        )
    return ValidatedWindow(
        rows[-1].timestamp_s,
        tuple(tuple(v) for v in values.tolist()),
        flatline,
        batch.provenance,
        scope,
    )


def windows(batch: ObservationBatch) -> tuple[ValidatedWindow | UnavailableWindow, ...]:
    """Emit windows on the session grid starting at index 99. Gaps never bridge windows."""
    output: list[ValidatedWindow | UnavailableWindow] = []
    seen = set()
    scope: tuple[str, str] | None = None
    origin = last = expected_results = 0
    recent: deque[Observation] = deque(maxlen=WINDOW)
    for row in batch.observations:
        key = row.participant_key, row.session_key
        if key != scope:
            if key in seen:
                raise ValueError("Noncontiguous participant/session block")
            if scope is not None and len(output) == expected_results:
                output.append(
                    UnavailableWindow(
                        "INSUFFICIENT_DATA", None, ("no_complete_window",), scope=scope
                    )
                )
            expected_results = len(output)
            seen.add(key)
            scope = key
            origin = row.timestamp_s
            recent.clear()
        elif row.timestamp_s <= last:
            raise ValueError("Duplicate or out-of-order timestamp")
        elif row.timestamp_s != last + 1:
            recent.clear()
        last = row.timestamp_s
        recent.append(row)
        offset = last - origin
        if offset < WINDOW - 1 or (offset - (WINDOW - 1)) % STRIDE:
            continue
        output.append(
            _quality(tuple(recent), batch)
            if len(recent) == WINDOW
            else UnavailableWindow("INSUFFICIENT_DATA", last, ("sampling_gap",), scope=scope)
        )
    if scope is not None and len(output) == expected_results:
        output.append(
            UnavailableWindow("INSUFFICIENT_DATA", None, ("no_complete_window",), scope=scope)
        )
    return tuple(output) or (UnavailableWindow("INSUFFICIENT_DATA", None, ("no_complete_window",)),)


Sha = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Finite = Annotated[float, Field(allow_inf_nan=False)]


class RuntimeIdentity(Contract):
    checkpoint_sha256: Sha
    adapter_sha256: Sha
    reconstruction_policy_sha256: Sha
    thresholds_sha256: Sha
    config_sha256: Sha


class FrozenPreprocessing(Contract):
    identity: RuntimeIdentity
    minimum: Annotated[tuple[Finite, ...], Field(min_length=CHANNELS, max_length=CHANNELS)]
    maximum: Annotated[tuple[Finite, ...], Field(min_length=CHANNELS, max_length=CHANNELS)]
    scale_factor: Finite
    threshold: Annotated[Finite, Field(gt=0)]

    @model_validator(mode="after")
    def check_train_extrema(self) -> Self:
        if self.scale_factor != 1.0:
            raise ValueError("Unexpected scaling factor")
        pairs = zip(self.minimum[:4], self.maximum[:4], strict=True)
        if any(maximum <= minimum for minimum, maximum in pairs) or any(
            (*self.minimum[4:], *self.maximum[4:])
        ):
            raise ValueError("Incompatible archived scaler ranges or padding")
        return self


@dataclass(frozen=True, slots=True)
class PreparedWindow:
    endpoint_s: int
    provenance: Literal["synthetic_fixture", "engineered_research"]
    eda_flatline_diagnostic: bool
    conditioning: FloatArray
    observed: BoolArray
    conditional: BoolArray
    target: BoolArray
    mean: np.float32
    std: np.float32
    # The worker never receives the actual targets. Retain only the two score values locally.
    latest_targets: FloatArray
    scope: tuple[str, str]


def masks() -> tuple[BoolArray, BoolArray, BoolArray]:
    observed = np.zeros((CHANNELS, WINDOW), dtype=np.bool_)
    observed[:4, :] = True
    conditional = observed.copy()
    conditional[:2, HISTORY:] = False
    return observed, conditional, observed & ~conditional


def scale_window(window: ValidatedWindow, frozen: FrozenPreprocessing) -> FloatArray:
    """Apply the frozen float32 adapter to the four validated features."""
    values = np.asarray(window.rows, dtype=np.float32)
    if values.shape != (WINDOW, 4) or not np.isfinite(values).all():
        raise ValueError("Invalid validated window representation")
    padded = np.zeros((WINDOW, CHANNELS), dtype=np.float32)
    padded[:, :4] = values
    lower = np.asarray(frozen.minimum, dtype=np.float32)
    span = np.asarray(frozen.maximum, dtype=np.float32) - lower
    with np.errstate(over="ignore", invalid="ignore"):
        scaled = np.nan_to_num(
            (padded - lower) / np.where(span == 0, np.float32(1), span),
            nan=0.0,
            posinf=1.0,
            neginf=0.0,
        ).astype(np.float32, copy=False)
        scaled *= np.float32(frozen.scale_factor)
    return scaled


def prepare(window: ValidatedWindow, frozen: FrozenPreprocessing) -> PreparedWindow:
    """Apply archived Kumo conditioning-only normalization after shared scaling."""
    scaled = scale_window(window, frozen).T
    with np.errstate(over="ignore", invalid="ignore"):
        observed, conditional, target = masks()
        known = np.where(conditional, scaled, np.float32(0))
        count = np.float32(conditional.sum())
        mean = np.float32(known.sum(dtype=np.float32) / count)
        centered = np.where(conditional, known - mean, np.float32(0))
        variance = (centered**2).sum(dtype=np.float32) / (count - np.float32(1))
        std = np.float32(np.sqrt(variance) + np.float32(1e-5))
        normalized = np.clip((known - mean) / std, -10.0, 10.0)
        conditioning = np.where(conditional, normalized, np.float32(0))
    if not np.isfinite(mean) or not np.isfinite(std) or not np.isfinite(conditioning).all():
        raise ValueError("Non-finite conditioning")
    latest = np.array(scaled[:2, -1], dtype=np.float32, copy=True)
    for item in (conditioning, observed, conditional, target, latest):
        item.setflags(write=False)
    return PreparedWindow(
        window.endpoint_s,
        window.provenance,
        window.eda_flatline_diagnostic,
        conditioning,
        observed,
        conditional,
        target,
        mean,
        std,
        latest,
        window.scope,
    )
