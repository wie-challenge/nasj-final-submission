"""Synthetic-only K06 worker protocol and host-side scoring."""

import hashlib
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Annotated, Literal, Protocol, Self

import numpy as np
from pydantic import Field, model_validator

from nasj_ai.research.archive import parse_json

from .features import (
    CHANNELS,
    HORIZON,
    WINDOW,
    Contract,
    Finite,
    FrozenPreprocessing,
    PreparedWindow,
    RuntimeIdentity,
    Sha,
    UnavailableWindow,
    masks,
)

PROTOCOL_VERSION: Literal["nasj.kumo-offline-worker/1"] = "nasj.kumo-offline-worker/1"
SAMPLES: Literal[3] = 3
DPM_STEPS: Literal[20] = 20
SEED_MODULUS = 2**31 - 1
Seed = Annotated[int, Field(ge=0, lt=SEED_MODULUS)]
FloatRow = Annotated[tuple[Finite, ...], Field(min_length=WINDOW, max_length=WINDOW)]
MaskRow = Annotated[tuple[bool, ...], Field(min_length=WINDOW, max_length=WINDOW)]
Mask = Annotated[tuple[MaskRow, ...], Field(min_length=CHANNELS, max_length=CHANNELS)]
TargetRow = Annotated[tuple[Finite, ...], Field(min_length=HORIZON, max_length=HORIZON)]
Sample = tuple[TargetRow, TargetRow]


def historical_seed(
    partition: Literal["validation", "test", "external"],
    source_key: str,
    endpoint_s: int,
) -> int:
    """Reproduce the archived seed keys; paired cases use the same source key and endpoint."""
    if not source_key or len(source_key) > 128 or not 0 <= endpoint_s < 2**31:
        raise ValueError("Invalid historical seed identity")
    prefix = "physionet-external-v1:38001" if partition == "external" else partition
    payload = f"{prefix}:{source_key}:{endpoint_s}".encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:4], "big") % SEED_MODULUS


class CapabilitiesRequest(Contract):
    operation: Literal["capabilities"] = "capabilities"
    protocol_version: Literal["nasj.kumo-offline-worker/1"] = PROTOCOL_VERSION


class Capabilities(Contract):
    operation: Literal["capabilities"]
    protocol_version: Literal["nasj.kumo-offline-worker/1"]
    worker_kind: Literal["synthetic_test", "offline_kumo"]
    research_only: Literal[True]
    identity: RuntimeIdentity
    samples: Literal[3]
    dpm_steps: Literal[20]
    window: Literal[100]
    channels: Literal[40]
    response_units: Literal["condition_normalized_targets"]


class ReconstructionRequest(Contract):
    operation: Literal["reconstruct"] = "reconstruct"
    protocol_version: Literal["nasj.kumo-offline-worker/1"] = PROTOCOL_VERSION
    worker_kind: Literal["synthetic_test"] = "synthetic_test"
    request_id: Sha
    identity: RuntimeIdentity
    sampling_seed: Seed
    samples: Literal[3] = SAMPLES
    dpm_steps: Literal[20] = DPM_STEPS
    timepoints: Annotated[tuple[int, ...], Field(min_length=WINDOW, max_length=WINDOW)]
    conditioning: Annotated[tuple[FloatRow, ...], Field(min_length=CHANNELS, max_length=CHANNELS)]
    observed: Mask
    conditional: Mask
    target: Mask

    @model_validator(mode="after")
    def validate_archived_masks(self) -> Self:
        if self.timepoints != tuple(range(WINDOW)):
            raise ValueError("Invalid relative timepoints")
        for supplied, expected in zip(
            (self.observed, self.conditional, self.target), masks(), strict=True
        ):
            if not np.array_equal(supplied, expected):
                raise ValueError("Invalid archived mask")
        values = np.asarray(self.conditioning)
        if np.any(values[~np.asarray(self.conditional)] != 0) or np.any(np.abs(values) > 10):
            raise ValueError("Worker input exposes a hidden target, padding, or clipping mismatch")
        return self


