# ADR 0003: Versioned release, immutable manifest, vendored copies

Status: accepted (W1)

## Context
Runtime dependencies between sibling repositories are fragile and forbidden by the workspace
rules. Consumers still need an exact, auditable contract.

## Decision
- Contract release `1.1.0`; semver rules in `contracts/wellness/README.md`.
- `manifest.json` lists every schema and fixture with SHA-256 and is immutable.
- Each consumer vendors the files it uses under `contracts/wellness/v1/` and pins
  `WELLNESS_CONTRACT_RELEASE = "1.1.0"`.
- No runtime fetch, no sibling path import, no MLflow dependency, no mutable `main`.
- CI recomputes checksums and fails on drift.

## Consequences
- Upgrades are explicit commits that copy files and update the checksum manifest.
- Reproducible builds; a clean checkout needs no network or sibling repository.
- Slight duplication of small JSON/TS/Python/C++ files, accepted for isolation.
