# NASJ Internal Deployment and Operations Runbook

**Version:** 1.1  
**Reviewed:** 10 December 2026  
**Audience:** Authorized NASJ infrastructure maintainers and operators

> Internal operational material. This runbook contains privileged paths and release procedures. It contains no credential values. Confirm the installed helper and configuration revision before using a command: local source revisions and historical runbooks are not identical.

| Revision | Date | Change |
|---|---|---|
| 1.0 | 4 December 2026 | Initial deployment and handover instructions |
| 1.1 | 10 December 2026 | Separated inspection from production mutations; added release, migration, backup and incident guidance |

## 1. Operating rules

- Treat this as a procedure reference. The documentation review did not access or change production.
- Run a production mutation only under an approved change and with a named operator responsible for verification.
- Use the CI/CD workflow and installed deployment controller for routine releases. Do not edit active links, route files, pending state or replay claims by hand.
- Preserve sanitized run IDs, artifact IDs, source revisions, digests and controller logs during an incident. Never attach credentials, connection strings or secret-bearing environment output.
- A successful readiness probe confirms only the checks implemented by that endpoint. It does not prove every integration is healthy.
- Historical qualification results in this runbook refer to isolated guests unless explicitly stated otherwise. They do not establish current production state.

## 2. Service inventory

The inventory below comes from deployment source and dated operations records. Confirm installed units and listeners before acting.

| Component | Unit or endpoint | Port / access | Purpose |
|---|---|---|---|
| Nginx | `nginx.service` | Public 80/443 | TLS ingress and routing to the active website slot |
| Website blue slot | `nasj-web@blue.service`, `nasj-api@blue.service` | Web 3100, API 3101 | Next.js frontend and NestJS API |
| Website green slot | `nasj-web@green.service`, `nasj-api@green.service` | Web 3102, API 3103 | Inactive candidate or active alternate slot |
| Application worker | `nasj-worker@blue.service` or `nasj-worker@green.service` | No public listener | Singleton background worker; one slot owns the worker lock at a time |
| AI worker | `nasj-ai-worker.service` | No public listener | Python queue consumer; restarts during release activation |
| PostgreSQL | `postgresql@16-main.service` | 5432, private | Application state and migration metadata |
| RabbitMQ | `rabbitmq-server.service` | AMQP configured for loopback; distribution listener 25672 loopback | Private messaging and AI queue |
| Website monitor | `nasj-monitor.timer` | Every 5 minutes, as reported | Active-slot, readiness and public HTTPS checks |
| AI monitor | `nasj-ai-monitor.timer` | Every minute, as reported | Worker and queue checks |
| Backup | `nasj-backup.timer` / `nasj-backup.service` | 02:00 UTC plus up to 15 minutes randomized delay | Encrypted database backup and recovery verification |

### Release and state paths

| Path | Purpose |
|---|---|
| `/srv/nasj` | Active website release link |
| `/srv/nasj-releases/` | Versioned website releases; retain active, previous and referenced releases |
| `/etc/nasj/blue-green/routes.active.conf` | Active Nginx route configuration link |
| `/var/lib/nasj-deploy/` | Website transaction state, deployment log and provenance claims |
| `/var/lib/nasj-deploy/deploy.lock` | Website deployment lock; root-owned, mode 0600 in the qualification correction |
| `/var/lib/nasj-bluegreen-worker/worker.lock` | Singleton application worker lock |
| `/srv/nasj-ai/current` | Active AI release link |
| `/srv/nasj-ai-releases/` | Immutable AI release directories |
| `/var/lib/nasj-ai-deploy/` | AI transaction state, replay claims and history |
| `/srv/nasj-backups/` | Encrypted local database archives on a mounted volume reported to be on the same VPS |
| `/etc/nasj/backup-before-migrate` | Canonical backup entry point used by the service definition |

The AI helper holds its own deployment lock and coordinates with the website deployment lock. Do not create, truncate, remove or hold either lock manually. The production database name was not present in the reviewed non-secret sources; consult approved host configuration without printing connection URLs.

## 3. Release contracts and authorization

### Website release

The website release identifies the exact source commit and worker protocol. The published archive, ZIP digest and bundle digest are separate values. Confirm the release manifest and SHA-256 values match the same workflow run before delivery. GitHub attestations bind the website bundle and uploaded artifact to workflow evidence.

The main workflow uses `PRODUCTION_DEPLOY_ENABLED` as its repository gate. When configured, the migration flow inspects the candidate and requires reviewer approval for a migration that needs it. The host also checks its root-owned authorization marker and release provenance. Workflow eligibility and host authorization are separate controls.

### AI release

The AI archive includes its source identity, runtime lock data, protocol and release assets. The workflow verifies the bundle digest, creates a canonical assertion and signs it with the Ed25519 CI key. The host verifies the signature, release identity, digest, protocol and replay state. This is a signed release assertion; it is not a GitHub build attestation.

