# Compatibility matrix — legacy wellness shapes vs canonical `1.1.0`

Audited at the revisions recorded in the W1 report:

| Repository | Revision | Audited files |
| --- | --- | --- |
| website | `d6c021b658f2b7bf482af65a513ee897a7fd7bcb` | `packages/contracts/src/wellness.ts`, `apps/api/src/modules/wellness/*` |
| ai-backend | `96f1bf43ada3e23ada803406198023319db7639f` | `src/nasj_ai/wellness/{contracts,summaries}/*` |
| iot | `da0396a8504fde45f270128f0ae3165475cc3814` | `simulator/src/*`, `embedded/include/activity_types.hpp`, `firmware/components/nasj_motion/*` |
| docs | `2af3c699df2156fab57347b9f2e5d85f5d1a848f` | this contract |

## Matrix

| Dimension | Website TypeScript `1.0.0` | AI backend Python `1.0.0` | IoT simulator / C++ | Canonical `1.1.0` |
| --- | --- | --- | --- | --- |
| Field naming | `camelCase` | `snake_case` | `camelCase` (TS) / C++ structs | `snake_case` wire |
| Event types | 8 | same 8 | none (state machine only) | same 8, explicit registry |
| Identity | `wearerRef` required, treated as given | `wearer_ref` required | none | `wearer_ref_claimed` untrusted; `server.wearer_ref` authoritative |
| Event timestamp | `occurredAt` offset-aware | `occurred_at` tz-aware | `wallMs` epoch ms | `occurred_at` RFC 3339 offset |
| Ingestion timestamp | `receivedAt` optional, excluded from digest | `received_at` optional, excluded | none | device `received_at` (untrusted, excluded) + server `received_at`/`accepted_at` |
| Clock/sequence | `deviceSeq` only, no reboot scope | `device_seq` only | `monotonicMs` + `wallMs`, no boot id | `device_seq` scoped by `boot_id`; `monotonic_ms`; `clock_uncertainty_ms` |
| Sensor availability | coverage/expected/missing + interval start/end | coverage/expected/missing, no interval | `connected`, `missingIntervals` per week | `covered_ms`/`expected_ms`/`missing_intervals`, optional interval, sensor status, signal quality, sample rate + unit |
| Units | suffix ms; no unit enum | suffix `_ms`, `_hz`; dataset units g/dps | g, ms, Hz | suffix `_ms`, explicit `sample_rate_unit:"hz"`; no physiological units |
| Provenance | `physical\|simulated\|research` | `physical\|simulated\|research` | `SIMULATED` only | same three; dataset `synthetic→simulated`, `public_research/nasj_consented→research` |
| Validation state | `valid\|invalid\|unverified` | same | n/a | same |
| Sync status | event + summary incl `unknown` | event excludes `unknown`, summary includes | `synced/pending/partial/offline` in weekly only | event 4 states; summary 5 incl `unknown` |
| Reminder lifecycle | 4 types + `reminderId` | same | pulse count only | 4 types + `reminder_id`, optional reason/scheduled time |
| Confirmed rest | explicit event | explicit event | rest state is **not** rest confirmation | explicit event with `source`; stationary motion never confirms rest |
| Activity estimate | label + model version; physical disabled | dataset labels; physical dataset only | 4-class TinyML, IMU only | label + model version + window + `sensors_used`; IMU-only valid; physical estimate invalid |
| Physiological data | none | research dataset only (bpm/EDA) | none | **not in wire contract** |
| Daily summary | distinct counts, coverage ratio | event counts only | weekly only | superset: event counts + distinct counts + explicit coverage object |
| Weekly summary | calendar-like, raw event coverage | `start_date + num_days`, raw event coverage | Monday-based local week | explicit `period.kind`, sum-of-daily coverage |
| Time zone | default Africa/Tunis; hardcoded +1h offset | `ZoneInfo`, default Africa/Tunis | hardcoded +1h fixture offset | IANA zone; offset computed per instant |
| Dedup key | `eventId` | `event_id` | none | `(device_id, boot_id, event_id)` at server; event id alone within a batch |
| Digest | sorted `JSON.stringify`, excludes `receivedAt` | `json.dumps(sort_keys)` , excludes `received_at` | none | RFC 8785 JCS, excludes `received_at`, SHA-256, cross-language fixtures |
| Duplicates/conflicts | exact dup ignored, conflict quarantined | same | none | same, plus processing-result reason codes |
| Batch ordering | occurred/seq/id | occurred/seq/id | monotonic input | occurred/seq/id; gaps and clock uncertainty reported, never invented |
| Distribution | in-repo TS types | in-repo Python models | in-repo TS/C++ | versioned schemas + manifest checksum, vendored |

