"""Strict Pydantic models for canonical wellness wire contract release 1.1.0.

The wire format is snake_case, extra fields are forbidden and timestamps must be
timezone-aware. Three trust boundaries are modelled explicitly:

* :class:`DeviceEventWire` — untrusted device submission (claims only);
* :class:`AcceptedEvent` — server-owned envelope around an immutable device event;
* :class:`ProcessingResultWire` — derived outcome, never an aggregation input.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

CANONICAL_CONTRACT_RELEASE: Literal["1.1.0"] = "1.1.0"
CANONICAL_EVENT_SCHEMA_VERSION: Literal["1.1.0"] = "1.1.0"
CANONICAL_SUMMARY_SCHEMA_VERSION: Literal["1.1.0"] = "1.1.0"
CANONICAL_ALGORITHM_VERSION: Literal["wellness-aggregation/1.1.0"] = "wellness-aggregation/1.1.0"
CANONICAL_DIGEST_ALGORITHM: Literal["jcs-sha256"] = "jcs-sha256"
CANONICAL_DEFAULT_TIMEZONE = "Africa/Tunis"
MAX_SAFE_INTEGER = 9_007_199_254_740_991

_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?(?:Z|[+-]\d{2}:\d{2})$"
)
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must include an explicit offset")
    return value


def _parse_wire_timestamp(value: Any) -> datetime:
    if not isinstance(value, str) or not _TIMESTAMP_RE.fullmatch(value):
        raise ValueError(
            "timestamp must be RFC 3339 with an explicit offset and millisecond precision"
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("timestamp is not a valid RFC 3339 date-time") from error
    return _validate_timestamp(parsed)


WireTimestamp = Annotated[datetime, BeforeValidator(_parse_wire_timestamp)]


def _parse_wire_date(value: Any) -> date:
    if not isinstance(value, str) or not _DATE_RE.fullmatch(value):
        raise ValueError("date must use YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("date is not a valid calendar date") from error
    if parsed.isoformat() != value:
        raise ValueError("date must use canonical YYYY-MM-DD form")
    return parsed


WireDate = Annotated[date, BeforeValidator(_parse_wire_date)]


class CanonicalModel(BaseModel):
    """Base model: no unknown fields, immutable, strict scalar coercion."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


def _validate_wire[ModelT: BaseModel](model: type[ModelT], payload: Any) -> ModelT:
    """Validate JSON-shaped wire data in JSON mode.

    Wire timestamps arrive as strings. Pydantic strict mode only permits string-to-datetime
    coercion in JSON mode, so every untrusted payload is validated through its JSON encoding.
    """
    return model.model_validate_json(json.dumps(payload))


class DeviceDescriptor(CanonicalModel):
    device_id: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    model: str = Field(min_length=1, max_length=64)
    firmware_version: str = Field(min_length=1, max_length=64)
    hardware_revision: str | None = Field(default=None, max_length=64)


class ReminderPayload(CanonicalModel):
    reminder_id: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    reminder_reason: Literal["inactivity", "manual", "scheduled", "unknown"] | None = None
    scheduled_at: WireTimestamp | None = None

    @model_validator(mode="after")
    def _optional_reason_is_not_null(self) -> Self:
        if "reminder_reason" in self.model_fields_set and self.reminder_reason is None:
            raise ValueError("reminder_reason may be omitted but cannot be null")
        return self


class ConfirmedRestPayload(CanonicalModel):
    source: Literal["explicit_user", "explicit_device_button"]
    rest_start_at: WireTimestamp | None = None
    rest_end_at: WireTimestamp | None = None
    duration_ms: int | None = Field(default=None, ge=0, le=MAX_SAFE_INTEGER)

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.duration_ms is None and (self.rest_start_at is None or self.rest_end_at is None):
            raise ValueError("confirmed_rest requires duration_ms or both rest bounds")
        if self.rest_start_at is not None and self.rest_end_at is not None:
            if self.rest_end_at <= self.rest_start_at:
                raise ValueError("confirmed_rest bounds must be a non-empty interval")
        return self


