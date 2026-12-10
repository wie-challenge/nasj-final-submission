# ADR 0005: Occurrence time, server time, boot-scoped sequence, half-open intervals

Status: accepted (W1)

## Context
Devices have unreliable clocks, reboot, replay offline batches and may lose samples.

## Decision
- `occurred_at` is the device claim; device `received_at` is transport metadata;
  `server.received_at`/`accepted_at` are server clocks. They are never interchangeable.
- `device_seq` is monotonic per `(device_id, boot_id)`. A new boot starts a new `boot_id`.
- `monotonic_ms` is only meaningful with `boot_id`.
- `clock_uncertainty_ms` is carried, never hidden.
- Intervals are half-open `[start, end)`; clipping to local days preserves that.
- Missing data is `null`/absent, never zero.

## Consequences
- Replay after reboot is representable without false duplicate/sequence errors.
- Summaries attribute events to the day of `occurred_at`; uncertainty is visible instead of
  guessed.
- C++ uses `int64_t`; JSON numbers stay within the safe integer range.
