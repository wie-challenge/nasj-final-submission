# ADR 0012: No Python wellness worker until it owns a justified workload

Status: proposed (W4) — needs reviewer acceptance

## Context
ADR 0007 made the website TypeScript module authoritative for daily and weekly summaries and
deferred a Python worker until a justified workload exists. The W4 brief allows a dedicated
Python worker only for justified workloads (signal quality, heavy feature extraction, approved
model inference, offline evaluation, anomaly research) and forbids a competing operational
value for any metric TypeScript owns.

Checked against the current repository implementations during final consolidation:
- Device events (contract 1.1.0) carry reminder, rest, availability, activity-estimate and sync
  events. They carry no raw IMU or physiological samples, and raw physiological collection is
  disabled by default.
- The bracelet firmware is IMU-only and runs the activity classifier on the device (ADR 0011).
- No model is approved for operational use. `activity-mlp-compact-l2-v1` is
  `development_only_unapproved`; statistical detectors and Kumo remain research-only. The
  earlier Phase 4B configuration used EDA; that is a property of that evaluated configuration,
  not a universal Kumo input requirement. The IMU-only Phase 2 compatibility result does not
  establish operational detection qualification.
- Ingestion outcomes (validation, identity, deduplication) must be decided before the API
  acknowledges a batch, so they belong to the NestJS ingestion transaction, not to an
  asynchronous worker.

The current wellness API implementation is not evidence of a deployed durable processing
topology: the service currently keeps simulator state in process memory, calculates summaries
in TypeScript, persists wearer settings through its existing database path, and returns
`503 PHYSICAL_INGESTION_DISABLED` for physical ingestion. The API's local outbox job handles
database-local records; it does not establish RabbitMQ-backed wellness processing. Reassess this
description against the implementation before any future topology decision.

## Decision
1. No Python wellness worker process, queue or systemd unit is justified. TypeScript remains the
   owner of daily and weekly summary calculations. This decision does not claim durable wellness
   event ingestion, RabbitMQ processing, or a production worker topology exists.
2. Python keeps offline ownership: dataset processing, training, evaluation, the parity goldens
   of ADR 0007, anomaly research and model release verification
   (`nasj_ai.mlops.release`, `nasj_ai.mlops.activation`).
3. A Python wellness worker may be proposed again only when **all** of these hold:
   - a model release verifies with `verify_release_for_activation` for target `python`
     and an intended use that needs server-side inference;
   - `nasj_ai.wellness.compatibility` reports the model compatible with a physically validated
     device;
   - the required input reaches the server under an approved consent and retention decision;
   - the workload's measured CPU and memory fit the production host next to existing services.
4. When proposed, the worker writes results only to its own versioned result type. It never
   writes daily or weekly summary values and never publishes on the Nasouj assistant queues.

## Consequences
- No second service re-derives TypeScript-owned metrics, and the VPS carries no idle ML runtime.
- The processing-result contract stays a server ingestion outcome; model outputs will need a
  new, separately versioned result schema when a worker is justified.
- The W4 brief's Python-worker items (systemd unit, broker topology, result persistence) are
  recorded as not started by decision, not as blocked by tooling.