class ReconstructionResponse(Contract):
    operation: Literal["reconstruct"]
    protocol_version: Literal["nasj.kumo-offline-worker/1"]
    worker_kind: Literal["synthetic_test"]
    request_id: Sha
    identity: RuntimeIdentity
    response_units: Literal["condition_normalized_targets"]
    trajectories: tuple[Sample, Sample, Sample]


class Limits(Contract):
    timeout_seconds: Annotated[Finite, Field(gt=0, le=120)] = 5.0
    max_request_bytes: Annotated[int, Field(ge=1024, le=512 * 1024)] = 256 * 1024
    max_response_bytes: Annotated[int, Field(ge=1024, le=64 * 1024)] = 16 * 1024
    proposed_memory_mib: Annotated[int, Field(gt=0, le=4096)] = 512


class Transport(Protocol):
    def exchange(self, payload: bytes, *, timeout_seconds: float, max_response_bytes: int) -> bytes:
        """Exchange one bounded offline message. The transport owns timeout and termination."""
        ...


Outcome = Literal[
    "VALID_RESEARCH_SCORE",
    "THRESHOLD_EXCEEDED",
    "REJECTED_INPUT",
    "INSUFFICIENT_DATA",
    "RUNTIME_UNAVAILABLE",
    "INCOMPATIBLE_RUNTIME",
    "EXECUTION_FAILURE",
]


@dataclass(frozen=True, slots=True)
class Score:
    status: Outcome
    endpoint_s: int | None
    scope: tuple[str, str] | None
    diagnostic: str | None = None
    eda_flatline_diagnostic: bool = False
    hr_residual: float | None = None
    eda_residual: float | None = None
    combined_score: float | None = None
    threshold_exceeded: bool | None = None
    synthetic: Literal[True] = True
    missing_channels: tuple[str, ...] = ()


def score_synthetic(
    window: PreparedWindow, response: ReconstructionResponse, frozen: FrozenPreprocessing
) -> Score:
    """Reproduce inverse normalization, sample median and latest-observation residual."""
    if window.provenance != "synthetic_fixture":
        raise ValueError("K06 scores only synthetic reconstruction fixtures")
    if response.identity != frozen.identity:
        raise ValueError("Response identity mismatch")
    with np.errstate(over="ignore", invalid="ignore"):
        trajectories = np.asarray(response.trajectories, dtype=np.float32)
        reconstructed = trajectories * window.std + window.mean
        predicted = np.median(reconstructed[:, :, -1], axis=0)
        residual = np.abs(window.latest_targets - predicted)
        combined = float(residual.mean(dtype=np.float32))
    if not np.isfinite(reconstructed).all() or not np.isfinite(combined):
        raise ValueError("Non-finite reconstructed score")
    # The archived tabular comparison uses the float32 score widened to a Python float.
    exceeded = combined > frozen.threshold
    return Score(
        "THRESHOLD_EXCEEDED" if exceeded else "VALID_RESEARCH_SCORE",
        window.endpoint_s,
        window.scope,
        eda_flatline_diagnostic=window.eda_flatline_diagnostic,
        hr_residual=float(residual[0]),
        eda_residual=float(residual[1]),
        combined_score=combined,
        threshold_exceeded=exceeded,
    )


def request_for(
    window: PreparedWindow, identity: RuntimeIdentity, sampling_seed: int
) -> ReconstructionRequest:
    if window.provenance != "synthetic_fixture":
        raise ValueError("K06 accepts only synthetic worker inputs")
    payload = b"|".join(
        (
            window.conditioning.tobytes(),
            str(window.endpoint_s).encode(),
            str(sampling_seed).encode(),
            identity.model_dump_json().encode(),
        )
    )
    return ReconstructionRequest(
        request_id=hashlib.sha256(payload).hexdigest(),
        identity=identity,
        sampling_seed=sampling_seed,
        timepoints=tuple(range(WINDOW)),
        conditioning=tuple(map(tuple, window.conditioning.tolist())),
        observed=tuple(map(tuple, window.observed.tolist())),
        conditional=tuple(map(tuple, window.conditional.tolist())),
        target=tuple(map(tuple, window.target.tolist())),
    )


