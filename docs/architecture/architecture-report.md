# NASJ Production Architecture and Security Report

**Version:** 1.1  
**Review date:** 10 December 2026  
**Scope:** Production deployment architecture, release security, qualification evidence and operational limits

| Revision | Date | Change |
|---|---|---|
| 1.0 | 4 December 2026 | Source deployment and CI/CD report |
| 1.1 | 10 December 2026 | Reorganized architecture, updated evidence status, separated operator procedures and added diagrams and measurement figures |

## 1. Executive summary

NASJ has separate release pipelines for its website and Python AI worker. The website uses Nginx, native systemd services and blue-green activation on a single VPS. The AI pipeline builds a versioned release, signs a release assertion with Ed25519, and installs it through a restricted SSH path. PostgreSQL and RabbitMQ remain private services on the host.

Public GitHub records show successful website workflow runs for pull requests #294 and #295. Both runs list a deployment job; run #294 lists 1 minute 41 seconds and run #295 lists 1 minute 3 seconds. Those runs predate the reviewed 9 December `origin/main` workflow, which adds migration inspection and a conditional reviewer approval gate. They do not validate that later gate. The private AI Actions runs could not be opened for this review, so the reported AI deployment result remains historical evidence rather than an independently checked run result.

Qualification records demonstrate blue-green activation, recovery and replay rejection on isolated guests. They do not establish the current state of the production host. No live host inspection was available, so capacity figures, service health and backup freshness below are dated observations or reports, not current telemetry.

## 2. Evidence and validation method

This report distinguishes four kinds of evidence:

| Label | Meaning |
|---|---|
| Repository implementation | Present in the reviewed workflow, service definition, deployment code or runbook |
| Historical operational record | A dated run or host observation recorded in the supplied report or archive |
| Qualification evidence | A controlled test on an isolated guest or fixture; it does not prove production state |
| Roadmap | A recommendation that is not represented as an implemented control |

