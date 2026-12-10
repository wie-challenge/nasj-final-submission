# Deployment availability correction qualification

Status: **synthetic AI-P2 capacity matrix verified; production installation of this disposable prototype remains unqualified**. See [AI-P2.1 executable prototype evidence](ai-p2.1-executable-prototype-evidence.md) for earlier fault results.

This workstream is separate from website PR #270 and AI backend PR #3. The production
`scripts/deploy/deploy.sh`, D5 artifact/attestation verification, release authorization,
migration approval, backup hook, and automatic CD remain unchanged. The matrix pass does
not qualify this staging-only prototype for production installation. Do not install it on
FelCloud; require independent review, production-specific design and completion of the
remaining stream and worker-handover safety checks first.

## Root cause

The accepted matched run used the same deployment and backup without assistant load and
still recorded 4 failed API readiness probes and 1 failed website probe. Failures occurred
during API restart. This points to the existing stop-then-start cutover as a contributor;
it does not establish that the assistant or its resources caused the failures. The prior
measurements used a synthetic website fixture and a single run per scenario, so they do
not qualify either the website or a correction.

## Prototype architecture

Keep the current systemd, Nginx, versioned release directories, and D5 artifact flow.
After the normal D5 process has independently verified the exact artifact, provenance,
authorization, schema compatibility, and any required verified backup/migration approval:

1. Under the existing deployment lock, select the inactive slot (blue/green) and allocate
   private API and web ports. Start both candidate services from the immutable release;
   leave current Nginx routes and the old services untouched.
2. Poll candidate API readiness (including PostgreSQL) and web readiness on loopback.
   Reject a candidate that does not become ready before the fixed deadline.
3. Prepare an Nginx route include for both candidate ports. Atomically switch the include
   symlink, run `nginx -t`, and restore the old include if validation fails.
4. Reload Nginx gracefully only after explicit release authorization and candidate
   readiness. Verify public web and API probes. On any failure, restore the prior include,
   validate it, reload, and verify the previous release.
5. Stop the single worker before changing its release, then start and verify exactly one
   worker after the traffic switch. Do not start a second worker during candidate warmup.
6. Keep old API/web services alive until Nginx's pre-reload worker PIDs have exited or a
   bounded drain deadline expires. On drain timeout, preserve both releases and require
   operator review; do not force-kill active streams. Retain the prior release for rollback.

The deployment state must be durable before each externally visible transition. On restart,
the recovery unit takes the deployment lock, inspects the recorded phase and live Nginx
route, and either finishes verification or restores the last known-good route. Ambiguous
state fails closed for subsequent deployments. No database rollback is attempted. Schema
changes must remain expand-contract compatible with both releases; migrations keep the D5
authorization and fresh backup gates.

The executable prototype uses one-shot recovery on boot, regenerates volatile slot
environment files from retained immutable releases, and keeps old API/web units until old
Nginx worker PIDs exit or the bounded drain deadline expires. The final AI-P2 matrix
completed all 150 assistant streams in each accepted assistant deployment/backup trial.
Rollback evidence also contains one stream that crossed a route switch and finished. It does
not establish a distribution of long-stream drain times or behavior at the 30-second boundary;
those production-relevant limits remain open.

## Capacity decision

Do not infer that two simultaneous application releases fit FelCloud from the initial
2-vCPU, 3,936-MiB trial. That initial campaign had one matched baseline and only a small
number of cutover/fault runs. The final synthetic matrix later established its pinned
candidate's capacity gates, but does not establish production capacity or fault tolerance.
See the final dated status below; do not generalize it to another artifact, database, host,
provider, or workload.
If measured overlap exceeds the safety reserve, evaluate serial prewarming of static web
assets, deferring the worker restart until after route verification, or a short bounded
maintenance cutover with a readiness-preserving edge response. None is qualified here.

## Required qualification and report

Use one disposable Ubuntu 24.04 guest with 2 vCPU and 3,936 MiB RAM, the same database
snapshot, request mix/rate, backup operation, load duration, and warmup for all scenarios.
Collect five trials each for steady website, steady website plus assistant load, deployment
and backup without assistant load, and deployment/backup plus assistant load. Restore the
same pinned synthetic PostgreSQL fixture before every comparable trial. Preserve the
original zero-failed-readiness, zero-OOM, zero-failed-PostgreSQL-probe, verified-backup/
restore, and website-p95-within-10%-of-matched-baseline gates. Do not average away a failed
trial.

For the current synthetic navigation mix, keep scheduled request arrivals and the six test
actors fixed. Public homepage requests use a separate bounded queue and carry no actor cookie;
they do not acquire an authenticated actor lock. Authenticated endpoints and assistant
requests retain per-actor serialization. Do not change offered rate, routes, deadlines, or
accounting to improve a latency result. Record scheduled-arrival-to-completion latency,
driver queue wait, HTTP time to response headers, HTTP body time, and per-route p50/p95/p99.
Keep scheduled-arrival-to-completion latency as the acceptance metric.

Each trial must include website p50/p95/p99, readiness failures and exact cutover duration,
stream completions/interruption, PostgreSQL latency/connections, CPU, memory and I/O
pressure, queue depth/oldest age, broker/worker usage, backup and isolated restore result.
Report the assistant increment against the matching deployment-and-backup control.

