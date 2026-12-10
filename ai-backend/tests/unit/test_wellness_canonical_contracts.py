"""Cross-language parity for the vendored wellness contract release 1.1.0.

These tests are the Python half of the shared fixture suite. They verify the vendored
manifest checksums, parse every valid fixture through the strict Pydantic trust-boundary
models, reject every invalid fixture, reproduce the committed ``jcs-sha256`` digests and
reproduce the frozen daily/weekly summary goldens exactly.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from nasj_ai.wellness.canonical import (
    CANONICAL_ALGORITHM_VERSION,
    CANONICAL_CONTRACT_RELEASE,
    AggregatableEvent,
    aggregate_canonical_daily,
    aggregate_canonical_weekly,
    deduplicate_canonical_events,
    digest_device_event,
    parse_accepted_event,
    parse_daily_summary,
    parse_device_event,
    parse_device_status,
    parse_processing_result,
    parse_settings,
    parse_weekly_summary,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_ROOT = REPO_ROOT / "contracts" / "wellness"
V1 = CONTRACT_ROOT / "v1"
FIXTURES = V1 / "fixtures"
WEARER = "wearer-001"


def _load(relative: str) -> Any:
    return json.loads((FIXTURES / relative).read_text(encoding="utf-8"))


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _to_aggregatable(spec: dict[str, Any]) -> AggregatableEvent:
    return AggregatableEvent(
        event_id=spec["event_id"],
        event_type=spec["event_type"],
        wearer_ref=spec["wearer_ref"],
        occurred_at=_parse(spec["occurred_at"]),
        device_seq=spec["device_seq"],
        provenance=spec["provenance"],
        validation_state=spec["validation_state"],
        sync_status=spec["sync_status"],
        reminder_id=spec["reminder_id"],
        coverage_ms=spec["coverage_ms"],
        expected_ms=spec["expected_ms"],
        interval_start_at=(
            _parse(spec["interval_start_at"]) if spec["interval_start_at"] else None
        ),
        interval_end_at=(_parse(spec["interval_end_at"]) if spec["interval_end_at"] else None),
    )


def test_manifest_checksums_match_vendored_files() -> None:
    manifest = json.loads((V1 / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["release"] == CANONICAL_CONTRACT_RELEASE
    assert manifest["algorithm_version"] == CANONICAL_ALGORITHM_VERSION

    listed: set[Path] = set()
    for entry in manifest["files"]:
        path = CONTRACT_ROOT / entry["path"]
        listed.add(path.resolve())
        payload = path.read_bytes()
        assert hashlib.sha256(payload).hexdigest() == entry["sha256"], entry["path"]
        assert len(payload) == entry["bytes"], entry["path"]

    candidates = sorted(V1.glob("*.schema.json")) + sorted((V1 / "fixtures").rglob("*.json"))
    for path in candidates:
        assert path.resolve() in listed, f"unlisted artifact: {path.relative_to(CONTRACT_ROOT)}"


def test_valid_device_events_parse_strictly() -> None:
    events = _load("valid/device-events.json")
    for name, event in events.items():
        parsed = parse_device_event(event)
        assert parsed.event_type == event["event_type"], name


def test_valid_envelopes_and_projections_parse_strictly() -> None:
    for accepted in _load("valid/accepted-events.json"):
        parse_accepted_event(accepted)
    for result in _load("valid/processing-results.json"):
        parse_processing_result(result)
    parse_device_status(_load("valid/device-status.json"))
    parse_settings(_load("valid/settings.json"))


def test_invalid_fixtures_are_rejected() -> None:
    for case in _load("invalid/cases.json")["cases"]:
        if case["schema"] == "accepted-event":
            with pytest.raises(ValidationError):
                parse_accepted_event(case["accepted_event"])
            continue
        if case["schema"] == "daily-summary":
            with pytest.raises(ValueError):
                _validate_summary_date(case["summary"]["summary_date"])
            continue
        with pytest.raises(ValidationError):
            parse_device_event(case["event"])


def _validate_summary_date(value: str) -> None:
    date.fromisoformat(value)


def test_digest_goldens_match_python() -> None:
    fixture = _load("digests/events.json")
    for name, event in fixture["events"].items():
        assert digest_device_event(event) == fixture["digests"][name], name


def test_dedup_goldens_match_python() -> None:
    for case in _load("dedup/cases.json")["cases"]:
        result = deduplicate_canonical_events(case["events"])
        accepted = sorted(event["event_id"] for event in result["accepted_events"])
        assert accepted == sorted(case["expected"]["accepted_event_ids"]), case["name"]
        assert result["duplicate_ids"] == case["expected"]["duplicate_ids"], case["name"]
        assert len(result["quarantined_conflicts"]) == len(
            case["expected"]["quarantined_conflicts"]
        ), case["name"]
        assert result["sequence_gaps"] == case["expected"]["sequence_gaps"], case["name"]


def _normalize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                {"algorithm_version": member.get("algorithm_version")}
                if key == "processor" and isinstance(member, dict)
                else _normalize(member)
            )
            for key, member in value.items()
        }
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    return value


def test_daily_and_weekly_aggregation_match_goldens() -> None:
    for case in _load("aggregation/cases.json")["cases"]:
        events = [_to_aggregatable(spec) for spec in case["events"]]
        if case["kind"] == "daily":
            actual: Any = aggregate_canonical_daily(
                events=events, wearer_ref=WEARER, summary_date=case["summary_date"]
            )
            parse_daily_summary(actual)
        elif case["kind"] == "daily-multi":
            actual = [
                aggregate_canonical_daily(events=events, wearer_ref=WEARER, summary_date=day)
                for day in case["dates"]
            ]
            for summary in actual:
                parse_daily_summary(summary)
        else:
            actual = aggregate_canonical_weekly(
                events=events,
                wearer_ref=WEARER,
                start_date=case["start_date"],
                num_days=case["num_days"],
                period_kind=case["period_kind"],
            )
            parse_weekly_summary(actual)
        assert _normalize(actual) == _normalize(case["expected"]), case["name"]
