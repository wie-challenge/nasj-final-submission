# NASJ wellness operational progress

> **Historical.** The device integration described here was removed on 10 December 2026. See the
> [wearable boundary](../05-iot/wearable-overview.md).

Updated 2026-12-07 from local feature-branch evidence. This tracker distinguishes implemented
software from external qualification. No production migrations, physical collection, model
activation, or deployment are authorized by these synthetic checks.

## Website milestones

| Milestone | Status | Evidence or remaining gate |
|---|---|---|
| W0 — protected wearer API | Complete on main | Existing authentication, CSRF, private/no-store, strict schemas, wearer self-access and physical-ingestion rejection. |
| W1 — canonical contract 1.1.0 | Complete on main | Shared fixtures and aggregation goldens pass in website, AI and IoT consumers. ADR 0013 remains proposed: confirm owner acceptance of mapping sustained-activity reminders to `unknown` in 1.1.0 and deferring `sustained_activity` to a possible 1.2.0. |
| W2 — persistent data | Locally and hosted database-qualified | Additive Prisma migration, device/wearer relations, separate consent history, events/quarantine, summaries, privacy requests. All 229 integration scenarios passed against disposable PostgreSQL 16.11 and 17.7 locally and in hosted CI; migration checks confirmed prior rows preserved. Production migration is gated. |
| W3 — authenticated simulator ingestion | Locally and hosted application-qualified | Single-use pairing, scrypt verifier, bearer authentication, server-derived wearer/provenance, batch limits, rate protection, idempotency/quarantine and committed acknowledgments. Integration checks cover valid/invalid credentials, challenge replay, retries, out-of-order sequence, conflict quarantine, revocation, consent withdrawal and wearer/admin isolation. Physical source remains disabled. |
| W4 — durable processing | Locally and hosted database-qualified | Existing NestJS outbox and TypeScript processor, retry/recovery, versioned persisted daily summaries; weekly aggregation is on-demand from indexed event history. Existing killed-worker/restart outbox integration scenarios pass; delayed jobs after deletion do not recreate records. |
| W5 — private dashboard and connected synthetic E2E | Hosted qualification passed | FR/EN/AR including RTL, empty states, device/consent/privacy controls and connected simulator-to-browser E2E. Website CI run [47833933557](https://github.com/wie-challenge/website/actions/runs/47833933557) passed with the vendored, checksum-verified IoT simulator snapshot; no private IoT checkout is required. The test sends synthetic events through authenticated API, PostgreSQL and the TypeScript worker into the private dashboard. |
| W6 — firmware networking and physical qualification | Partial; blocked on interface and hardware prerequisites | Simulator reports aggregate transfer metrics and hosted ESP32-S3 target builds pass. Dedicated IRAM is 16,383/16,384 B (one byte free) in the core and Wi-Fi probe; that is a real section limit, not a false combined-memory report. The Wi-Fi probe links with Wi-Fi IRAM speed options disabled and uses 85,400/341,760 B DIRAM, but does not qualify TLS/runtime heap. No qualified HTTPS/TLS adapter, physical bring-up, NVS/flash encryption, device-bearer settings/re-pair API, or board validation. |
| W7 — controlled production rollout | Not authorized | Requires reviewed/green PRs, approved retention and consent governance, production migration plan/authorization, physical/model decisions, and successful production deployment qualification. |

## MLOps milestones

| Milestone | Status | Evidence or remaining gate |
|---|---|---|
| M01 — dataset integrity | Implemented on feature branch | WISDM and PPG-DaLiA raw archive hashes match existing immutable processed manifests; mismatches reject. |
| M02 — clean-checkout reproducibility | Local artifact-backed qualification passed; hosted retrieval remains partial | Allowlisted SHA-256 bundle installer and manual artifact-backed CI job implemented. The local immutable-artifact bundle passed 30/30 artifact-dependent tests (evidence: `docs/evidence/wellness-qualification-local-2026-12-07.json` on AI PR #10). Python 3.12/3.14 CI passes; hosted artifact qualification remains skipped until a trusted durable HTTPS artifact URL and release digest are configured. |
| M03 — MLflow restore | Complete from prior isolated evidence | 4 experiments, 52 runs, 2 registered models, 2 aliases and 254 artifact files; sanitized evidence retained. No repeat restore needed. |
| M04 — qualification policy | Proposed only | Thresholds remain null/unaccepted; independent artisan activity evaluation protocol needed. No model promotion. |
| M05 — activation and rollback | Verified on main; feature-branch requalification evidence | Isolated test-key lifecycle tests cover signatures, tampering, compatibility, disable, fallback and rollback. Current TinyML model remains unapproved. |
| M06 — monitoring | Partial | Website emits aggregate simulator/outbox/processing/sensor status and alerts; AI branch adds a privacy-safe evaluator and synthetic tests. No approved model is active; no live drift claim. |

## Decisions awaiting owner or reviewer

- **ADR 0012:** accept the proposed rule that operational daily/weekly summaries stay in TypeScript
  and no Python wellness worker is added until an approved server-side workload is justified.
- **ADR 0013:** accept the 1.1.0 mapping of a sustained-activity reminder to `unknown`; decide
  whether a future 1.2.0 capability-gated `sustained_activity` reason is worth a contract release.
- **Data governance:** approve retention periods and the consent/collection policy before real
  wearer data is collected. Current retention rows remain proposed.
- **Model owner:** review/accept qualification thresholds and provide an independent representative
  artisan activity set. No current model has qualification approval.

## Current connected acceptance evidence

Use the current PR commit and CI result as the hosted gate. The latest successful local browser
run exercised the real external simulator process, authenticated pairing and transfer, PostgreSQL
persistence, the TypeScript worker, and the Arabic mobile dashboard using synthetic events. It
recorded 260 accepted events in 9 HTTP batches, zero delivery failures and retries, a persisted
summary, 209 ms mean and 288 ms maximum request duration, a 2,823 ms mean processing delay, a
3,229 ms maximum delay, a 3,221 ms worker drain, a 18,353,299-byte disposable database, and
62,896 KiB API RSS. The simulator reported 2,043 ms elapsed; its wrapper measured 2,427 ms.
These are local synthetic-run measurements, not production capacity claims. The E2E attached
database persistence, processing delay and resource evidence and saved the Arabic mobile screenshot
in `test-results/wellness-authenticated-wel-75093--and-supports-RTL-on-mobile/`.

## External blockers and rollout gates

- Website, AI, IoT and deployment changes have pushed feature branches and draft PRs. Website
  quality, build, audit, SAST, infrastructure validation, PostgreSQL 16/17 checks and hosted
  connected browser E2E pass; the E2E uses the vendored checksum-verified simulator snapshot. AI Python 3.12/3.14 checks and
  IoT host/simulator/ESP32-S3 target checks pass. The artifact-backed AI qualification is skipped
  until its trusted bundle source is configured. The feature branches are not merged by this work.
- The production deploy workflow failed in its pinned SSH deploy step. The retained protected log
  only records `DEPLOY_FAILED`; it does not establish a precise root cause. New diagnostics improve
  failure localization but do not prove the original cause was fixed.
- ESP32-S3 dedicated IRAM was reported at 16,383/16,384 bytes. No networking was added because the
  current 24 KiB NVS partition has no encryption, the API lacks a dedicated device settings/re-pair
  route, and physical hardware/TLS endpoint qualification is unavailable.
- M02's artifact-backed tests passed locally from a SHA-256 recorded temporary bundle. The GitHub
  artifact-backed job still needs a maintainer-provided durable HTTPS source and trusted digest.
- M04 needs owner acceptance and an independent representative artisan activity dataset.
- Operational TinyML/Kumo use, real-data retention periods, physical telemetry and production
  database migrations each require their own qualification and explicit authorization.
