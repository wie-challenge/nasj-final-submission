# NASJ wellness contracts

This directory is the **single source of truth** for the NASJ personal wellness wire
contract. The website, AI backend and IoT firmware/simulator repositories vendor the
versioned files under `wellness/v1/` at an exact contract release and verify them
against `v1/manifest.json`. No consumer reads this repository at runtime and no
consumer follows a mutable `main`.

## Contract release

| Item | Value |
| --- | --- |
| Contract | `nasj-wellness` |
| Release | `1.1.0` |
| Wire `event_schema_version` | `1.1.0` |
| Summary `summary_schema_version` | `1.1.0` |
| JSON Schema dialect | Draft 2020-12 |
| Digest algorithm | `jcs-sha256` (RFC 8785 canonical JSON, SHA-256) |
| Default time zone | `Africa/Tunis` |
| Status | W1 qualified contract, no persistence or transport |

`1.1.0` is a **new language-independent contract**, not the legacy website or AI
backend `1.0.0` shapes. Both legacy shapes are adapted at their repository boundary
(see `COMPATIBILITY.md`). A producer that emits the legacy shape without adaptation
is rejected with `reason_code=unsupported_version`.

## Inventory

| File | Purpose | Trust boundary |
| --- | --- | --- |
| `device-event.schema.json` | Event as submitted by a device or simulator | **Untrusted input** |
| `accepted-event.schema.json` | Device event + server-assigned identity, provenance, time and digest | **Server-owned** |
| `processing-result.schema.json` | Deterministic validation/dedup outcome for one event | **Derived result** |
| `daily-summary.schema.json` | Half-open local-day aggregates | **Derived result** |
| `weekly-summary.schema.json` | Calendar-week or rolling-window aggregates | **Derived result** |
| `device-status.schema.json` | Linkage and sensor status projection | **Server projection** |
| `settings.schema.json` | Wearer reminder settings and consent | **Wearer-owned input** |
| `manifest.json` | Immutable release manifest with SHA-256 for every file | Release metadata |
| `fixtures/` | Shared valid, invalid and aggregation goldens | Test data |
| `scripts/` | Dependency-free manifest builder and reference validator | Tooling |

## Three trust boundaries

1. **Device-submitted event** (`device-event`). Every value is a claim. `wearer_ref_claimed`,
   `provenance_claimed`, `occurred_at`, `device_seq`, `clock_uncertainty_ms` and the payload
   are untrusted. Server-owned members are forbidden by `additionalProperties: false`.
2. **Server-accepted event** (`accepted-event`). `server.*` is assigned after authentication,
   authorization, schema and semantic validation. The server re-evaluates the canonical digest;
   it never accepts a client digest. `server.wearer_ref` is the only wearer identity that
   summaries may use.
3. **Derived processing result** (`processing-result`, summaries). Computed deterministically
   from accepted events. A processing result is never fed back as an input event.

Physical ingestion remains disabled in W0/W1. The contract can express physical provenance,
but every shipped environment sets `physical_ingestion_enabled=false`, and a physical
`activity_estimate` is invalid by schema.

## Compatibility and versioning rules

- **Major** (`2.0.0`): removing/renaming a field, changing a unit, changing digest scope or
  changing summary semantics. Consumers must reject unknown majors.
- **Minor** (`1.x.0`): additive optional fields or new enum members behind a declared
  capability. Consumers must ignore unknown optional fields and preserve unknown `extensions`.
  A new event type is a minor change only when old consumers can safely drop the event.
- **Patch** (`1.1.x`): documentation and fixture corrections only; wire bytes do not change.
- Unknown top-level fields are rejected. Forward-compatible producer data belongs in
  `extensions`, whose unknown members consumers must ignore.
- Deprecation: mark the field in `v1/README.md`, keep it for one minor release, remove only in
  the next major. `manifest.json` records `deprecated` entries.
- Versions are immutable. Publishing a changed file under the same version is forbidden; the
  manifest checksum makes any such change detectable.

## Distribution

Each consumer vendors the release under a local `contracts/wellness/v1/` directory and commits
the files it uses. CI runs the repository's drift check, which recomputes SHA-256 for every
vendored file and compares it with the committed `manifest.json`. Consumers pin a contract
release in code (for example `WELLNESS_CONTRACT_RELEASE = '1.1.0'`) and fail startup/tests on a
mismatch. See `adr/0003-versioning-and-distribution.md` and
`adr/0009-drift-detection.md`.

## Regenerating and verifying

The tooling is dependency-free (Python standard library only), so it runs in any consumer CI
without installing packages.

```bash
# Regenerate fixtures and goldens (only when a fixture or schema actually changed).
python3 contracts/wellness/scripts/generate_goldens.py

# Rebuild the immutable manifest after any vendored file changes.
python3 contracts/wellness/scripts/build_manifest.py

# Fail if the committed manifest does not match the working tree.
python3 contracts/wellness/scripts/build_manifest.py --check

# Verify every file against the committed manifest (works on a vendored copy too).
python3 contracts/wellness/scripts/verify_manifest.py
python3 contracts/wellness/scripts/verify_manifest.py --root path/to/vendored/wellness

# Deterministically vendor the manifest artifact set into a consumer checkout.
python3 contracts/wellness/scripts/sync_contracts.py --dest path/to/consumer/contracts/wellness

# Validate all fixtures (schema, digest, dedup and aggregation parity).
python3 contracts/wellness/scripts/validate_fixtures.py
```

## Further reading

- `COMPATIBILITY.md` — audit of the existing website, AI backend and IoT shapes.
- `v1/README.md` — field-by-field semantics.
- `v1/DEDUPLICATION.md` — identity, canonical bytes and conflict rules.
- `v1/SUMMARY-SEMANTICS.md` — day/week boundaries, coverage and metric ownership.
- `adr/README.md` — numbered architecture records and their current statuses; proposed records
  require contract-owner/reviewer approval.
- `FINAL-RELEASE-OWNER-RUNBOOK.md` — current release boundary, evidence gaps and ordered owner
  actions for physical qualification and controlled release.

## Feature identifier map

Canonical feature identifiers are preserved in [`FEATURE-MAP.md`](FEATURE-MAP.md). In
particular, W01–W05 retain their existing meanings; W6 covers supporting device provisioning,
credentials, offline synchronization, networking and management; W7 is controlled rollout.
M01–M06 remain the existing MLOps workstreams. This map does not change released contract
semantics or authorize physical telemetry/model activation.
