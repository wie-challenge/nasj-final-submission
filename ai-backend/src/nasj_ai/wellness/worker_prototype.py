"""Local-only, disabled-by-default motion anomaly worker prototype.

This module has no broker, database, HTTP route, or production wiring. It exists
to exercise validation, idempotency, retry bounds, backpressure, and rollback
semantics before any infrastructure decision.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class MotionFeatureObservation:
    observation_id: str
    device_ref: str
    feature_schema_version: str
    features: tuple[float, ...]
    end_timestamp_ms: int
    consent_authorized: bool = False
    ingestion_validated: bool = False


@dataclass(frozen=True)
class AnomalyResult:
    result_type: str
    result_version: str
    observation_id: str
    model_version: str
    feature_schema_version: str
    score: float


class BackpressureError(RuntimeError):
    """Raised when the bounded research queue is full."""


class MotionAnomalyWorkerPrototype:
    """In-memory worker sketch; activation gates are false by default."""

    result_type = "nasj.wellness.motion-anomaly"
    result_version = "1.0.0"

    def __init__(
        self,
        *,
        infer: Callable[[MotionFeatureObservation], Awaitable[float]],
        model_version: str,
        feature_schema_version: str,
        queue_capacity: int = 32,
        max_retries: int = 2,
        capability_enabled: bool = False,
        consent_gate_enabled: bool = False,
    ) -> None:
        if queue_capacity < 1 or max_retries < 0:
            raise ValueError("queue_capacity must be positive and max_retries nonnegative")
        self._infer = infer
        self.model_version = model_version
        self.feature_schema_version = feature_schema_version
        self.queue_capacity = queue_capacity
        self.max_retries = max_retries
        self.capability_enabled = capability_enabled
        self.consent_gate_enabled = consent_gate_enabled
        self.enabled = False
        self._queue: asyncio.Queue[MotionFeatureObservation] = asyncio.Queue(maxsize=queue_capacity)
        self._results: dict[str, AnomalyResult] = {}
        self._pending_ids: set[str] = set()

    def enable(self) -> None:
        if not (self.capability_enabled and self.consent_gate_enabled):
            raise PermissionError("worker requires explicit capability and consent gates")
        self.enabled = True

    def disable(self) -> None:
        self.enabled = False

    def rollback_model(self, model_version: str) -> None:
        """Switch the prototype model reference only while processing is disabled."""
        if self.enabled:
            raise PermissionError("disable the worker before changing its model version")
        if not model_version:
            raise ValueError("model_version is required")
        self.model_version = model_version

    def submit(self, observation: MotionFeatureObservation) -> bool:
        """Enqueue an authorized validated observation; return False on duplicate."""
        if not self.enabled:
            raise PermissionError("worker prototype is disabled")
        if not (observation.consent_authorized and observation.ingestion_validated):
            raise PermissionError("observation must be consent-authorized and ingestion-validated")
        if observation.feature_schema_version != self.feature_schema_version:
            raise ValueError("unsupported feature schema version")
        if not observation.observation_id or not observation.device_ref or not observation.features:
            raise ValueError("observation identity and features are required")
        if (
            observation.observation_id in self._results
            or observation.observation_id in self._pending_ids
        ):
            return False
        try:
            self._queue.put_nowait(observation)
        except asyncio.QueueFull as exc:
            raise BackpressureError("motion anomaly queue is at capacity") from exc
        self._pending_ids.add(observation.observation_id)
        return True

    async def process_one(self) -> AnomalyResult | None:
        if not self.enabled:
            raise PermissionError("worker prototype is disabled")
        try:
            observation = self._queue.get_nowait()
        except asyncio.QueueEmpty:
            return None
        try:
            if observation.observation_id in self._results:
                return self._results[observation.observation_id]
            last_error: Exception | None = None
            for _ in range(self.max_retries + 1):
                try:
                    score = float(await self._infer(observation))
                    if not (-float("inf") < score < float("inf")):
                        raise ValueError("inference score must be finite")
                    result = AnomalyResult(
                        result_type=self.result_type,
                        result_version=self.result_version,
                        observation_id=observation.observation_id,
                        model_version=self.model_version,
                        feature_schema_version=observation.feature_schema_version,
                        score=score,
                    )
                    self._results[observation.observation_id] = result
                    return result
                except (
                    Exception
                ) as exc:  # bounded prototype retry; transport policy remains future work
                    last_error = exc
            assert last_error is not None
            raise last_error
        finally:
            self._pending_ids.discard(observation.observation_id)
            self._queue.task_done()
