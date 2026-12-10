# ADR 0004: Three trust boundaries; client identity is a claim

Status: accepted (W1)

## Context
Legacy contracts accepted `wearerRef`/`wearer_ref`, consent and provenance from the caller.

## Decision
1. Device event: all fields untrusted; wearer is `wearer_ref_claimed`, provenance is
   `provenance_claimed`. Server fields are forbidden.
2. Accepted event: the server assigns `wearer_ref`, provenance, validation state, timestamps
   and digest after authentication/authorization.
3. Derived results: processing results and summaries are computed only from accepted events.

Consent is evaluated server-side from settings, never from an event payload. A physical event
whose identity claim is unverified is semantically invalid.

## Consequences
- Summaries and access control use `accepted-event.server.wearer_ref` only.
- Forging `server` inside a device payload fails schema validation.
- W1 adds no persistence, so accepted events are produced and verified in memory/tests.
