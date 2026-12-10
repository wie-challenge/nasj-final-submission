# Wellness wire contract v1.1.0 — field semantics

All schemas are Draft 2020-12 and use `additionalProperties: false` unless a bag is
explicitly named. `fixtures/index.json` maps every fixture to its target schema and expected
outcome. The release manifest is `manifest.json`.

## Common scalar rules

- **Identifiers**: 1–128 characters, `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`.
- **Timestamps**: RFC 3339 with an explicit offset or `Z`, with at most millisecond precision
  (three fractional digits). Naive local times are invalid.
  `occurred_at` is the device's wall-clock claim; `received_at` on the device event is a
  transport claim; `server.received_at`/`server.accepted_at` are server clocks.
- **Durations and counters**: non-negative safe integers (`<= 9007199254740991`), expressed in
  milliseconds with an `_ms` suffix. They are safe in JavaScript, Python and C++ on 64-bit
  hosts; ESP32-S3 uses `int64_t`.
- **Device event digest values avoid floating point**: device-event numeric values are integers.
  Confidence is `confidence_bp` (basis points) and sensor rates are integer hertz. Derived
  summary ratios are rounded to six decimal places and are not part of event identity.
- **Missing values**: use `null` or omit the optional field. Never encode missing sensor data
  as `0`.
- **Unknown fields**: rejected at the top level; ignored inside `extensions`.
- **Units**: a field's unit is part of its name. `sample_rate_unit` is the explicit `"hz"`
  marker; a different unit is invalid. The wire contract carries **no** physiological
  measurement (no EDA, PPG, heart rate). IMU-only devices are first-class.

## `device-event`

| Field | Required | Meaning |
| --- | --- | --- |
| `event_id` | yes | Device-generated id, unique within `(device_id, boot_id)`. |
| `event_schema_version` | yes | `"1.1.0"`. |
| `event_type` | yes | One of the eight registered types. |
| `device` | yes | `device_id`, `model`, `firmware_version`, optional `hardware_revision`. |
| `wearer_ref_claimed` | no | Client claim. Never used for authorization. |
| `provenance_claimed` | yes | `physical`, `simulated` or `research`. Untrusted. |
| `occurred_at` | yes | Device wall-clock occurrence time. |
| `received_at` | no | Device-side receipt time; excluded from the canonical digest. |
| `device_seq` | yes | Monotonic per boot. A reboot starts a new `boot_id`; sequences must not be reused. |
| `boot_id` | yes | Producer-generated reboot scope. A reboot requires a fresh value; replay within that boot preserves it. |
| `monotonic_ms` | no | Device uptime; meaningful only with `boot_id`. |
| `clock_uncertainty_ms` | no | Claimed maximum absolute error of `occurred_at`, `0..86400000`. |
| `event_payload` | yes | Discriminated by `event_type`. |
| `extensions` | no | Forward-compatible bag. |

### Payloads

- **`reminder_issued` / `reminder_acknowledged` / `reminder_snoozed` / `reminder_dismissed`**:
  `reminder_id` required; optional `reminder_reason` (`inactivity`, `manual`, `scheduled`,
  `unknown`) and `scheduled_at`.
- **`confirmed_rest`**: `source` is `explicit_user` or `explicit_device_button`. Requires a
  duration or a start/end pair. Stillness or an activity estimate never creates confirmed rest.
- **`sensor_availability`**: `sensor_status` (`ok|unavailable|fault|uninitialized`) and
  `signal_quality` (`good|degraded|poor|unknown`) are required. Optional half-open interval
  `[interval_start_at, interval_end_at)`, `covered_ms`, `expected_ms`, `missing_intervals`,
  `sample_rate_hz` (integer), `sample_rate_unit:"hz"`. `covered_ms` must not exceed
  `expected_ms`; `interval_end_at` must be after `interval_start_at`.
- **`activity_estimate`**: `label` (same vocabulary as the C++ classifier), `model_version`,
  `window_start_at`/`window_end_at`, optional `confidence_bp` (integer basis points,
  `0..10000`) and `sensors_used` (`accelerometer`, `gyroscope`). Physical provenance is
  invalid until target-domain qualification; only `simulated` or `research` may emit
  estimates.
- **`device_sync`**: `sync_status` (`synced|pending|partial|offline`), `pending_events_count`,
  optional `last_sync_at`.

## `accepted-event`

The nested `event` is the submitted device event, unchanged. `server` is assigned by the
server and must never be copied from the client:

- `accepted_event_id`, `received_at`, `accepted_at`, `node_id`
- `wearer_ref`: the authorized wearer; the only wearer id summaries may use
- `provenance_assigned`, `validation_state`
- `canonical_digest_sha256` and `digest_algorithm:"jcs-sha256"`
- `source` (`device|simulator|research_import`)
- `identity`: `wearer_ref_claimed`, `claim_verified`, `verified_by`

A physical event with `claim_verified=false` is semantically invalid.

## `processing-result`

One row per submitted event: `accepted`, `duplicate_ignored`, `conflict_quarantined` or
`rejected`, with a fixed `reason_code`. `accepted` requires a digest and `accepted_event_id`;
`duplicate_ignored` requires the identical digest. Diagnostics never contain raw sensor data.

## `daily-summary`

Half-open local day `[00:00, 00:00+1d)` in `timezone`. Counts are actions; `distinct_*` are
unique reminder identifiers (an acknowledged and a snoozed event for the same reminder count
once in each distinct metric). `confirmed_rest_count` counts only explicit `confirmed_rest`
events. `coverage` and `valid_sensor_coverage` follow
`SUMMARY-SEMANTICS.md`. `provenance_summary` is the sorted unique provenance of the day's
accepted valid events. `processor` names the implementation and the frozen algorithm version.

## `weekly-summary`

`period.kind` is `calendar_week` (Monday-based local week) or `rolling_days`.
`period.end_date` is inclusive and equals `start_date + days - 1`. Weekly coverage is the sum
of daily covered/expected durations; totals are sums of daily summaries. `missing_days` lists
days with `data_completeness="insufficient_data"`. `is_partial_week` is true for fewer than
seven days or when any day is missing.

## `device-status`

Projection only: connection state, provenance, sensor status, last sync, pending count,
`physical_ingestion_enabled`, `generated_at`, source and a short note. No samples, no
physiology.

## `settings`

`reminder_interval_ms`, `rest_reset_ms`, `cooldown_ms` (integer milliseconds),
`timezone`, provenance, `synced_to_physical_device`, and the four consent flags
(`summary_access_allowed`, `collection_enabled`, `sync_enabled`, `research_opt_in`).
`synced_to_physical_device` and physical ingestion remain false in W0/W1.