The repository gate is `AI_DEPLOY_ENABLED`. The host also checks its own authorization marker. The SSH identity is restricted to the deployment command; it is not an administrative shell.

### Preconditions for either release

1. The change has an approved review and the required CI result for the exact main-branch revision.
2. The release archive, source SHA and bundle digest agree across the workflow summary and artifact metadata.
3. The correct repository gate and host authorization are enabled by an authorized operator.
4. No unresolved deployment transaction exists; the lock is available to the controller.
5. The host meets free-space and inode safeguards. The website qualification source uses a 4 GiB RabbitMQ disk guard, recovery reserve and extraction reserve; the combined extraction threshold is about 6 GiB and 60,000 free inodes.
6. If the website release changes schema, migration inspection and reviewer approval are complete, and a fresh verified release-bound backup is available.
7. The prior compatible release and its digest remain available for recovery.

## 4. Read-only inspection

The commands in this section inspect state. They do not deploy, restart or alter release pointers.

```bash
sudo systemctl status nginx.service postgresql@16-main.service rabbitmq-server.service
sudo systemctl status nasj-web@blue.service nasj-api@blue.service nasj-worker@blue.service
sudo systemctl status nasj-web@green.service nasj-api@green.service nasj-worker@green.service
sudo systemctl status nasj-ai-worker.service nasj-monitor.timer nasj-ai-monitor.timer nasj-backup.timer
sudo systemctl list-timers --all | rg 'nasj-(monitor|ai-monitor|backup)'
sudo readlink -f /srv/nasj
sudo readlink -f /etc/nasj/blue-green/routes.active.conf
sudo readlink -f /srv/nasj-ai/current
sudo /usr/local/libexec/nasj-bluegreen-recover.py --lifecycle status
curl -fsS https://localhost/api/health/ready
sudo rabbitmqctl status --formatter json
sudo rabbitmqctl list_queues -p nasj-website name messages messages_ready messages_unacknowledged consumers
df -h / /srv/nasj-backups
df -i /
free -m
```

Use the installed helper’s documented status command if its path or options differ from this source revision. Do not use `curl -k`. If the host certificate requires a configured name, use that name with certificate verification enabled. Read logs only through approved access and sanitize them before sharing:

```bash
sudo journalctl -u nasj-ai-worker.service --since '30 minutes ago' --no-pager
sudo journalctl -u nasj-bluegreen-recover.service --since '30 minutes ago' --no-pager
sudo /usr/local/libexec/nasj-ai-monitor
```

Do not print service environment files, process environments, private keys, token files, broker definitions or database URLs as part of routine inspection.

## 5. Website deployment procedure

Routine production releases should flow through the main-branch GitHub Actions workflow.

1. Review the PR and require all mandatory checks. Confirm the release job packages the tested revision and produces a digest and attestation.
2. Check the migration inspection result. For an approved schema change, confirm the reviewer approval names the exact candidate SHA and digest and that a fresh release-bound backup passed verification.
3. Confirm no pending deployment state or storage alarm exists. Keep the active and previous releases intact.
4. The workflow verifies pinned SSH host identity, downloads the exact artifact and invokes the host controller. Avoid manual SSH delivery for an ordinary release.
5. After the workflow completes, inspect the active release link, route, private readiness, public smoke result, worker ownership, queue and monitor status.
6. Preserve the workflow run and artifact identities with the change record.

The following is a **mutating example** for a separately approved exact-digest deployment. It is not a troubleshooting shortcut:

```bash
sudo /usr/local/sbin/nasj-deploy "<source-sha>" "sha256:<bundle-digest>" --attested < release.tar.gz
```

Do not create host approvals or authorization markers outside the reviewed deployment procedure. The current workflow can perform migration inspection and reviewer-gated approval. A manual marker or approval file must be created under the deployment lock by an authorized operator, bound to the release identity, and removed or retained according to the approved lifecycle.

## 6. AI backend deployment procedure

1. Confirm the main-branch CI matrix, dependency audit, tests, wheel check and release artifact have succeeded for the exact SHA.
2. Confirm the signed assertion references the same run and artifact as the archive digest. Do not use an unsigned artifact as an attested release.
3. Confirm `AI_DEPLOY_ENABLED` and the host authorization state were enabled under the approved change.
4. Let the restricted SSH workflow invoke the AI deployment controller. The controller verifies the assertion and replay claim, installs a release-specific environment, atomically switches the pointer, restarts the worker and checks health.
5. Verify the active pointer, worker health, queue consumer and monitor after activation. Record the worker restart interval if request impact is observed.