class SensorAvailabilityPayload(CanonicalModel):
    sensor_status: Literal["ok", "unavailable", "fault", "uninitialized"]
    signal_quality: Literal["good", "degraded", "poor", "unknown"]
    interval_start_at: WireTimestamp | None = None
    interval_end_at: WireTimestamp | None = None
    covered_ms: int | None = Field(default=None, ge=0, le=MAX_SAFE_INTEGER)
    expected_ms: int | None = Field(default=None, ge=0, le=MAX_SAFE_INTEGER)
    missing_intervals: int | None = Field(default=None, ge=0, le=MAX_SAFE_INTEGER)
    sample_rate_hz: int | None = Field(default=None, ge=0, le=1000)
    sample_rate_unit: Literal["hz"] | None = None

    @model_validator(mode="after")
    def _coverage(self) -> Self:
        if (
            self.covered_ms is not None
            and self.expected_ms is not None
            and self.covered_ms > self.expected_ms
        ):
            raise ValueError("covered_ms cannot exceed expected_ms")
        if (self.interval_start_at is None) != (self.interval_end_at is None):
            raise ValueError("sensor interval requires both start and end")
        if self.interval_start_at is not None and self.interval_end_at is not None:
            if self.interval_end_at <= self.interval_start_at:
                raise ValueError("sensor interval must be non-empty")
        if self.sample_rate_hz is not None and self.sample_rate_unit != "hz":
            raise ValueError("sample_rate_unit must be 'hz' when sample_rate_hz is present")
        return self


class ActivityEstimatePayload(CanonicalModel):
    label: Literal["walking", "manual_work_proxy", "stationary_proxy", "other", "unknown"]
    model_version: str = Field(min_length=1, max_length=64)
    window_start_at: WireTimestamp
    window_end_at: WireTimestamp
    confidence_bp: int | None = Field(default=None, ge=0, le=10000)
    sensors_used: list[Literal["accelerometer", "gyroscope"]] | None = Field(
        default=None, min_length=1, max_length=2
    )

    @model_validator(mode="after")
    def _window(self) -> Self:
        if self.window_end_at <= self.window_start_at:
            raise ValueError("activity_estimate window must be non-empty")
        if self.sensors_used is not None and len(set(self.sensors_used)) != len(self.sensors_used):
            raise ValueError("sensors_used must be unique")
        return self


class DeviceSyncPayload(CanonicalModel):
    sync_status: Literal["synced", "pending", "partial", "offline"]
    pending_events_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    last_sync_at: WireTimestamp | None = None


_PAYLOAD_MODELS: dict[str, type[CanonicalModel]] = {
    "reminder_issued": ReminderPayload,
    "reminder_acknowledged": ReminderPayload,
    "reminder_snoozed": ReminderPayload,
    "reminder_dismissed": ReminderPayload,
    "confirmed_rest": ConfirmedRestPayload,
    "sensor_availability": SensorAvailabilityPayload,
    "activity_estimate": ActivityEstimatePayload,
    "device_sync": DeviceSyncPayload,
}

EventType = Literal[
    "reminder_issued",
    "reminder_acknowledged",
    "reminder_snoozed",
    "reminder_dismissed",
    "confirmed_rest",
    "sensor_availability",
    "activity_estimate",
    "device_sync",
]
Provenance = Literal["physical", "simulated", "research"]
ValidationState = Literal["valid", "invalid", "unverified"]
EventSyncStatus = Literal["synced", "pending", "partial", "offline"]


