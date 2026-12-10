# Deduplication specification

## Identity scope

A device event is identified by `(device_id, boot_id, event_id)`. `event_id` alone is unique
only within one boot; the server MUST NOT merge across devices or boots on `event_id` alone.
Once accepted, the server assigns `accepted_event_id` and the dedup key
`(server.node_id, server.wearer_ref, event.event.device.device_id, event.event.boot_id,
event.event.event_id)`; the latter is what a future durable store (W2/W3) enforces.

Within an offline batch, deduplication uses the full `(device_id, boot_id, event_id)` tuple.
Identical event identifiers from another device or boot are independent events.

## Canonical payload and digest

- Input: the **device event** object (`event`, not the wrapper).
- Removed before hashing: `received_at` (transport metadata) only.
- Serialization: RFC 8785 JSON Canonicalization Scheme (JCS). Object members sorted by UTF-16
  code units, no insignificant whitespace, ES-style number serialization, UTF-8 output.
- Digest: `sha256(utf8(jcs(event)))`, lowercase hex, algorithm name `jcs-sha256`.
- Digest-relevant values are strings, booleans, null, safe integers and containers of them.
  The wire contract deliberately carries **no floating point**: confidence is integer basis
  points (`confidence_bp`) and sample rates are integer hertz. Every device event is therefore
  digest-safe by construction. Adding a float field is a major change or must be encoded as an
  integer; the digest algorithm is versioned (`jcs-sha256`).
- Server fields are not part of the device event schema and are never hashed. `extensions`
  values are included in the digest and JCS sorts their keys; extension values never affect
  identity authorization or summary metrics. The server recomputes the digest after validation.

## Algorithm (deterministic, order-independent result)

Given a list of events for one identity scope:

1. Validate schema and semantics. Invalid events are rejected, never deduplicated.
2. Compute `digest` for each event.
3. Maintain `seen: (device_id, boot_id, event_id) -> (event, digest)` and a matching
   `conflicted` set.
4. For each event in arrival order:
   - If `event_id` is in `conflicted`: emit `conflict_quarantined` with
     `conflicting_payload_already_quarantined`.
   - Else if `event_id` is in `seen`:
     - identical digest → emit `duplicate_ignored` (`duplicate_identical`), keep the first.
     - different digest → remove the first from `seen`, add to `conflicted`, emit
       `conflict_quarantined` (`conflicting_payload`). **No copy is accepted**, so the conflict
       cannot silently pick a winner.
   - Else accept and remember.
5. Accepted events are sorted by `(occurred_at, device_seq, event_id)`; ties are stable and
   never resolved by arrival order.
6. A conflicting `event_id` stays quarantined for the batch; later identical copies are not
   re-admitted.

## Out-of-order, gaps and clock uncertainty

- Arrival order has no semantic meaning beyond tie-breaking the duplicate decision.
- Sequence gaps (`device_seq` greater than expected for the boot) are recorded as
  `sequence_gap` diagnostics; they never create synthetic events and never stop aggregation.
  Sequence numbers are monotonic at the producer, but arrival order can be out of order during
  reconnect or offline replay. Consumers sort before sequence-gap analysis and never reject an
  otherwise valid event solely because it arrived out of order.
- `clock_uncertainty_ms` is carried through. An event whose uncertainty exceeds the day
  boundary may be classified into the adjacent local day; summaries count it in the day
  `occurred_at` falls into and expose `sync_status`/`data_completeness`, they do not guess.
- Reuse of a sequence number for a different event within one boot is a producer integrity
  error. The server records it as a conflict; a new boot establishes a separate sequence.

## Idempotency and durability

Processing an identical event twice is idempotent: the second produces
`duplicate_ignored` and changes no accepted state or summary. Durable dedup storage,
cross-batch conflict tables and retention are **deferred to W2/W3**; W1 provides the
deterministic functions, the processing-result contract and cross-language fixtures.