The Python worker restart is not a blue-green cutover. In-flight requests may fail or be interrupted during a restart. The controller’s supported recovery path should restore the prior pointer if activation fails; do not edit `/srv/nasj-ai/current` directly.

## 7. Rollback and interrupted deployment recovery

### Website

1. Stop further releases by disabling the repository delivery gate and, when directed, the host authorization marker. Preserve the marker and claims in protected incident storage if they are evidence.
2. Inspect the pending transaction, controller log, active route, current and previous release identities, migration state, worker owner and readiness. Do not remove pending state to force a retry.
3. For an interrupted blue-green transaction, use the installed recovery controller or its systemd recovery unit. The qualification procedure records `nasj-bluegreen-recover.service` as the startup recovery service.
4. For a normal release rollback, deploy the exact prior release through the supported controller. The target must pass schema compatibility checks. A previously consumed attested artifact is not a valid way to replay an older release; use the separately authorized exact-digest rollback path.
5. Confirm one active route, one worker owner, database readiness, queue health and public smoke checks before rearming delivery.

Example recovery action, **mutating and approval-gated**:

```bash
sudo systemctl restart nasj-bluegreen-recover.service
```

Use only when the incident state and installed service version match the documented recovery behavior. Do not manually repoint Nginx or release symlinks, start both workers, delete provenance claims or restore a database dump over production.

### AI backend

If the AI controller fails after switching the release pointer, inspect its pending record and history before retrying. The controller attempts to return to the previous release and restart the worker. If it cannot confirm recovery, keep AI delivery disabled and follow the installed helper’s recovery procedure. Do not remove replay claims or edit the active symlink by hand.

### Migration recovery

The website recovery controller uses an explicit observation matching the database state. Do not select one from the deployment exit code alone.

| Observed state | Required evidence before recovery |
|---|---|
| Never started | Database schema and data match the release-bound backup |
| Transaction rolled back | Database matches the backup; no unresolved migration row |
| Application writes after backup | Schema matches the backup, no candidate migration was applied and the prior release schema check passes |
| Partial migration | Operator resolves the DDL and migration metadata; release-specific root-owned approval is present |
| Completed but phase not recorded | Every candidate migration checksum matches PostgreSQL metadata; no unresolved row; candidate schema check and backup manifest pass |

The following helper calls mutate deployment recovery state and require incident approval. Use the installed helper version and exact evidence classification:

```bash
sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation never_started
sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation transaction_rolled_back
sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation post_backup_app_writes
sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation partial_applied
sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation completed_unrecorded
```

Never use these calls to bypass migration approval. The partial-migration case requires operator resolution and a release-specific reconciliation approval. If the observed state does not match one classification, stop and preserve evidence.

## 8. Backup and restoration

The timer definition schedules the canonical backup service at 02:00 UTC, with up to 15 minutes randomized delay. The service executes `/etc/nasj/backup-before-migrate`, runs with a restrictive umask and requires the backup volume. The source records describe age-encrypted local archives and an off-host Neon recovery point. The local volume is on the same VPS, so it is not a host-loss copy.

For migration approval, verify a fresh release-bound receipt and confirm that both local integrity checks and the off-host recovery point are valid. The qualification records require the off-host receipt to be less than 24 hours old for migration activation. Backup-monitor failure is a release blocker until corrected.

Restore only to an isolated PostgreSQL instance unless a separate incident plan authorizes a production recovery. The documented restore form is:

```bash
sudo age -d -i /etc/nasj/backup.identity /srv/nasj-backups/archives/<archive>.age \
  | sudo -u postgres pg_restore --exit-on-error --no-owner --no-acl \
      --single-transaction --dbname=<isolated_restore_database>
```

Verify the restored schema and migration checksums against the backup manifest. The reviewed evidence includes isolated PostgreSQL restore checks. It does not include an end-to-end full-VPS rebuild, a measured RPO or a measured RTO. Never substitute a local same-host archive for off-host recovery during a host-loss incident.

## 9. Credential and deployment-lock management

- Keep repository secrets in the relevant GitHub secret store. Use least-privilege deployment and verifier scopes; do not paste values into issues, shell history or this runbook.
- Website provenance token material is documented as a root-owned mode-0600 host file. Rotate by issuing a replacement with the minimum read scope, atomically replacing the file, checking access without printing it, then revoking the old token. The source report listed an expiry date of 18 December 2026; that date was not rechecked and must not be treated as current token state.
- The AI Ed25519 private key is a CI secret; the host stores the public key. A key rotation and revocation procedure was not found. Treat rotation governance as an open security item.
- Dedicated SSH keys and pinned host keys are separate secrets. Revoke a deployment identity promptly if compromise is suspected; verify host identity again before restoring delivery.
- Backup decryption identity material must remain root-only. Keep key recovery separate from the encrypted archive and test access during a scheduled restore drill.
- The website controller uses `/var/lib/nasj-deploy/deploy.lock`. The AI controller uses its own deployment lock and coordinates with the website lock. Let the helpers acquire them. Never delete a lock because it appears stale; first verify no process holds it and use the helper’s recovery procedure.
- Preserve replay claims and current, previous, pending and recovery-history releases. Prune only releases proven unreferenced by controller state.