class DeviceEventWire(CanonicalModel):
    """Untrusted device submission. Server-owned fields are forbidden here."""

    event_id: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    event_schema_version: Literal["1.1.0"]
    event_type: EventType
    device: DeviceDescriptor
    wearer_ref_claimed: str | None = Field(default=None, max_length=128)
    provenance_claimed: Provenance
    occurred_at: WireTimestamp
    received_at: WireTimestamp | None = None
    device_seq: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    boot_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$",
    )
    monotonic_ms: int | None = Field(default=None, ge=0, le=MAX_SAFE_INTEGER)
    clock_uncertainty_ms: int | None = Field(default=None, ge=0, le=86_400_000)
    sync_status: EventSyncStatus | None = None
    event_payload: dict[str, Any]
    extensions: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _semantics(self) -> Self:
        _validate_timestamp(self.occurred_at)
        if self.received_at is not None:
            _validate_timestamp(self.received_at)
        if self.wearer_ref_claimed is not None and not _IDENTIFIER_RE.match(
            self.wearer_ref_claimed
        ):
            raise ValueError("invalid wearer_ref_claimed")
        if not _IDENTIFIER_RE.match(self.boot_id):
            raise ValueError("invalid boot_id")
        model = _PAYLOAD_MODELS[self.event_type]
        payload = _validate_wire(model, self.event_payload)
        if self.event_type == "activity_estimate" and self.provenance_claimed == "physical":
            raise ValueError("activity_estimate is disabled for physical provenance")
        if self.event_type == "confirmed_rest" and not isinstance(payload, ConfirmedRestPayload):
            raise ValueError("confirmed_rest payload rejected")
        return self

    def payload_model(self) -> CanonicalModel:
        return _validate_wire(_PAYLOAD_MODELS[self.event_type], self.event_payload)


class ServerIdentity(CanonicalModel):
    wearer_ref_claimed: str | None = Field(default=None, max_length=128)
    claim_verified: bool
    verified_by: Literal["pairing", "session", "research_consent", "simulator_marker"] | None


class ServerEnvelope(CanonicalModel):
    accepted_event_id: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    received_at: WireTimestamp
    accepted_at: WireTimestamp
    node_id: str = Field(min_length=1, max_length=128)
    wearer_ref: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    provenance_assigned: Provenance
    validation_state: ValidationState
    canonical_digest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    digest_algorithm: Literal["jcs-sha256"]
    source: Literal["device", "simulator", "research_import"]
    identity: ServerIdentity

    @model_validator(mode="after")
    def _server_timestamps(self) -> Self:
        _validate_timestamp(self.received_at)
        _validate_timestamp(self.accepted_at)
        if self.provenance_assigned == "physical" and not self.identity.claim_verified:
            raise ValueError("physical provenance requires a server-verified identity claim")
        return self


class AcceptedEvent(CanonicalModel):
    event: DeviceEventWire
    server: ServerEnvelope


class ProcessingResultWire(CanonicalModel):
    result_schema_version: Literal["1.1.0"]
    result_id: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    event_id: str = Field(min_length=1, max_length=128, pattern=_IDENTIFIER_RE.pattern)
    wearer_ref: str = Field(min_length=1, max_length=128)
    outcome: Literal["accepted", "duplicate_ignored", "conflict_quarantined", "rejected"]
    reason_code: Literal[
        "none",
        "duplicate_identical",
        "conflicting_payload",
        "schema_invalid",
        "semantic_invalid",
        "unsupported_version",
        "unauthorized_identity",
        "sequence_gap",
        "clock_uncertainty_exceeded",
    ]
    canonical_digest_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    accepted_event_id: str | None = Field(default=None, min_length=1, max_length=128)
    processor: dict[str, str]
    processed_at: WireTimestamp
    diagnostics: dict[str, str] | None = None

    @model_validator(mode="after")
    def _outcome(self) -> Self:
        _validate_timestamp(self.processed_at)
        if self.outcome == "accepted":
            if self.reason_code != "none":
                raise ValueError("accepted results must use reason_code 'none'")
            if self.canonical_digest_sha256 is None or self.accepted_event_id is None:
                raise ValueError("accepted results require a digest and accepted_event_id")
        if self.outcome == "duplicate_ignored" and self.reason_code != "duplicate_identical":
            raise ValueError("duplicate results must use reason_code 'duplicate_identical'")
        if self.outcome == "conflict_quarantined" and self.reason_code != "conflicting_payload":
            raise ValueError("conflict results must use reason_code 'conflicting_payload'")
        return self


