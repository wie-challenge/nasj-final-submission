# ADR 0006: Deterministic dedup with an RFC 8785 canonical digest

Status: accepted (W1)

## Context
The legacy implementations hashed `JSON.stringify`/`json.dumps` output. Those encodings are
not guaranteed to agree, and neither scoped identity to a boot.

## Decision
- Identity: `(device_id, boot_id, event_id)`; server dedup key adds node and authorized wearer.
- Digest: RFC 8785 JCS over the device event excluding `received_at`, SHA-256.
- Digest-relevant values exclude floats (the wire carries none), server-owned fields and
  transport-only `received_at`.
- Identical duplicates are ignored; conflicting duplicates quarantine **all** copies of that
  id for the batch; accepted events are sorted by `(occurred_at, device_seq, event_id)`.
- Results use the `processing-result` contract with fixed reason codes.
- Durable enforcement is deferred to W2/W3.

## Consequences
- Cross-language digest fixtures gate the implementation.
- No silent winner for conflicts; data quality is reported.
- W1 is idempotent within a batch, not yet across processes.