## 10. Monitoring and troubleshooting

| Symptom | Read-only checks | Response |
|---|---|---|
| Public readiness fails | Nginx status, active route, private API readiness, current/previous links | Stop new releases; inspect controller and migration state before any rollback. |
| No AI queue consumer | AI worker status, RabbitMQ status, queue consumer count and monitor output | Check broker alarms first. Restart broker and worker only under the approved incident action; verify a new consumer and a subsequent request. |
| Deployment lock timeout | Check active controller processes and logs; inspect pending state | Do not remove the lock. Resolve the active or interrupted transaction through its controller. |
| Insufficient disk or inodes | `df -h / /srv/nasj-backups`, `df -i /`, RabbitMQ alarm state | Preserve active, previous, pending and evidence releases. Remove only an explicitly reviewed unreferenced release. Do not lower RabbitMQ’s 4 GB disk guard. |
| Migration check fails | Inspect migration rows, candidate checksums, backup receipt and schema check | Keep the active compatible release. Do not restore an older dump or guess a recovery classification. |
| Backup timer or verification fails | Timer state, service result, mount state, local receipt and off-host receipt | Block migration delivery until both the required backup and recovery evidence pass. |
| Readiness is healthy but feature fails | Application logs with sensitive fields removed, queue state and dependency-specific probe | Readiness is intentionally narrow; investigate the failing dependency separately. |

The reviewed monitoring guide documents local alert codes and a private log but no external paging integration. Assign incident ownership and escalation through NASJ’s current operational process; do not assume the timer sends an on-call notification.

## 11. Incident response sequence

1. Declare the affected path and name the incident operator. Freeze new releases by disabling the relevant repository gate.
2. Preserve run IDs, source SHA, artifact ID and digest, sanitized controller logs, active and previous pointers, pending transaction and migration status.
3. Check service readiness, worker ownership, queue state, storage alarms and backup receipts. Do not expose credentials while collecting evidence.
4. Select the supported recovery path that matches the observed state. Obtain the required approval for migration reconciliation, exact-digest rollback or database restoration.
5. Restore and validate in isolation where data recovery is involved. Make a production cutover only under the incident change approval.
6. Verify public readiness, database state, queue consumer and monitoring after recovery. Rearm delivery only after the cause is understood and pending state is clear.
7. Record the outcome, including any interruption, data loss, recovery duration and evidence gaps.

## 12. Qualification evidence register

| Internal identifier | Preferred name | Evidence status and scope |
|---|---|---|
| Genuine Stage C | Artifact Replay Protection Validation | SHA-verified archive records candidate activation, supported rollback and replay rejection on an isolated guest. A separate 4 December summary says the stage was still pending; closure state is inconsistent. |
| AI-P2 | Concurrent Workload Performance Testing | Tracked operations record reports an accepted 20-trial matrix at 36 requests/s for 300 seconds. Guest qualification only; not production capacity telemetry. |
| AI-P3 | AI Worker Resource Assessment | Historical resource observations; no current host snapshot was available to this review. |
| A3 runner fault matrix | Automated Fault-Injection Test Suite | Incomplete according to the supplied report. |
| D5 helper | Blue-Green Deployment Controller | Isolated lifecycle and recovery behavior documented in website source and qualification records. |
| D6 infrastructure automation | Infrastructure Automation | Ansible roles and playbooks exist; complete host rebuild automation remains deferred. |
| Guest 22234 | Isolated Qualification Environment | Disposable guest used for selected migration and replay tests; not production. |
| Release A / Release B | Baseline Release / Candidate Release | Historical release labels retained only in source evidence where needed to reproduce the qualification. |
| First automatic acceptance | Initial Automated Production Deployment | The source report gives a website job duration and a private AI job duration. Only the website Actions pages were accessible to this review. |

### Known failures to retain in the record

- A stale or mismatched GitHub source revision must fail provenance verification.
- Replaying a claimed artifact must fail before migration or activation.
- A failed or unfinished migration must leave the active compatible release in place until the database state is reconciled.
- A low disk or inode condition must block release extraction without lowering RabbitMQ’s disk threshold.
- RabbitMQ can stop message delivery even while the broker process is active; check alarms and consumer registration.
- An AI worker restart can interrupt an in-flight request; a successful post-restart health check does not prove uninterrupted service.
- Loss of the VPS also removes local backup storage and host configuration. Use the off-host recovery plan, then rebuild and validate the host.