class DeviceStatusWire(CanonicalModel):
    status_schema_version: Literal["1.1.0"]
    wearer_ref: str = Field(min_length=1, max_length=128)
    connection_state: Literal[
        "not_linked",
        "connected",
        "disconnected",
        "sync_pending",
        "data_unavailable",
        "demonstration_mode",
    ]
    provenance: Provenance
    physical_ingestion_enabled: bool
    sensor_status: Literal["ok", "unavailable", "fault", "uninitialized"]
    last_sync_at: WireTimestamp | None
    pending_events_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    generated_at: WireTimestamp
    source: Literal["api", "simulator"]
    note: str = Field(max_length=512)

    @model_validator(mode="after")
    def _timestamps(self) -> Self:
        _validate_timestamp(self.generated_at)
        if self.last_sync_at is not None:
            _validate_timestamp(self.last_sync_at)
        return self


class ConsentWire(CanonicalModel):
    summary_access_allowed: bool
    collection_enabled: bool
    sync_enabled: bool
    research_opt_in: bool


class SettingsWire(CanonicalModel):
    settings_schema_version: Literal["1.1.0"]
    wearer_ref: str = Field(min_length=1, max_length=128)
    timezone: str = Field(min_length=1, max_length=64)
    reminder_interval_ms: int = Field(ge=60_000, le=604_800_000)
    rest_reset_ms: int = Field(ge=1_000, le=604_800_000)
    cooldown_ms: int = Field(ge=0, le=604_800_000)
    provenance: Provenance
    synced_to_physical_device: bool
    consent: ConsentWire


class CoverageWire(CanonicalModel):
    covered_ms: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    expected_ms: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    method: Literal["interval_union", "scalar_sum", "mixed", "none"]

    @model_validator(mode="after")
    def _coverage_bounds(self) -> Self:
        if self.covered_ms > self.expected_ms:
            raise ValueError("covered_ms cannot exceed expected_ms")
        return self


class ProcessorWire(CanonicalModel):
    name: Literal["website-typescript", "ai-backend-python", "iot-simulator"]
    version: str = Field(min_length=1, max_length=64)
    algorithm_version: Literal["wellness-aggregation/1.1.0"]


class DailySummaryWire(CanonicalModel):
    summary_schema_version: Literal["1.1.0"]
    summary_date: WireDate
    timezone: str = Field(min_length=1, max_length=64)
    wearer_ref: str = Field(min_length=1, max_length=128)
    interval_semantics: Literal["half_open_local_day"]
    reminder_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    acknowledged_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    distinct_acknowledged_reminders: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    snoozed_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    distinct_snoozed_reminders: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    dismissed_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    confirmed_rest_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    coverage: CoverageWire
    valid_sensor_coverage: float | None = Field(ge=0, le=1)
    data_completeness: Literal["complete", "partial", "insufficient_data", "no_reminders"]
    sync_status: Literal["synced", "pending", "partial", "offline", "unknown"]
    provenance_summary: list[Provenance]
    duplicate_ignored_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    quarantined_conflict_count: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    processor: ProcessorWire

    @model_validator(mode="after")
    def _coverage_ratio(self) -> Self:
        if (self.coverage.expected_ms == 0) != (self.valid_sensor_coverage is None):
            raise ValueError("valid_sensor_coverage is null iff expected_ms is zero")
        if len(set(self.provenance_summary)) != len(self.provenance_summary):
            raise ValueError("provenance_summary must be unique")
        return self


class WeeklyPeriodWire(CanonicalModel):
    kind: Literal["calendar_week", "rolling_days"]
    start_date: WireDate
    end_date: WireDate
    days: int = Field(ge=1, le=7)

    @model_validator(mode="after")
    def _period_bounds(self) -> Self:
        if self.end_date != self.start_date + timedelta(days=self.days - 1):
            raise ValueError("period end_date must be inclusive and match days")
        if self.kind == "calendar_week" and (self.days != 7 or self.start_date.weekday() != 0):
            raise ValueError("calendar_week must be a Monday-based seven-day period")
        return self


class WeeklyCoverageWire(CanonicalModel):
    covered_ms: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    expected_ms: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    method: Literal["sum_of_daily_durations"]

    @model_validator(mode="after")
    def _coverage_bounds(self) -> Self:
        if self.covered_ms > self.expected_ms:
            raise ValueError("covered_ms cannot exceed expected_ms")
        return self


