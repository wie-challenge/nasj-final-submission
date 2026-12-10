# ADR 0010: No persistence, transport or worker in W1

Status: accepted (W1)

## Context
The roadmap separates contract definition from storage and ingestion infrastructure.
Introducing a queue, worker, MLflow or database now would expand the blast radius and couple
contract decisions to deployment choices.

## Decision
W1 delivers schemas, fixtures, adapters, deterministic functions and tests only.
No migration, no RabbitMQ wellness queue, no wellness worker, no MLflow/Kumo dependency, no
model retraining or promotion, no physical telemetry.

Durable dedup, cross-batch conflict storage, retention and offline ingestion are W2/W3.
The `processing-result` and `accepted-event` contracts are designed so those layers can be
added without a wire break.

## Consequences
- W1 can be reviewed and reverted independently of production data.
- W2 must implement durability behind the same deterministic functions.
- The Python worker question is re-evaluated when batch ingestion exists.