class SyntheticClient:
    """Protocol qualification only. No command, executable, or production registry resolution."""

    def __init__(
        self, frozen: FrozenPreprocessing, transport: Transport | None, limits: Limits
    ) -> None:
        self.frozen = frozen
        self.transport = transport
        self.limits = limits
        self._in_flight = Lock()

    def _exchange(self, request: Contract, transport: Transport, deadline: float) -> bytes:
        payload = request.model_dump_json().encode()
        if len(payload) > self.limits.max_request_bytes:
            raise ValueError("Request byte limit exceeded")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("Synthetic exchange budget exhausted")
        raw = transport.exchange(
            payload, timeout_seconds=remaining, max_response_bytes=self.limits.max_response_bytes
        )
        if monotonic() >= deadline:
            raise TimeoutError("Synthetic exchange budget exhausted")
        if not isinstance(raw, bytes) or len(raw) > self.limits.max_response_bytes:
            raise ValueError("Invalid response size or type")
        return raw

    def run(self, window: PreparedWindow | UnavailableWindow, *, sampling_seed: int) -> Score:
        if isinstance(window, UnavailableWindow):
            return Score(
                window.status,
                window.endpoint_s,
                window.scope,
                "|".join(window.reasons),
                window.eda_flatline_diagnostic,
                missing_channels=window.missing_channels,
            )

        def failed(status: Outcome, reason: str) -> Score:
            return Score(
                status, window.endpoint_s, window.scope, reason, window.eda_flatline_diagnostic
            )

        if window.provenance != "synthetic_fixture":
            return failed("REJECTED_INPUT", "synthetic_inputs_only")
        transport = self.transport
        if transport is None:
            return failed("RUNTIME_UNAVAILABLE", "no_synthetic_transport")
        if not self._in_flight.acquire(blocking=False):
            return failed("RUNTIME_UNAVAILABLE", "concurrency_limit")
        try:
            deadline = monotonic() + self.limits.timeout_seconds
            try:
                request = request_for(window, self.frozen.identity, sampling_seed)
            except ValueError:
                return failed("REJECTED_INPUT", "invalid_synthetic_request")
            if len(request.model_dump_json().encode()) > self.limits.max_request_bytes:
                return failed("REJECTED_INPUT", "request_too_large")
            try:
                raw = self._exchange(CapabilitiesRequest(), transport, deadline)
                parse_json(raw)
                capabilities = Capabilities.model_validate_json(raw)
            except ValueError:
                return failed("INCOMPATIBLE_RUNTIME", "invalid_capabilities")
            if (
                capabilities.worker_kind != "synthetic_test"
                or capabilities.identity != self.frozen.identity
            ):
                return failed("INCOMPATIBLE_RUNTIME", "worker_or_identity_mismatch")
            raw = self._exchange(request, transport, deadline)
            parse_json(raw)
            response = ReconstructionResponse.model_validate_json(raw)
            if response.request_id != request.request_id or response.identity != request.identity:
                return failed("EXECUTION_FAILURE", "response_identity_mismatch")
            return score_synthetic(window, response, self.frozen)
        except TimeoutError:
            return failed("EXECUTION_FAILURE", "timeout")
        except (OSError, RuntimeError):
            return failed("EXECUTION_FAILURE", "worker_failure")
        except (ValueError, TypeError):
            return failed("EXECUTION_FAILURE", "invalid_worker_message")
        finally:
            self._in_flight.release()