class WeeklySummaryWire(CanonicalModel):
    summary_schema_version: Literal["1.1.0"]
    period: WeeklyPeriodWire
    timezone: str = Field(min_length=1, max_length=64)
    wearer_ref: str = Field(min_length=1, max_length=128)
    total_reminders: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    total_acknowledged: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    total_snoozed: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    total_dismissed: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    total_confirmed_rest: int = Field(ge=0, le=MAX_SAFE_INTEGER)
    daily_distribution: dict[str, int]
    coverage: WeeklyCoverageWire
    valid_sensor_coverage: float | None = Field(ge=0, le=1)
    days_with_data: int = Field(ge=0, le=7)
    missing_days: list[WireDate]
    is_partial_week: bool
    provenance_summary: list[Provenance]
    daily_summaries: list[DailySummaryWire] = Field(min_length=1, max_length=7)
    processor: ProcessorWire

    @model_validator(mode="after")
    def _weekly_sums(self) -> Self:
        if len(self.daily_summaries) != self.period.days:
            raise ValueError("daily_summaries length must equal period.days")
        if set(self.daily_distribution) != {
            day.summary_date.isoformat() for day in self.daily_summaries
        }:
            raise ValueError("daily_distribution must include exactly the period dates")
        if any(value < 0 or value > MAX_SAFE_INTEGER for value in self.daily_distribution.values()):
            raise ValueError("daily_distribution values must be safe non-negative integers")
        if self.coverage.covered_ms != sum(day.coverage.covered_ms for day in self.daily_summaries):
            raise ValueError("weekly covered_ms must sum daily durations")
        if self.coverage.expected_ms != sum(
            day.coverage.expected_ms for day in self.daily_summaries
        ):
            raise ValueError("weekly expected_ms must sum daily durations")
        expected_ratio = (
            math.floor(self.coverage.covered_ms / self.coverage.expected_ms * 1_000_000 + 0.5)
            / 1_000_000
            if self.coverage.expected_ms > 0
            else None
        )
        if self.valid_sensor_coverage != expected_ratio:
            raise ValueError("weekly ratio must derive from summed durations")
        totals = {
            "total_reminders": sum(day.reminder_count for day in self.daily_summaries),
            "total_acknowledged": sum(day.acknowledged_count for day in self.daily_summaries),
            "total_snoozed": sum(day.snoozed_count for day in self.daily_summaries),
            "total_dismissed": sum(day.dismissed_count for day in self.daily_summaries),
            "total_confirmed_rest": sum(day.confirmed_rest_count for day in self.daily_summaries),
        }
        if any(getattr(self, name) != value for name, value in totals.items()):
            raise ValueError("weekly totals must sum daily summaries")
        missing = {day.isoformat() for day in self.missing_days}
        if self.days_with_data != self.period.days - len(missing):
            raise ValueError("days_with_data must exclude missing days")
        if self.is_partial_week != (self.period.days < 7 or bool(missing)):
            raise ValueError("is_partial_week must reflect short or missing periods")
        return self


def parse_device_event(payload: Any) -> DeviceEventWire:
    """Validate an untrusted wire object as a canonical device event."""
    return _validate_wire(DeviceEventWire, payload)


def parse_accepted_event(payload: Any) -> AcceptedEvent:
    """Validate a server-accepted envelope (nested event + server-owned fields)."""
    return _validate_wire(AcceptedEvent, payload)


def parse_processing_result(payload: Any) -> ProcessingResultWire:
    """Validate a derived ingest outcome."""
    return _validate_wire(ProcessingResultWire, payload)


def parse_device_status(payload: Any) -> DeviceStatusWire:
    """Validate a device status projection."""
    return _validate_wire(DeviceStatusWire, payload)


def parse_settings(payload: Any) -> SettingsWire:
    """Validate wearer settings and consent."""
    return _validate_wire(SettingsWire, payload)


def parse_daily_summary(payload: Any) -> DailySummaryWire:
    """Validate a daily summary emitted by the canonical processor."""
    return _validate_wire(DailySummaryWire, payload)


def parse_weekly_summary(payload: Any) -> WeeklySummaryWire:
    """Validate a weekly summary emitted by the canonical processor."""
    return _validate_wire(WeeklySummaryWire, payload)
