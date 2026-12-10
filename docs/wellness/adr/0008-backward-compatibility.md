# ADR 0008: Legacy `1.0.0` is adapted, never accepted as canonical

Status: accepted (W1)

## Context
Both legacy shapes claim `1.0.0` but differ in naming, required fields and summary metrics.
Silently accepting both would make every downstream check ambiguous.

## Decision
- Canonical wire version is `1.1.0`.
- Website legacy camelCase events are mapped at the contracts boundary; the API keeps serving
  the W0 DTOs.
- Python legacy snake_case models are mapped in `wellness.canonical.adapters`.
- Any event declaring an unsupported version is rejected with
  `reason_code=unsupported_version`.
- Dataset provenance is mapped: `synthetic→simulated`,
  `public_research/nasj_consented→research`.

## Consequences
- No consumer silently changes meaning on upgrade.
- Adapters are small, tested and deletable after the legacy DTOs are retired.
- A future removal of legacy types is a major contract event.