## Incompatibilities found (and resolution)

1. **Same version, different shape.** Both website and AI backend call their wire/model
   version `1.0.0` while disagreeing on naming, required fields and summary fields.
   Resolution: canonical release `1.1.0`; legacy `1.0.0` is adapted at the boundary and is
   never accepted as an on-the-wire canonical event.
2. **Provenance vocabulary drift.** The AI dataset contracts use
   `synthetic|public_research|nasj_consented`; wire contracts use
   `physical|simulated|research`. Resolution: adapters map dataset provenance as documented
   above; wire vocabulary stays the three canonical values.
3. **Identity trust.** Website and AI backend both accept a wearer reference directly.
   Resolution: canonical device events label it `wearer_ref_claimed`; only
   `accepted-event.server.wearer_ref` is usable for access control and summaries.
4. **Sequence across reboot.** Neither legacy shape scopes `device_seq` to a boot.
   Resolution: `boot_id` + `device_seq`; replay detection and gaps are per boot.
5. **Sensor intervals.** Python aggregates scalar coverage only; TypeScript also merges
   intervals. Resolution: canonical coverage is the union of clipped intervals and scalar
   contributions; weekly coverage is the sum of daily covered/expected durations.
6. **Distinct vs action counts.** Only TypeScript reports distinct reminder counts.
   Resolution: canonical reports both; `*_count` are actions, `distinct_*` are unique
   reminder identifiers.
7. **Coverage unavailable vs zero.** Neither legacy shape distinguishes “no denominator” from
   “zero coverage”. Resolution: explicit `coverage.expected_ms`; zero denominator means
   unavailable (`valid_sensor_coverage=null`), zero numerator with positive denominator means
   zero coverage (`0`).
8. **Digest bytes.** `JSON.stringify` and `json.dumps` are not guaranteed to agree on
   numbers, Unicode escapes or float formatting. Resolution: RFC 8785 JCS over a payload that
   excludes `received_at` and contains only strings, integers, booleans, null and
   arrays/objects. The wire contract carries no floats (integer `confidence_bp`, integer
   `sample_rate_hz`), with committed cross-language digest fixtures.
9. **Time-zone offset.** TypeScript hardcodes `+01:00` for Africa/Tunis; Tunisia has no DST
   today, but the assumption is fragile. Resolution: compute the offset for the instant in
   both runtimes; the simulator keeps accelerated fixtures but labels them.
10. **Weekly period semantics.** A calendar week and a rolling 7-day window are not
    interchangeable. Resolution: `period.kind` makes the choice explicit; `end_date` is
    inclusive and equals `start_date + days - 1`.
11. **Physiological data.** Research dataset contracts contain EDA/HR; the wire has no such
    measurements. Resolution: no physiological fields in the wire; an IMU-only device is
    fully valid and missing measurements are represented by absent/null optional fields,
    never by zero.
12. **Summary completeness on `pending`.** TypeScript treats only `partial/offline` as
    partial; Python also treats `pending` as partial. Resolution: canonical treats
    `pending` as partial completeness.

## Preserved by W1 (no behaviour change)

- Website W0 routes, authentication, CSRF, `private, no-store` headers, strict settings,
  simulated provenance, disabled physical ingestion, dashboard consumers.
- Deterministic reminder algorithms, simulator state machine, Python aggregation, TinyML
  model and firmware reminder stub.
- No persistence, transport, queue, worker, MLflow/Kumo, model promotion or physical
  telemetry is added.
