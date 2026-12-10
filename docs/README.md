# Documentation map

The single entry point for NASJ documentation. Each project keeps the documents that describe its own
code next to that code. This folder holds what spans projects: architecture, diagrams, the operations
runbook and the wellness contracts. Start from the [root README](../README.md) for the product summary.

## Read this first

1. [Root README](../README.md): what NASJ is, what is real versus simulated, how to run it.
2. [Production architecture and security report](architecture/architecture-report.md): design, trade-offs,
   evidence and its limits.
3. [Known limitations](../website/docs/00-project/scope-and-boundaries.md) and
   [remaining gaps](../website/docs/08-backlog-and-acceptance/known-gaps.md): what is deliberately not built.
4. [Kumo research handover](../ai-backend/docs/kumo-research-handover.md) and the
   [research paper](../ai-backend/research-paper/README.md): the ML and MLOps work and its honest conclusions.
5. [Competition package](../website/docs/competition/PHASE1_TECHNICAL_REPORT.md): report, track register and
   evidence register.

Every document carries its own date. A historical PASS describes the commit it was run against, not the
current one.

## Architecture and security

| Document | Use it for | As of |
|---|---|---|
| [Architecture and security report](architecture/architecture-report.md) | Production topology, CI/CD, release security, limits | v1.1, 10 Dec 2026 |
| [System overview](../website/docs/02-architecture/system-overview.md) | Components and request path of the website | see file |
| [API architecture](../website/docs/02-architecture/api-architecture.md) | Routes, CSRF, projections, replay contract | see file |
| [Authorization model](../website/docs/02-architecture/authorization-model.md) | Roles, permissions, tenant isolation | see file |
| [Database architecture](../website/docs/02-architecture/database-architecture.md) | Models, immutability, constraints | see file |
| [Security overview](../website/docs/06-security-and-governance/security-overview.md) | Controls and residual risks | see file |
| [Data retention and privacy operations](data-retention.md) | Purpose, access and proposed retention for each kind of data, and the privacy request workflow | see file |

Diagrams are PNGs with editable SVG sources in [`diagrams/svg`](diagrams/svg/):
[production architecture](diagrams/png/01-architecture.png),
[website CI/CD](diagrams/png/02-website-pipeline-main-workflow.png),
[blue-green cutover](diagrams/png/03-blue-green-cutover.png),
[AI backend release](diagrams/png/04-ai-release-path.png),
[trust models](diagrams/png/05-trust-models.png),
[replay test](diagrams/png/06-replay-test.png),
[failure response](diagrams/png/07-failure-response.png),
[production probe results](diagrams/png/08-probe-results.png),
[backup and recovery](diagrams/png/09-backup-and-recovery.png).

## Product and status

| Document | Use it for | As of |
|---|---|---|
| [Project overview](../website/docs/00-project/overview.md) | What the product does and who uses it | 1 Nov 2026 |
| [Implementation status](../website/docs/00-project/current-status.md) | Capability-by-capability status with evidence | 31 Oct 2026, with dated sections to 10 Dec 2026 |
| [Terminology](../website/docs/00-project/terminology.md) | RFQ, batch, payable, millime, synthetic | see file |
| [Wellness operational progress](../website/docs/00-project/wellness-operational-progress.md) | Historical: device integration it describes was removed on 10 Dec 2026 | 7 Dec 2026 |
| [Wearable boundary](../website/docs/05-iot/wearable-overview.md) | Simulated wellbeing readings; no device connection | see file |
| [Website documentation index](../website/docs/README.md) | All website documents by number | see file |

## Operations and deployment

| Document | Use it for | As of |
|---|---|---|
| [Operations runbook](operations/operations-runbook.md) | Inspect, deploy, roll back, back up, respond to incidents | v1.1, 10 Dec 2026 |
| [Deployment and recovery](../website/docs/07-operations/deployment.md) | Release procedure and activation limits | see file |
| [Operational runbooks](../website/docs/07-operations/operational-runbooks.md) | Backup, recovery and checks | see file |
| [Monitoring](../website/docs/07-operations/monitoring.md) | Health, logs, alerts | see file |
| [AI backend CI/CD runbook](../ai-backend/docs/ai-deployment-runbook.md) | Signed AI releases and rotation | see file |
| [Qualification reports](../website/docs/deployment/) | Dated blue-green and rollout qualification evidence (P0 to P6) | 3 to 4 Dec 2026 |
| [Performance profiles](../website/performance/README.md) | Thresholds and the isolated lab | see file |

## AI assistant, wellness, Kumo and MLOps

| Document | Use it for | As of |
|---|---|---|
| [AI documentation index](../ai-backend/docs/README.md) | Every AI backend document grouped by topic | see file |
| [Nasouj setup and boundaries](../website/docs/03-engineering/nasouj-assistant.md) | Website side of the assistant | see file |
| [Nasouj build plan](../ai-backend/docs/nasouj-assistant-plan.md) | Assistant design and milestones | see file |
| [MLOps guide](../ai-backend/docs/mlops.md) | Tracking, registry, release packages, activation, monitoring | see file |
| [Kumo and MLOps qualification status](../ai-backend/docs/kumo-mlops-qualification-2026-12-07.md) | Qualification outcome | 7 Dec 2026 |
| [Kumo research handover](../ai-backend/docs/kumo-research-handover.md) | K01 to K10 outcomes and the denied production activation | 8 Dec 2026 |
| [Research paper workspace](../ai-backend/research-paper/README.md) | Manuscript draft, evidence ledger, audits | draft |
| [Wellness contracts](wellness/README.md) | Canonical wire contract, ADRs, final release runbook | see file |

## Competition materials

[Technical report source](../website/docs/competition/PHASE1_TECHNICAL_REPORT.md) ·
[PDF](../website/output/pdf/PHASE1_TECHNICAL_REPORT.pdf) ·
[video storyboard](../website/docs/competition/PHASE1_VIDEO_STORYBOARD.md) ·
[submission checklist](../website/docs/competition/PHASE1_SUBMISSION_CHECKLIST.md) ·
[eligibility and track register](../website/docs/competition/ELIGIBILITY_AND_TRACK_REGISTER.md) ·
[citation and evidence register](../website/docs/competition/CITATION_AND_EVIDENCE_REGISTER.md) ·
[artifact validation](../website/docs/competition/ARTIFACT_VALIDATION.md).
These were prepared for Phase 1 on 27 and 28 October 2026.

## Where documents live

| Kind | Location |
|---|---|
| Cross-project architecture, runbook, diagrams, contracts | `docs/` (here) |
| Website product, engineering, security, operations | `website/docs/`, indexed by [its README](../website/docs/README.md) |
| AI, wellness, Kumo and MLOps | `ai-backend/docs/`, indexed by [its README](../ai-backend/docs/README.md) |
| Which file to trust for a topic | [Source of truth](../website/docs/documentation-maintenance/SOURCE_OF_TRUTH.md) |
| Where a new document belongs | [Conventions](../website/docs/documentation-maintenance/CONVENTIONS.md) |
| How this repository was assembled | [Provenance](PROVENANCE.md) |
