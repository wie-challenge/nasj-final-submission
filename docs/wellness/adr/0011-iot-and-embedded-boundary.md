# ADR 0011: Canonical events at the simulator edge; no JSON engine on ESP32-S3

Status: accepted (W1)

## Context
The C++ firmware is a 40-sample, 6-channel, IMU-only TinyML pipeline with a Phase 6A reminder
stub. It has no JSON parser and no network transport. The TypeScript simulator models the
state machine and weekly counters.

## Decision
- The TypeScript simulator maps its transitions to canonical `device-event` JSON; it emits
  events with `provenance_claimed="simulated"`, firmware/model/build versions and
  `boot_id`/`sequence`.
- Host-side C++ tests serialize canonical events from fixed structs and compare exact bytes
  with the shared fixtures; they also assert enum vocabularies match the schema.
- No JSON Schema engine, JSON parser or network code is added to firmware.
- The embedded classifier vocabulary stays the four classes; `activity_estimate` mapping is
  host/simulator only until physical qualification.
- Reminder algorithms and the Phase 6A stub are unchanged; stillness does not become confirmed
  rest.

## Consequences
- Firmware remains small and deterministic; compatibility is proven on the host.
- The simulator is the only W1 IoT event producer.
- Physiological measurements remain out of scope for an IMU-only device.
