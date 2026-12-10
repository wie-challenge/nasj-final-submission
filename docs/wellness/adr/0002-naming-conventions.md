# ADR 0002: snake_case on the wire, camelCase inside TypeScript

Status: accepted (W1)

## Context
The website uses camelCase JSON and TypeScript; the AI backend and IoT host tools use
snake_case. JSON Schema property names are part of the public contract.

## Decision
Canonical wire JSON is `snake_case`. TypeScript keeps camelCase domain types and converts at
the serializer boundary. Python and C++ use the wire names directly. Acronyms are not
screamed: `ms`, `hz`, `sha256` are lowercase suffixes.

## Consequences
- The website API can keep its W0 camelCase DTOs; the adapter is explicit and tested.
- One conversion point per TypeScript consumer; no ad-hoc rename maps.
- Unit-bearing names (`_ms`, `_hz`) make unit drift visible in review.
