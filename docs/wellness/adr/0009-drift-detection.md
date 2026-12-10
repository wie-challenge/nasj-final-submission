# ADR 0009: Checksum drift detection in every consumer CI

Status: accepted (W1)

## Context
Vendored copies can silently diverge from the canonical release.

## Decision
Each consumer commits `contracts/wellness/v1/manifest.json` and runs a dependency-free check
in its own CI:
- recompute SHA-256 for every vendored schema and fixture;
- compare with the manifest;
- assert the pinned release constant equals the manifest release;
- run the shared fixtures through the local validator and digest implementation.

The docs repository ships the same reference validator and manifest builder so the manifest
can be regenerated reproducibly from a clean checkout.

## Consequences
- Drift fails fast without network access or cross-repo checkout.
- A contract upgrade requires updating files and manifest together.
- CI cost is negligible (small JSON files).
