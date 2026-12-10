# ADR 0007: One authoritative implementation per environment; semantics owned by goldens

Status: accepted (W1)

## Context
Website TypeScript and AI backend Python both aggregate summaries with differences (distinct
counts, intervals, pending completeness, weekly coverage).

## Decision
- Semantics are specified in `v1/SUMMARY-SEMANTICS.md` and frozen by aggregation goldens.
- The website TypeScript canonical module is authoritative for live API/dashboard summaries;
  the legacy DTO functions delegate to it.
- The AI backend Python canonical module is authoritative for offline/dataset processing.
- No runtime service re-derives the other implementation's values.
- A dedicated Python worker is unnecessary in W1; revisit with persistence in W2.

## Consequences
- Both implementations must match every golden exactly.
- The W0 API surface and routes remain unchanged.
- Duplication is bounded to two offline/online environments with parity tests, not three
  divergent algorithms.
