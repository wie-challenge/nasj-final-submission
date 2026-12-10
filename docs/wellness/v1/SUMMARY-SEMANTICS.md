# Summary semantics and metric ownership

## Calendars and boundaries

- Default zone is `Africa/Tunis` (IANA). The offset is computed for the instant, never
  hardcoded; Tunisia has no DST today but the contract does not depend on that.
- A **local day** is half-open `[00:00, 00:00+1d)` in the declared zone, converted to UTC
  instants with the offset in effect at each boundary.
- A **calendar week** starts Monday 00:00 local and has exactly seven local days. A
  **rolling window** is `N` consecutive local days (`1..7`) and is labelled
  `period.kind="rolling_days"`.
- Dates (`summary_date`, `period.start_date`, `period.end_date`) are local calendar dates in
  the declared zone; `period.end_date` is inclusive.
- An event belongs to exactly one day, the day containing `occurred_at` in the zone.
  Reminder lifecycle events are attributed individually, so an acknowledgement after local
  midnight belongs to the new day even when the issued event was before midnight.
- Reminder and other point events are attributed by `occurred_at`. Sensor intervals are clipped
  into every local day they overlap, even when the event timestamp falls on the preceding day.
  This splits cross-midnight coverage without duplicating reminder actions or provenance.

## Counts

| Metric | Definition |
| --- | --- |
| `reminder_count` | Number of accepted valid `reminder_issued` events in the day. |
| `acknowledged_count` | Number of accepted valid `reminder_acknowledged` events (actions). |
| `distinct_acknowledged_reminders` | Unique `reminder_id` among acknowledged events. |
| `snoozed_count` / `distinct_snoozed_reminders` | Same, for snoozed events. |
| `dismissed_count` | Number of accepted valid `reminder_dismissed` events. |
| `confirmed_rest_count` | Number of explicit `confirmed_rest` events. Stillness, stationary motion or a low activity estimate never contributes. |

Repeated lifecycle actions for one reminder therefore increase action counts but not distinct
counts. Duplicates are removed before counting; quarantined conflicts contribute to neither
counts nor coverage and are reported separately.

## Sensor coverage

For each accepted valid `sensor_availability` event in the day:

- If it carries `interval_start_at` and `interval_end_at`: clip the interval to the day,
  then clip the end to `start + round(duration * min(1, covered_ms/expected_ms))` when a ratio is
  available (ratio 1 when it is not). Expected `[start, end)` and covered `[start, covered_end)`
  are unioned independently.
- Otherwise, if `covered_ms` and `expected_ms` are present with `expected_ms > 0`: add them to a
  scalar accumulator (each event counted once).
- Events with no denominator or with unavailable sensors contribute nothing.

`coverage.expected_ms` is `union(expected intervals) + scalar expected`; `coverage.covered_ms`
is `union(covered intervals) + scalar covered`. Overlaps are counted once per side.

- `coverage.method`: `interval_union`, `scalar_sum`, `mixed`, or `none`.
- `valid_sensor_coverage = round(covered_ms / expected_ms, 6)` if `expected_ms > 0`, else
  `null`.
- **Zero vs unavailable**: `expected_ms = 0` means unavailable (`null`). `expected_ms > 0` with
  `covered_ms = 0` means zero coverage (`0`). These are distinct states and must not be merged.

Weekly coverage uses **durations**, not raw events:
`sum(daily.coverage.covered_ms) / sum(daily.coverage.expected_ms)` when the denominator is
positive, else `null`. This prevents double counting across overlapping events and automatically
applies midnight clipping.

## Completeness and sync

- `data_completeness`:
  - `insufficient_data` when the day has no valid events, or coverage is known and `< 0.25`.
  - `partial` when sync is `pending`, `partial` or `offline`, or coverage is known and `< 0.8`.
  - `no_reminders` when there are valid events but zero issued reminders.
  - `complete` otherwise.
- `sync_status` is `unknown` without events; `offline` only when every observed event state is
  `offline`; `partial` when `pending`/`partial` is present or states are mixed; `synced` when all
  are `synced`.
- Missing days in a weekly period are those with `insufficient_data`. `days_with_data` counts
  the rest. An empty day still appears in `daily_distribution` with `0`.

## Provenance

`provenance_summary` is the sorted unique set of `provenance_assigned` values among accepted
valid events. Simulated and physical data are never silently combined: a mixed day reports both
values. Physical provenance never validates an `activity_estimate` and never enables physical
ingestion in W0/W1.

## Metric ownership

Semantics are owned by this document and the goldens in `fixtures/aggregation/`. Implementations:

| Environment | Authoritative implementation | Scope |
| --- | --- | --- |
| Website live API/dashboard | `website/packages/contracts` TypeScript canonical module | daily/weekly summaries served by W0 routes, dedup, digest |
| AI backend offline processing | `ai_backend.wellness.canonical` Python module | dataset/offline summaries and event validation |
| IoT simulator | simulator canonical event mapper | event emission only; summaries are not authoritative |

Both operational implementations MUST reproduce every aggregation golden exactly (same
fields, same counts, same coverage integers, same six-decimal ratios) and every digest golden.
No metric is computed by a second algorithm in the same environment: the website delegates its
legacy DTOs to the TypeScript canonical functions, and the AI backend does not re-derive
website values at request time.

A dedicated Python aggregation worker is **not required for W1**. The Python implementation is
needed only for offline/AI processing and is kept honest by parity tests. Introducing a worker
now would duplicate the live TS path, add an untested transport, and provide no W1 benefit.
Re-evaluate in W2 when persistence and batch ingestion exist.