The five-second 25 ms cutover number is an exploratory diagnostic only. It does not replace
the 10% full-window p95 gate or retroactively qualify a trial. Report aligned five-second
route distributions separately and retain the raw request rows and phase telemetry.

Fault injection must cover API/web startup and readiness, invalid Nginx config, process
interruption at every persisted phase, long-running streams, worker singleton ownership,
duplicate/stale artifact, automatic rollback, reboot recovery, migration authorization,
backup-hook failure, resource exhaustion, and known-good accessibility. Record raw per-trial
data and exact source/artifact digests. Hosted CI must run on the dedicated availability
branch; it does not replace guest qualification.

## Runbook boundary

AI provisioning remains synthetic only. Keep `ASSISTANT_LIVE_ENABLED=false`, keep
`INFRA_WORKFLOW_ENABLED` unset, leave D6 unmerged, and do not provision RabbitMQ in
production or choose an inference provider. The synthetic AI-P2 capacity matrix is verified;
production approval remains separate and pending. Do not mix deployment helpers into PR #270
or PR #3.

## Final synthetic matrix status — 2026-12-02

The accepted matrix has exactly five unique passing runs in each scenario: steady without
assistant, steady with assistant, deployment/backup without assistant, and deployment/backup
with assistant. Raw evidence was reconciled by run ID so the steady-assistant replicate used
as a matched control is counted once. All 20 accepted runs account for 10,800/10,800 requests
at 36 requests/s over 300 seconds, with zero errors, drops, cancellations, API/web readiness
failures or PostgreSQL probe failures. Each of the five assistant deployment/backup runs
completed 150/150 streams. All ten deployment/backup runs have matching, independently
verified release-bound off-host receipts and pass the matched website p95 limit of 10%.

The final no-assistant replicate 3 retry measured 10.71 ms website p95 against its 11.03 ms
matched control (−2.90%); its matching off-host backup lifecycle took 20 seconds. Two prior
attempts failed the p95 gate under documented host CPU steal and remain recorded as failures.
The 300-second method and 10% limit were unchanged.

The final integration used website candidate source
`873c90a456f67da559a178a67222be123764de49`, AI backend
`cf5210ffb35573ae0b72f419e72ac6c1ab699311`, controller branch revision
`89f566881874d8981039da872ef01020531b1a2b`, and workload-driver SHA-256
`cd6012c77986ec0e94a57b1b5c6f3840e1eebe4ff6264d34c2b4e459712eef5a`. Validation-only
PR #286 head `9b727cec3480f5c2ce45cb1995e09afc947e5adc` passed hosted CI run
`46903691177`; release and deploy jobs were skipped. Raw matrix files and per-trial receipts
remain in the private qualification evidence directory.

This closes the synthetic AI-P2 capacity matrix, not production authorization. Migration
approval rejection and the approved synthetic migration with its matching backup receipt
were exercised, as were independent restore and rollback gates. Earlier disposable evidence
covers boot recovery, readiness failure, invalid Nginx configuration, replay rejection and
lock behavior. Remaining production gates include broader long-stream rollback-boundary
coverage, a singleton worker handover with an in-flight job, production-specific fault
review, and a green standalone CI run for PR #284. Its recorded audit failure is the critical
`cross-spawn` advisory still present on its base branch; the separate remediation is PR #285
at `873c90a456f67da559a178a67222be123764de49`. Keep the PRs independent and keep PR #286
validation-only.

## P5.2B recovery integration and installation boundary

The production package draft is in `infrastructure/production/blue-green/`. Validate
its file set without installing anything with:

```bash
infrastructure/production/blue-green/install.sh --check-package
```

The installer requires an existing D5 layout, D5's exclusive lock, no pending deployment
or migration, active and previous release pointers, secure D5 directory modes, free slot
ports, and storage/inode headroom. Its journaled package transaction now includes the
updated D5 deployment helper, activation and recovery executables, transaction utility,
configuration and systemd units. Package rollback preserves previous file ownership and
permissions. The recovery systemd unit is enabled only after package validation and
transaction commit; installation does not start services, change active routing, or select
blue-green. The D5 default remains `native`, and `p4_complete=false` still blocks blue-green
activation finalization.

At startup, recovery runs after `network.target` and before Nginx. It takes D5's existing
deployment lock, first resolves the package installation journal, then reconciles D5's
pending deployment using the authorized release identity, actual route, private readiness,
worker ownership, migration/backup fields and D5 current/previous pointers. Failed or
ambiguous checks retain the pending transaction. A blue-green failure in D5 leaves that
transaction for this recovery path rather than running the native rollback against a
different routing mechanism.

P5.2B regression evidence is local and simulated: mocked services exercise phase recovery,
route/pointer reconciliation, lock and authorization failures, installation-journal
coordination, reload and drain failure, and idempotent repeat. It is not a reboot or guest
qualification result. No P5.3 scope has been specified in this workstream. P6 must run the
package and fault matrix on an isolated production-equivalent guest, including actual
reboot/crash recovery, long streams, worker handover with in-flight jobs, migrations,
installation rollback and replay. Production installation and blue-green activation remain
unauthorized; do not activate D6 or change production deployment settings before separate
approval.
