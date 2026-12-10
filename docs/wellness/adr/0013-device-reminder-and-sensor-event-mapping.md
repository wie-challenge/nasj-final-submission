# ADR 0013: Device reminder and sensor-quality events map onto 1.1.0; sustained-activity reason deferred to an optional 1.2.0

Status: proposed (W02/W05 firmware integration) — needs contract-owner acceptance

## Context
The bracelet firmware now has an offline reminder controller and IMU signal-quality checks
(`iot/firmware/components/nasj_motion`). Before a transport exists (ADR 0011), the mapping from
device behaviour to the released 1.1.0 wire contract must be fixed so a future serializer cannot
drift. 1.1.0 is released and immutable.

## Review of 1.1.0

| Device fact | 1.1.0 representation | Change needed |
| --- | --- | --- |
| Sustained-activity reminder | `reminder_issued`, `reminder_id`, `reminder_reason` | Reason vocabulary is `inactivity\|manual\|scheduled\|unknown`. `inactivity` states the opposite of the trigger. Use `unknown` (valid, honest). |
| Acknowledgement | `reminder_acknowledged` with the same `reminder_id` | none |
| Dismissal | `reminder_dismissed` | none |
| Snooze | `reminder_snoozed` | none |
| Explicit rest confirmation | `confirmed_rest`, `source=explicit_device_button` | none. The schema requires a duration or start/end pair, so the device emits it when the rest ends: `[button press, first sustained activity)`. Low motion never produces it. |
| Sensor data loss | `sensor_availability`: `sensor_status` `unavailable\|fault\|uninitialized`, `covered_ms`, `expected_ms`, `missing_intervals`, half-open interval | none |
| Sensor quality degradation | `sensor_availability.signal_quality` `good\|degraded\|poor\|unknown` | none; firmware wire names already match (`signal_quality_wire_name`) |
| Unacknowledged reminder (pulses exhausted) | not an event | none: derivable as issued without acknowledged/snoozed/dismissed; adding an event type would break old consumers that reject unknown `event_type` |
| Low-motion reset, data-hold expiry, clock fault, motor fault | not wellness events | none: local diagnostics, device status or `clock_uncertainty_ms` |

**Conclusion:** no new contract version is required. The firmware mapping is in
`iot/firmware/components/nasj_motion/include/nasj_motion/contract_mapping.hpp` and is tested.

## Optional 1.2.0 (not prepared as a release)
Adding `sustained_activity` to `reminder_reason` would make summaries and analytics more precise.
Under the README rules it is a **minor** change only "behind a declared capability": 1.1.0
consumers validate the enum strictly and would reject the event as `schema_invalid`. If accepted,
the release needs, in the docs repository first (ADR 0001):

1. `v1/device-event.schema.json` (and accepted-event, which embeds it): add the enum member;
   bump `wire_versions.device_event`/`accepted_event` to `1.2.0`; regenerate `manifest.json`
   with `scripts/build_manifest.py`.
2. Capability: settings or device-status field `supported_reminder_reasons`; the server accepts
   `sustained_activity` only from devices registered with it, and the device falls back to
   `unknown` otherwise. 1.1.0 servers keep rejecting it, which is the intended safe failure.
3. Fixtures: one valid `reminder_issued` with the new reason; one invalid case where a 1.1.0
   event declares it; a digest fixture so JCS parity covers it.
4. Cross-language tests: website TypeScript validator, AI backend Pydantic model and
   `verify_wellness_contracts.py`, IoT simulator `verify-contracts.mjs` and C++
   `test_wellness_contract.cpp` (serializer with the new reason), each vendoring 1.2.0.
5. Summary semantics unchanged (reasons are not aggregated), so no aggregation golden changes.

Until then every producer uses `unknown`, and `inactivity` must not be used for this trigger.

## Consequences
- The firmware and simulator agree on reminder semantics now (shared parity scenarios), without a
  wire change or a cross-repository release.
- The reason field carries less information than it could; that is visible and reversible.
