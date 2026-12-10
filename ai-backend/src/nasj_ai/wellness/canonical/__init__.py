"""Canonical, language-independent personal wellness contract (release 1.1.0).

This package is the AI-backend side of the W1 wellness contract. It validates the
canonical snake_case wire shape, computes the RFC 8785 style digest and reproduces the
frozen daily/weekly summary goldens. It is deliberately dependency-light: no PyTorch,
Kumo or MLflow import is reachable from here.
"""

from nasj_ai.wellness.canonical.adapters import (
    accepted_to_aggregatable,
    dataset_provenance_to_wire,
    legacy_event_to_aggregatable,
)
from nasj_ai.wellness.canonical.aggregation import (
    AggregatableEvent,
    aggregate_canonical_daily,
    aggregate_canonical_weekly,
    local_day_bounds,
)
from nasj_ai.wellness.canonical.dedup import deduplicate_canonical_events
from nasj_ai.wellness.canonical.digest import (
    canonical_digest,
    canonical_json,
    device_event_digest_scope,
    digest_device_event,
)
from nasj_ai.wellness.canonical.models import (
    CANONICAL_ALGORITHM_VERSION,
    CANONICAL_CONTRACT_RELEASE,
    CANONICAL_DEFAULT_TIMEZONE,
    CANONICAL_DIGEST_ALGORITHM,
    AcceptedEvent,
    DeviceEventWire,
    DeviceStatusWire,
    ProcessingResultWire,
    SettingsWire,
    parse_accepted_event,
    parse_daily_summary,
    parse_device_event,
    parse_device_status,
    parse_processing_result,
    parse_settings,
    parse_weekly_summary,
)

__all__ = [
    "CANONICAL_ALGORITHM_VERSION",
    "CANONICAL_CONTRACT_RELEASE",
    "CANONICAL_DEFAULT_TIMEZONE",
    "CANONICAL_DIGEST_ALGORITHM",
    "AcceptedEvent",
    "AggregatableEvent",
    "DeviceEventWire",
    "DeviceStatusWire",
    "ProcessingResultWire",
    "SettingsWire",
    "accepted_to_aggregatable",
    "aggregate_canonical_daily",
    "aggregate_canonical_weekly",
    "canonical_digest",
    "canonical_json",
    "dataset_provenance_to_wire",
    "deduplicate_canonical_events",
    "device_event_digest_scope",
    "digest_device_event",
    "legacy_event_to_aggregatable",
    "local_day_bounds",
    "parse_accepted_event",
    "parse_device_event",
    "parse_daily_summary",
    "parse_device_status",
    "parse_processing_result",
    "parse_settings",
    "parse_weekly_summary",
]
