# NASJ AI pilot provisioning gate

This deployment-availability runbook supplements the synthetic AI pilot instructions. It
does not authorize production changes, live replies, or unattended AI deployment.

## Current decision

AI-P1 contract qualification and the synthetic AI-P2 capacity matrix are **verified**. The
20-trial matrix passed on its pinned website/backend/controller/workload inputs with five
valid trials per scenario. This does not qualify production installation or live inference.
Do not provision RabbitMQ or AI workers in production, enable `ASSISTANT_LIVE_ENABLED`, set
`INFRA_WORKFLOW_ENABLED`, merge D6, or select an inference provider without separate
approval.

## Historical exploratory evidence and production approval gates

Use the standalone [deployment availability qualification](deployment-availability-qualification.md)
workstream, [P2.1 prototype evidence](ai-p2.1-executable-prototype-evidence.md), and
[P2.2/P2.3 native qualification evidence](ai-p2.2-p2.3-native-qualification-evidence.md).
The executable prototype remains disposable and is not qualified for production installation.
The initial four native load cases described in the historical evidence failed their original
gates; those failures remain in the record. The later pinned 20-trial matrix is recorded in
the final qualification addendum below. The existing D5 attestation,
artifact digest, replay protection, exact-release
authorization, migration approval and verified backup requirements remain mandatory. A
blue-green prototype is not a replacement for those gates or for the existing production
deployment helper.

The 2026-11-26 exploratory rate-matched follow-up is recorded in the [P2.2/P2.3 evidence](ai-p2.2-p2.3-native-qualification-evidence.md#2026-11-26-rate-matched-optimization-follow-up). One 36-request/s steady trial showed no assistant p95 increment. The attempted backup trials did not overlap the measured arrivals consistently and are not valid backup/load evidence. A separate overlapping cutover run returned 15 HTTP 429 responses after traffic switched and exceeded the p95 threshold. These single trials used a database that was not reset between scenarios and do not qualify capacity. Do not apply the experimental CPUWeight/IOWeight profile or advance to the 20-trial matrix based on them.

A later 60-second repeat did overlap the local encrypted nightly backup with the 36-request/s workload and 30 assistant streams; it completed without errors or drops at 8.00 ms website p95. This is one exploratory sample on the evolving database, not release-bound off-host backup qualification or a repeated deployment acceptance result. See the evidence addendum before drawing conclusions.

Run five matched trials for each of the four required scenarios: steady website; steady
website plus assistant load; deployment and backup without assistant load; and deployment,
backup plus assistant load. Use the same FelCloud-equivalent 2-vCPU/3,936-MiB guest, data,
request mix/rate, backup/restore procedure, warmup and duration. Report every trial and
preserve the original acceptance thresholds: zero readiness failures, zero OOM, zero failed
PostgreSQL probes, successful backup and isolated restore, and website p95 no more than 10%
above the matched steady baseline. Report assistant overhead against the matched deployment
and backup control. Do not qualify on averages if any trial fails a gate.

Before provisioning, retain raw logs and exact tested source/artifact digests; verify rollback,
reboot recovery, migration authorization, worker singleton ownership, streaming connection
drain and resource-exhaustion behavior. A local package smoke test or hosted CI result does
not replace those guest trials.

The synthetic AI-P2 capacity decision is recorded below. It does not authorize production
installation, live replies, a real model/provider, or unattended delivery. Any production
step still requires its separate operator approval, closed fault gates, a current verified
backup and successful exact-revision preflight.

### Disposable qualification resource checks

Before restoring the fixture or starting a trial, hold the workspace and guest-wide
qualification locks, check available bytes and inodes on the release and database
filesystems, and inspect `rabbitmq-diagnostics -q alarms`. Record the values with the
trial. The disposable controller also refuses deployment below 5 GiB free or 10,000 free
inodes on its release filesystem, or when broker alarm status is unhealthy or unavailable.
Its check is a minimum guard; release extraction must also have enough room for the actual
archive. These checks do not change RabbitMQ's disk or memory thresholds.

If space is insufficient, preserve the current, candidate, rollback and pending releases,
backup archives and evidence. The existing deployment helper intentionally retains failed
and staged releases. Under the qualification and controller locks, an operator may remove
only a specifically identified synthetic release after checking all controller state,
pending markers, active links and D5 current/previous references, and verifying that its
matching archive remains intact. Record the identity, archive digest and checks. Do not
apply disposable cleanup to production paths.

An alarm may block AMQP publication even when the broker process is running. Record alarm
state and connection states, including blocked publishers, alongside bounded request and
publisher-confirmation outcomes. Wait for alarm clearance and verify a later assistant
request before resuming trials. Never treat an injected fault response as a normal workload
success; a cancelled or interrupted load run retains its `.partial` evidence and
`incomplete` status and does not count toward the matrix.

## Final synthetic AI-P2 qualification — 2026-12-02

The accepted 20-run matrix has exactly five valid trials in each scenario. Every run offered
and completed 10,800 requests at 36 requests/s over 300 seconds, with zero errors, drops,
cancellations, readiness failures or PostgreSQL probe failures. All five assistant
deployment/backup runs completed 150/150 streams. Each of the ten deployment/backup runs
has matching, independently verified local/off-host receipt evidence and meets the 10%
matched website p95 limit. The final no-assistant replicate 3 retry measured 10.71 ms against
an 11.03 ms matched control (−2.90%); its off-host lifecycle took 20 seconds. Earlier p95
failures and preflight failures remain preserved and excluded.

The final candidate package's website source revision is
`873c90a456f67da559a178a67222be123764de49`; AI backend PR #3 is pinned to
`cf5210ffb35573ae0b72f419e72ac6c1ab699311`; the tested controller is
`89f566881874d8981039da872ef01020531b1a2b`; the workload-driver SHA-256 is
`cd6012c77986ec0e94a57b1b5c6f3840e1eebe4ff6264d34c2b4e459712eef5a`. Validation-only
PR #286 head `9b727cec3480f5c2ce45cb1995e09afc947e5adc` passed hosted run `46903691177`.
The PR remains unmerged, and release/deploy jobs were skipped.

Migration approval was tested both ways: missing release-specific approval was rejected;
the approved synthetic migration ran only after a fresh release-bound local/off-host backup
receipt matched, and the restored database retained the expected table/migration evidence.
Independent off-host recovery passed. The disk-alarm, stopped-worker/broker, readiness,
rollback and replay cases are retained as fault evidence. The full production fault set is
not closed: a long-stream rollback sample completed, but the maximum drain-boundary
distribution remains untested; singleton worker handover with an in-flight job remains
unproven; and production-specific migration recovery remains unapproved. Keep public live
replies disabled and preserve the guide fallback until those gates and the separate
production approval are complete.

In the disposable fault test, stopping RabbitMQ also stopped the dependent assistant
worker; restarting RabbitMQ alone did not restart it. For a tested recovery, start the
broker and worker, wait until the assistant queue reports a consumer, and verify a
subsequent assistant stream. A systemd `active` state alone does not prove that the
consumer is registered. Apply service actions only within the operator's approved scope.