The website source reviewed was the locally available `origin/main` reference at `1e043ff` (9 December); the AI backend source was `origin/main` at `b1f53e2`. The checked-out website branch differs substantially from `origin/main`, so workflow claims use the main snapshot. The public run pages for website runs [47361465215](https://github.com/wie-challenge/website/actions/runs/47361465215) and [47370301726](https://github.com/wie-challenge/website/actions/runs/47370301726) show overall success and list their release and deployment jobs. Their detailed logs require sign-in. A 4 December readiness report says production rollout was not authorized and no production change had been made; it does not reconcile those later run pages. This report records the successful workflow status without treating it as proof of current host health. The AI run pages were not accessible.

The source report’s deployment timings and memory comparison are retained below, but matching raw probe and host snapshots were not found in the reviewed tracked files. They are therefore marked historical and not independently recalculated. The archived replay-validation bundle passed its included SHA-256 checks. A separate qualification summary still labels the same stage as pending; this status conflict is recorded rather than silently resolved.

## 3. Infrastructure architecture

The reviewed design places public HTTPS traffic at Nginx. Nginx routes to one active website slot. The web application and API use PostgreSQL; a single application worker processes background jobs. The Python worker consumes from RabbitMQ, which is configured for local communication. Monitoring checks service readiness and public HTTPS. Scheduled backups write encrypted database archives to local storage and create an off-host recovery point.

The website and AI backend release independently. Both use restricted deployment identities and host-side controllers. The host is a single failure domain; blue-green slots reduce application cutover risk but do not provide host-level high availability.

![Figure 1. Production architecture. Public requests reach the active website slot; separate restricted SSH identities deliver website and AI releases. The AI controller has its own lock and coordinates through a read lock on the website deployment lock.](../diagrams/png/01-architecture.png)

## 4. Technology choices and trade-offs

No architecture decision records documenting a comparison of alternatives were found in the reviewed deployment sources. The rationales below summarize recorded implementation reasons and, where marked, are retrospective. They do not claim that undocumented alternatives were formally evaluated.

| Decision | Rationale and benefit | Trade-off and remaining risk |
|---|---|---|
| Native systemd services | Reuses the host’s service manager and keeps the production stack small. The source report cites limited host capacity. | Service placement and host recovery remain tied to one VPS; complete rebuild automation is unfinished. |
| Single-host production | Keeps PostgreSQL, RabbitMQ and application services together with a short operational path. | A host or provider outage affects all services. No host-level failover is configured. |
| Separate website and AI pipelines | Lets the Python worker change without rebuilding the website. | Two release contracts and credentials need separate ownership and review. |
| Website blue-green activation | Prepares the inactive slot, checks readiness, changes Nginx routing and retains a previous release. | Database compatibility and singleton worker handover remain cutover constraints. |
| Atomic AI release pointer | Installs an immutable release and changes the `current` pointer as one filesystem operation. | The worker restarts after activation; requests in flight can be interrupted. |
| Deployment coordination | The website controller uses its deployment lock. The AI controller uses its own lock and coordinates through a read lock on the website lock. | Coordination depends on both helpers following the same locking contract; operators must not manage lock files by hand. |
| Migration compatibility gate | Migration names and checksums are compared with the deployed release; risky migrations require explicit approval and a fresh backup. | Schema changes still require operator judgment. Code rollback cannot reverse incompatible database changes. |
| Singleton application worker | A filesystem lock prevents both blue and green workers from owning the queue at once. | Worker handover can briefly delay background processing; interrupted handover needs recovery. |
| RabbitMQ isolation | Local binding and scoped virtual hosts limit network exposure and separate application use. | Broker health and disk alarms can block work even when application processes are running. |
| Artifact verification | Website delivery uses GitHub artifact attestations and exact digests. AI delivery uses a signed assertion and SHA-256 bundle digest. | The AI signature trusts the CI key and signing workflow; it is not equivalent to independent GitHub build provenance. |
| Restricted deployment access | Pinned SSH host identity, restricted accounts and root-owned controllers reduce access to the host. | A compromised deployment identity or privileged helper remains a high-impact risk. |
| Replay protection | Durable release claims reject a previously consumed artifact after it is no longer current. | Claims must be preserved during recovery; deleting them would weaken the control. |
| Off-host database recovery | Encrypted local backups are paired with a separate Neon recovery destination. | Database recovery does not rebuild the VPS. End-to-end RPO and RTO have not been measured. |

## 5. Continuous integration and delivery

### Website

Pull requests run quality, dependency, secret, SAST, workflow, application, integration, browser and infrastructure checks. A required gate blocks release creation when a mandatory check fails. A main-branch release packages the tested commit, checks the bundle against PostgreSQL’s production major version, publishes its digest and records GitHub attestations for the bundle and artifact binding.

When production delivery is enabled, the workflow verifies its SSH settings and pinned host key, fetches the exact artifact, checks the ZIP and bundle digests, then sends the release to the host controller. The current main workflow also supports migration inspection and, when configured and required, reviewer approval before activation. A post-deployment smoke job checks public readiness and the homepage.

![Figure 2. Website pipeline in the reviewed main workflow: pull requests stop after checks; a main-branch release passes migration inspection and any required reviewer approval before host verification, activation and a public smoke check.](../diagrams/png/02-website-pipeline-main-workflow.png)

### AI backend

The AI workflow checks Python 3.12 and 3.14, runs tests and static checks, audits dependencies, builds a wheel and packages a release with its source identity and protocol. The main-branch deployment job hashes the archive, builds a canonical assertion containing the repository, workflow, source revision, run and artifact identities, signs it with the Ed25519 CI key, and sends it over restricted SSH.

The host verifies the signature, digest, protocol, release identity and replay state before installing a release-specific Python environment. It switches the release pointer atomically, restarts the worker and checks its health. This pipeline uses a signed CI assertion; it does not produce the same GitHub attestation used by the website pipeline.

![Figure 3. AI backend release path: CI signs an assertion, the host verifies it, installs a release in a new directory, moves the current pointer and rolls back if health checks fail.](../diagrams/png/04-ai-release-path.png)

The AI Actions results cited in the source report were not accessible through the public run pages. The workflow is present in the reviewed main snapshot, but the reported successful production run could not be independently confirmed here.

## 6. Website activation and database protection

The controller prepares the inactive slot, checks private readiness and schema compatibility, then switches Nginx. It transfers ownership of the singleton worker, drains existing connections and commits release state only after the activation transaction succeeds. On failure, the controller restores the prior route and worker state. Operators must use the controller’s recovery path; they must not repoint links or remove pending transaction state manually.

The migration gate compares migration names and checksums with the active release. The workflow can require a reviewer approval tied to the exact candidate release and a fresh verified backup. Recovery distinguishes a migration that never started, one that rolled back, legitimate application writes after backup, a partial migration and a migration that completed before the deployment phase was recorded. The controller fails closed when it cannot determine the database state. It does not restore an older dump over live data as an automatic repair.

![Figure 4. Blue-green cutover state matrix. Public traffic stays on the old slot until step 4; worker ownership moves at step 5.](../diagrams/png/03-blue-green-cutover.png)

## 7. Security architecture

The controls form a layered delivery boundary. Website GitHub attestations bind the tested bundle and uploaded artifact to workflow evidence. The AI Ed25519 signature authenticates a canonical assertion issued by the trusted CI key; it does not independently prove every assertion field if the workflow or key is compromised.

![Figure 5. Trust models side by side. The website host checks GitHub's build identity; the AI host checks a local Ed25519 key and has no GitHub verification edge.](../diagrams/png/05-trust-models.png)

| Threat | Control and implementation | Validation evidence | Residual risk |
|---|---|---|---|
| Unreviewed or failing changes | Main-only release jobs and required CI gate | Workflow source; successful website runs | Repository branch-protection settings were not inspected. |
| Vulnerable dependencies or unsafe code | Dependency audits, Semgrep, Gitleaks, lint and tests | Website run pages list checks; AI checks are configured in source | A successful scan does not prove absence of vulnerabilities; private AI results were inaccessible. |
| Artifact substitution | Website bundle digest and GitHub attestations; AI SHA-256 and signed assertion | Website workflow source; guest artifact verification | Website trust depends on GitHub and configured verifier identity; AI signing depends on a long-lived CI key. |
| Unauthorized host access | Pinned host keys, restricted SSH identities and forced-command deployment paths | Workflow and runbook source; isolated authorization tests | Host account configuration and live access policy were not inspected. |
| Privilege escalation | Root-owned controllers and configuration; application services run without broad privileges | Service and deployment source; qualification notes | Controller parsing and sudo policy remain security-critical. |
| Network movement | RabbitMQ binds to loopback with separate virtual hosts and scoped users | Ansible configuration and deployment documentation | Host compromise still exposes local services. |
| Artifact replay | Durable claims bind release identity and digest; stale replays are rejected | SHA-verified isolated-guest replay record | Qualification summaries disagree about whether the stage was closed. |
| Migration damage | Checksum comparison, compatibility checks, backup gate and reviewer approval | Workflow and isolated migration recovery cases | Manual resolution may be required for partial DDL or incompatible schemas. |
| Database loss | Encrypted local archives plus off-host recovery receipts | Isolated restore records and backup configuration | No full-VPS restore drill or measured RPO/RTO. |
| Incomplete incident detection | Local health monitors check service, queue and public readiness signals | Timer and monitor definitions | External paging is not configured in the reviewed monitoring document. |

No ISO 27001, SOC 2, NIST or other compliance claim is made.

## 8. Testing and infrastructure validation

The qualification archive records isolated tests for blue-green activation, interrupted worker handover, route recovery, migration reconciliation, incompatible rollback rejection, low disk and inode guards, and release replay. The `STAGE_C_GENUINE_PASS` record shows a GitHub-attested candidate activated on an isolated guest, rolled back to its baseline, then rejected on replay. Its checksum manifest passes. It does not document a production activation. The 4 December runbook summary still describes this stage as pending an operator credential and migration approval, so the archive’s overall closure status is inconsistent.

The accepted concurrent workload qualification in the tracked operations record used five trials per scenario, 36 requests per second for 300 seconds, and reported no request errors or drops in the accepted matrix. The same record preserves earlier failed trials and states that the result does not authorize production installation or live inference. The automated fault-injection suite remains incomplete.

![Figure 6. Replay test on isolated guest 22234: release B was deployed, returned to A and rejected on redelivery while the saved claim remained unchanged.](../diagrams/png/06-replay-test.png)

![Figure 7. Failure response: stop delivery, capture evidence, recover through the supported path, verify and rearm only when the cause and recovery state are clear.](../diagrams/png/07-failure-response.png)

## 9. Performance and capacity

The source report gives the following historical deployment observations:

| Operation | Elapsed time | Observed interruption | Probe result |
|---|---:|---:|---|
| Native release | 40.98 s | 2.51 s | 12 of 174 probes returned HTTP 503 |
| Native to blue adoption | 5.22 s | 0.00 s | 23 of 23 probes succeeded |
| Blue to green release | 36.61 s | 0.00 s | 156 of 156 probes succeeded |
| Initial automatic website deployment job | 1 min 41 s | Not supplied | Public run #294 lists a successful workflow |
| Initial automatic AI deployment job | 22 s | Not supplied | Source report only; private Actions run unavailable |

The first three durations describe activation operations. The 1 minute 41 second website value is a GitHub job duration, not activation time. The AI value is an internally reported job duration. The source report says HTTPS readiness was sampled every 200 ms. A sample with no failed probes does not establish guaranteed zero downtime.

![Figure 8. HTTPS probe results across the three production switches, with deployment durations and the observed HTTP 503 responses.](../diagrams/png/08-probe-results.png)

![Figure 9. Historical deployment operation durations; the website job duration is shown separately.](figures/deployment-duration.png)

![Figure 10. Historical observed service interruptions. Zero means no failed probe was observed in that sample.](figures/observed-interruption.png)

The report records available RAM increasing from 2,347 MiB to 2,913 MiB after staging services were retired, a 566 MiB difference. It also reports a host inventory of 2 vCPUs, about 3.8 GiB RAM, no swap and about 77 GB of root storage. These figures have no raw host snapshot attached to this review and are not current telemetry.

![Figure 11. Reported available-memory snapshots before and after staging retirement.](figures/available-memory.png)

### CI/CD validation summary

| Pipeline evidence | Recorded result | Review status |
|---|---|---|
| Website run #294 | Overall success; 1:41 deployment job; source report records 13/13 jobs | Public run page confirms overall status and job listing; detailed logs and 13-job recount unavailable |
| Website run #295 | Overall success; 1:03 deployment job | Public run page confirms overall status; this predates the migration gate now present on main |
| AI initial deployment | 22-second job and successful activation in supplied report | Private Actions page unavailable; not independently checked |
| IoT firmware/simulator | CI workflow present in the reviewed repository | No production deployment target was identified |

### Capacity overview

| Resource | Reported or configured value | Evidence status |
|---|---:|---|
| Host CPU | 2 vCPU | Historical inventory; not live telemetry |
| Host memory | 3,914 MiB; no swap | Historical inventory; not live telemetry |
| Root storage | About 77 GB | Historical inventory; not live telemetry |
| RabbitMQ high-water mark | 480 MiB | Ansible default in reviewed main snapshot |
| RabbitMQ disk guard | 4 GB | Ansible default and deployment qualification record |
| AI worker limit | 256 MiB memory and 40% CPU quota | Source report provisioning snapshot; current host setting not inspected |
| Available memory after staging retirement | 2,347 to 2,913 MiB (+566 MiB) | Source report only; raw snapshots not found |

## 10. Monitoring, backups and operational reliability

The website monitor is reported to run every five minutes and check the active slot, private readiness and public HTTPS. The AI monitor is reported to run every minute and check the worker and queue. The API readiness endpoint confirms database reachability; it does not certify every integration or user journey. The reviewed monitoring guide describes local alerts but no external paging integration.

The backup service definition runs a nightly job at 02:00 UTC with a randomized delay of up to 15 minutes. The qualification records describe encrypted archives on a separate mounted volume on the same VPS, plus a Neon off-host recovery point. Restore checks were run against an isolated PostgreSQL instance. This protects database recovery but not the full host, broker, Nginx configuration or deployment state.

![Figure 12. Database backup flow: encrypted local storage, an off-host recovery point and an isolated restore check. Loss of the VPS requires rebuilding the host.](../diagrams/png/09-backup-and-recovery.png)

## 11. Limitations and roadmap

| Limitation | Impact / priority | Proposed mitigation |
|---|---|---|
| Single-host failure domain | High / P1 | Document and rehearse host replacement; introduce failover only when service objectives justify the added system. |
| Full-VPS recovery is untested | High / P1 | Rebuild the host from reviewed configuration, restore services and data, and record recovery time. |
| RPO and RTO are not measured end to end | High / P1 | Run scheduled recovery drills and publish measured recovery objectives. |
| AI signing key has no documented rotation governance | High / P1 | Define ownership, rotation, revocation and key-compromise response; consider managed signing keys. |
| AI worker restart can interrupt requests | Medium / P1 before live use | Add request draining or an overlap handover, then qualify it under load. |
| Automated fault-injection coverage is incomplete | Medium / P2 | Complete the controller fault suite and retain reproducible receipts. |
| Infrastructure as Code does not cover a complete host rebuild | Medium / P2 | Extend Ansible to cover production services, secrets references, recovery and drift checks. |
| Future AI workload capacity is unknown | Medium / P2 | Re-run matched capacity tests with production-sized models and measured resource limits. |
| Wellness and external inference are not qualified | High before feature launch / P1 | Keep live inference disabled until data, safety, privacy and failure behavior pass release gates. |
| Qualification status records conflict | Medium / P2 | Reconcile the guest Stage C pass record with the pending status summary and issue one dated closure record. |

## 12. Conclusion

NASJ has implemented independent release paths, controlled website cutover, release verification and database migration safeguards. Public records support successful website workflow deployments; isolated qualification records support specific recovery and replay controls. The available evidence does not establish current host health, private AI run outcomes, full-host recovery time or guaranteed zero interruption. Those limits should remain visible until the corresponding checks are repeated and recorded.

## 13. Technical evidence appendix

| Evidence | Source and interpretation |
|---|---|
| Website workflow design | `website/.github/workflows/ci.yml` at local `origin/main` snapshot `1e043ff`; includes release attestations, gated deployment and conditional migration approval. |
| Website run #294 | [GitHub Actions run 47361465215](https://github.com/wie-challenge/website/actions/runs/47361465215), push to main on 4 December; overall Success; deploy job listed at 1:41. |
| Website run #295 | [GitHub Actions run 47370301726](https://github.com/wie-challenge/website/actions/runs/47370301726), push to main on 4 December; overall Success; deploy job listed at 1:03. |
| AI workflow design | `ai-backend/.github/workflows/ci.yml` at local `origin/main` snapshot `b1f53e2`; current workflow matches the checked-out file. |
| AI deployment result | Supplied report cites run `47366957572` and a later run; private Actions pages were inaccessible, so results remain unverified here. |
| Replay validation | `.qualification.Do1qD0/p6.2-lifecycle-20261203/evidence/stage-c-genuine-22234/`; `SHA256SUMS` passes; guest activation, rollback and replay rejection are recorded. |
| Conflicting qualification status | `website/docs/deployment/P6-final-qualification-and-runbooks-2026-12-04.md` says the corresponding stage awaited an operator credential and migration approval. |
| Workload qualification | `website/docs/07-operations/nasj-ai-pilot-provisioning.md`; records the accepted 20-trial matrix and retains earlier failures and scope limits. |
| Backup and restore | `website/docs/07-operations/infrastructure-qualification.md`, deployment runbooks and Ansible backup service/timer definitions. These establish implemented configuration and isolated restore evidence, not full VPS recovery. |
