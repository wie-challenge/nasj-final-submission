# NASJ P6-C.2 / P6-D / P6.4 Qualification & Final Operational Runbooks (2026-12-04)

**Status:**
- **P6-C.2 (Worker durable effects & handover/rollback):** **PASS** (disposable blue-green guest `nasj-staging` SSH 22232).
- **P6-D (Migration recovery & incompatible rollback rejection):** **PASS** (disposable guests SSH 22234 & 22232).
- **P6.4 (Storage safeguards, least-privilege, config consistency, final regression, runbooks):** **PASS**.
- **P6-B / Stage C (Actual GitHub attested replay & independent activation):** **PREPARED / AWAITING OPERATOR CREDENTIAL & MIGRATION APPROVAL** (existing genuine GitHub provenance verification PASS and replay claim preserved).
- **Production rollout:** **NOT AUTHORIZED** (requires explicit operator approval).

---

## 1. Stage A — P6-C.2 Application Worker Qualification

### Exact Transaction Boundary
In `apps/api/src/jobs/outbox.ts` (`dispatchBatch`) and `apps/api/src/jobs/commerce-consumer.ts` (`consumeLocalEvent`):
1. `nasj-worker@.service` runs `apps/api/dist/jobs/main.js --watch` under `flock -n /var/lib/nasj-bluegreen-worker/worker.lock`.
2. Each `OutboxEvent` (`status IN ('PENDING', 'RETRY') AND availableAt <= CURRENT_TIMESTAMP`) is claimed with `FOR UPDATE SKIP LOCKED` inside a single `db.$transaction(..., { timeout: 15000 })` holding PostgreSQL transaction-scoped advisory locks (`724631902`, `724631903`).
3. Inside that single transaction:
   - `consumeLocalEvent` upserts `CommerceProjection` (`rebuildOrder`), upserts `CommerceNotice` (`BUYER`, `OPERATOR`, `ARTISAN` scopes), and inserts `EventReceipt` (`eventId`).
   - `outbox.ts` updates `OutboxEvent` (`status = 'DELIVERED'`, `attempts = event.attempts + 1`, `deliveredAt`, `durationMs`).
   - On consumer error, `ROLLBACK TO SAVEPOINT local_consumer` rolls back effects/receipt and commits `status = 'RETRY'` (or `'FAILED'` at `MAX_ATTEMPTS = 5`) with exponential backoff.
4. **No separate broker acknowledgment stage exists.** `logger.info(found, 'Outbox delivery')` and the next poll/loop execute *only after* PostgreSQL `COMMIT` returns.

### Executed Guest Cases (Port 22232, `nasj_p6_3_migration`)
Evidence directory: `.qualification.Do1qD0/p6.2-lifecycle-20261203/evidence/P6-C2-worker-qualification/` (`SHA256SUMS` verified).

| Case | Scenario | Outcome | Verified Invariants |
| :--- | :--- | :--- | :--- |
| **A1** | Steady-state post-commit `SIGKILL` (`P6C2_POST_COMMIT_PRE_LOG_KILL`) before logging/next poll on `p6c2-job-01`, plus subsequent `p6c2-job-02` | **PASS** | `p6c2-job-01` `DELIVERED`, `attempts=1`, `EventReceipt=1`, `CommerceProjection=1`, `CommerceNotice=2`; `nasj-worker@blue` died `137` (SIGKILL), restarted, did not duplicate; `p6c2-job-02` `DELIVERED`, `attempts=1`. |
| **A2** | Retry accounting on `p6c2-job-retry-03` (missing order -> `RETRY` -> order created -> `DELIVERED`) | **PASS** | Attempt 1 committed `status=RETRY`, `attempts=1`, `LOCAL_CONSUMER_FAILED`, `receipts=0`; Attempt 2 committed `DELIVERED`, `attempts=2`, `EventReceipt=1`, `CommerceProjection=1`, `CommerceNotice=2`. |
| **A3a** | Interrupted worker ownership transfer (`SIGKILL` D5 deploy at `phase=worker_stopped`) with `p6c2-job-transfer-04` queued while 0 workers active | **PASS** | `nasj-bluegreen-recover.service` returned `ROLLED_BACK_D5_TRANSACTION`, restored `nasj-worker@blue` (`5555...`), and processed `p6c2-job-transfer-04` once (`DELIVERED`, `attempts=1`, `EventReceipt=1`). |
| **A3b** | Candidate green worker (`6666...`) processes `p6c2-job-rollback-05`, dies with `SIGKILL` post-commit, then D5 rolls back to blue (`5555...`), followed by `p6c2-job-postrollback-06` | **PASS** | `nasj-worker@green` committed `p6c2-job-rollback-05` (`attempts=1`, `EventReceipt=1`, `CommerceProjection=1`, `CommerceNotice=2`), died `137`, D5 rolled back to blue; `nasj-worker@blue` did not duplicate `05` and processed `06` (`attempts=1`). |
| **A3c** | Clean D5 blue->green deploy (`5555 -> 6666`) + `p6c2-job-green-07`, then clean D5 green->blue rollback (`6666 -> 5555`) + `p6c2-job-blue-08` (unchanged `outbox.js` & `nasj-bluegreen-activate`) | **PASS** | Both jobs `DELIVERED`, `attempts=1`, `EventReceipt=1`; sole `nasj-worker@blue` active, `pending` absent, HTTPS `/api/health/ready` 200. |

**Defect Found & Fixed in Stage A:**
- `nasj-bluegreen-recover.service` had `RuntimeDirectory=nasj-bluegreen` without `RuntimeDirectoryPreserve=yes`, causing systemd to purge `/run/nasj-bluegreen/` on service stop/restart; and `nasj-bluegreen-recover.py` did not rewrite `worker-<slot>.env` when `worker_slot == slot`. Fixed in `nasj-bluegreen-recover.service` (`RuntimeDirectoryPreserve=yes`) and `nasj-bluegreen-recover.py` (`prepare_slot_env` unconditional before worker check and in `FINALIZED_D5_TRANSACTION`).

---

## 2. Stage B — P6-D Migration Recovery Qualification

Evidence directory: `.qualification.Do1qD0/p6-cd-independent-retry-20261203/evidence/P6-D-migration-recovery/` (`SHA256SUMS` verified).

### Supported Migration Recovery Paths
| Case | Observation Flag | Validation & Behavior |
| :--- | :--- | :--- |
| **Never started** | `--migration-observation never_started` | Verifies release identities, `migration_approval`, and exact schema+data equality with decrypted release-bound backup. Clears `pending` without touching DB. |
| **Transaction rolled back** | `--migration-observation transaction_rolled_back` | Same strict exact-backup-match requirement as `never_started`. Refuses if DB differs from backup. |
| **Legitimate post-backup app writes** | `--migration-observation post_backup_app_writes` | Verifies `schema_live == schema_backup` (zero DDL drift), 0 unresolved `_prisma_migrations` rows, 0 candidate-only migrations applied, and `old` `deploy-check-schema.mjs` passes. Preserves newer app data; never overwrites DB from backup. |
| **Partially applied migration** | `--migration-observation partial_applied` | Fails closed by default and without root-owned `/etc/nasj/approvals/<sha>.reconcile` (`reconcile partial_applied <old_sha> sha256:<digest>`, `0600`) or while any `_prisma_migrations` row has `finished_at IS NULL AND rolled_back_at IS NULL`. After operator resolves DB/metadata and `old` schema check passes, records `recovery-history/migration-partial-*.json` and clears `pending`. Never auto-reverses DDL or restores backup over live data. |
| **Completed before phase write** | `--migration-observation completed_unrecorded` | Never infers completion from table presence alone. Verifies every candidate `migration.sql` SHA-256 against `_prisma_migrations` (`finished_at IS NOT NULL`, `rolled_back_at IS NULL`), 0 unresolved rows, `candidate/apps/api/scripts/deploy-check-schema.mjs` returns `SCHEMA_READY`, DB table count/queryability, release compatibility, and backup manifest; records `recovery-history/migration-completed-*.json`, advances `migration_complete`, and safely activates `candidate` (or fails closed retaining `migration_complete` if activation is disabled/unready). |

### Executed Guest Cases (Ports 22234 & 22232)
- **B1 (`partial_applied` + subsequent `S1` deploy):** `P1` created `public.nasj_p6d_partial_tbl` and failed on `SELECT 1/0` leaving an unfinished `_prisma_migrations` row. Automatic, `never_started`, `transaction_rolled_back`, missing `.reconcile`, and unresolved-row recovery all failed closed (`rc=1`, table untouched, `pending` retained). After operator DB cleanup + `.reconcile` approval, recovery returned `D5_MIGRATION_RECOVERED_PARTIAL`, and subsequent deployment `S1` returned `DEPLOY_READY`.
- **B2 (`completed_unrecorded` + subsequent `S2` deploy):** `C1` committed `public.nasj_p6d_completed_tbl` and `_prisma_migrations` (`finished_at IS NOT NULL`, matching SHA-256), then `nasj-deploy` was `SIGKILL`ed before writing `migration_complete`. `transaction_rolled_back` refused (`rc=1`). `completed_unrecorded` verified all 45 migrations + `SCHEMA_READY` and returned `D5_MIGRATION_COMPLETED_AND_ACTIVATED`; subsequent deployment `S2` returned `DEPLOY_READY`.
- **B3 (`post_backup_app_writes`):** `W1` wrote row `(2, 'legitimate-post-backup-write')` after backup and failed before DDL. `never_started` refused (`rc=1`). `post_backup_app_writes` reconciled `pending` (`D5_MIGRATION_RECOVERED_NO_EFFECT classification=post_backup_app_writes`) while preserving row `(2, ...)` intact.
- **B4a (Native incompatible rollback rejection):** `D1` dropped `nasj_p6d_completed_tbl`; attempting `nasj-deploy` rollback to `S2` returned `INCOMPATIBLE_ROLLBACK_REJECTED: target release is incompatible with current database schema` (`rc=1`), leaving `D1` active and dropped table absent.
- **B4b (Blue-green incompatible rollback rejection):** On guest `22232`, `nasj-bluegreen-recover.py` against a candidate with `rollback_compatible=false` returned `INCOMPATIBLE_ROLLBACK_REJECTED: candidate release marks rollback_compatible=false; refusing rollback to old release` (`rc=1`), leaving routes, pointers, and `pending` untouched.

---

## 3. Stage D — P6.4 Final Acceptance & Safeguards

- **Storage safeguards (`scripts/deploy/deploy.sh`):**
  - Empirically measured release footprint: `46,017` inodes and `~955 MB` (`1.1 GB` on disk).
  - RabbitMQ `disk_free_limit` remains unchanged at `4,000,000,000` bytes.
  - `deploy.sh` enforces `MIN_DEPLOY_FREE_BYTES` (`4,536,870,912` B = 4.0 GB RabbitMQ guard + 512 MiB recovery reserve) plus `RELEASE_EXTRACT_RESERVE_BYTES` (`1,610,612,736` B = 1.5 GiB) when extracting a new release (`6,147,483,648` B total), and `MIN_DEPLOY_INODES_EXTRACT=60000` (`10000` for existing release).
  - Tested in both `test-native-deploy.py` (`low-disk`, `low-inodes`) and guest `22234` (`INSUFFICIENT_DEPLOY_STORAGE`, `INSUFFICIENT_DEPLOY_INODES`).
- **Least-privilege review:**
  - Removed unnecessary `ReadWritePaths=/run/nasj-bluegreen` from `infrastructure/production/blue-green/nasj-worker@.service` (worker runs as `nasj` and only uses `StateDirectory=nasj-bluegreen-worker` and root-read `EnvironmentFile=`).
  - Tightened `deploy.sh` manual release authorization check (`/etc/nasj/releases/$sha`) to require `uid=0` and non-group/world-writable (`mode & 022 == 0`).
- **Migration configuration consistency:**
  - `nasj-bluegreen-recover.py` now prioritizes `/etc/nasj/deploy.conf` (`MIGRATION_ENV`, `RUNTIME_ENV`, `NODE_BIN`, `MIGRATION_USER`, `RUNTIME_USER`) consistently with `deploy.sh`, falling back to `adapter.json` only when `deploy.conf` is absent.
- **AI-P2 capacity impact:**
  - Accepted 20-trial AI-P2 capacity qualification evidence remains valid. None of the P6-C.2, P6-D, or P6.4 changes alter the AI backend, RabbitMQ policy, worker concurrency, or AI-P2 workload.

---

## 4. Final Operational Runbooks

> **Legend:** **[QUALIFIED]** = exercised on disposable QEMU guests (`22232`, `22233`, `22234`) or production-equivalent installer tests. **[UNTESTED IN PROD / OPERATOR PROCEDURE]** = documented operational procedure not yet executed against live FelCloud production.

### 4.1 Installation & Upgrade **[QUALIFIED]**
```bash
sudo /path/to/repo/infrastructure/production/blue-green/install.sh --check-package
sudo /path/to/repo/infrastructure/production/blue-green/install.sh
# Rollback package files if needed:
sudo /path/to/repo/infrastructure/production/blue-green/install.sh --rollback
```
Preserves `ACTIVATION_STRATEGY=native` until explicitly changed.

### 4.2 Native Activation **[QUALIFIED]**
```bash
# Authorize release SHA & digest on host (root:root 0600):
printf 'sha256:%s\n' "$DIGEST" | sudo tee "/etc/nasj/releases/$SHA" >/dev/null
sudo chmod 0600 "/etc/nasj/releases/$SHA"
sudo /usr/local/sbin/nasj-deploy "$SHA" "sha256:$DIGEST" < release.tar.gz
```

### 4.3 Blue-Green Activation **[QUALIFIED]**
1. Ensure `/etc/nasj/activation-strategy` / `/etc/nasj/deploy.conf` has `ACTIVATION_STRATEGY=blue-green` and `/etc/nasj/bluegreen/adapter.json` has `"p4_complete": true`.
2. Deploy via `nasj-deploy "$SHA" "sha256:$DIGEST"` (manual or `--attested`).
3. Verify: `readlink -f /etc/nasj/blue-green/routes.active.conf`, `readlink -f /srv/nasj`, `curl -fsS https://localhost/api/health/ready`, and sole active `nasj-worker@<slot>.service`.

### 4.4 Attested Deployment **[QUALIFIED WITH SYNTHETIC TRUST; REAL GITHUB REPLAY/ACTIVATION PENDING OPERATOR TOKEN]**
```bash
# Requires /etc/nasj/enable-attested (0600) and /etc/nasj/github-provenance.token (0600)
sudo /usr/local/sbin/nasj-deploy "$SHA" "sha256:$DIGEST" --attested < release.tar.gz
```

### 4.5 Rollback **[QUALIFIED]**
- **Normal release rollback:** Deploy the previous verified release SHA/digest (`nasj-deploy "$OLD_SHA" "sha256:$OLD_DIGEST"`). Blocked fail-closed (`INCOMPATIBLE_ROLLBACK_REJECTED`) if schema is incompatible.
- **Interrupted blue-green rollback:**
```bash
sudo systemctl restart nasj-bluegreen-recover.service
```

### 4.6 Startup Recovery **[QUALIFIED]**
Runs automatically via `nasj-bluegreen-recover.service` (`Before=nginx.service multi-user.target`). Manual invocation:
```bash
sudo /usr/local/libexec/nasj-bluegreen-recover.py
```

### 4.7 Migration Recovery **[QUALIFIED]**
Never delete `/var/lib/nasj-deploy/pending` manually or restore a backup over live production data.
1. Inspect `/var/lib/nasj-deploy/pending`, `/var/lib/nasj-deploy/logs/*.log.migration`, and `SELECT migration_name, finished_at, rolled_back_at FROM "_prisma_migrations" ORDER BY started_at DESC LIMIT 10;`.
2. Choose the exact matching classification:
   - Never started / rolled back (DB identical to backup):
     `sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation never_started` (or `transaction_rolled_back`)
   - Legitimate post-backup app writes (schema identical to backup, no candidate migrations applied):
     `sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation post_backup_app_writes`
   - Partially applied (after operator resolves DDL & `_prisma_migrations` unfinished rows, and installs root-owned `0600` `/etc/nasj/approvals/<sha>.reconcile` containing `reconcile partial_applied <old_sha> sha256:<digest>`):
     `sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation partial_applied`
   - Completed before phase write (after verifying `_prisma_migrations` checksums + `SCHEMA_READY`):
     `sudo /usr/local/libexec/nasj-bluegreen-recover.py --migration-observation completed_unrecorded`

### 4.8 Worker Recovery & Stream Interruption **[QUALIFIED]**
- Singleton worker lock is `/var/lib/nasj-bluegreen-worker/worker.lock`. Verify at most one worker unit (`nasj-worker@blue`, `nasj-worker@green`, or `nasj-worker`) is active.
- Check outbox status:
  `sudo -u nasj node --env-file=/etc/nasj/bluegreen/runtime.env /srv/nasj/apps/api/dist/jobs/main.js --status`
- Requeue a `FAILED` outbox item only after root-cause fix: `--retry-failed <EVENT_ID>`.
- Active NDJSON streams drain up to `drain_timeout` (30s) during Nginx reload; interrupted D5 cutovers recover via `nasj-bluegreen-recover.service`.

### 4.9 Storage & RabbitMQ Incidents **[QUALIFIED]**
- Check disk/inodes: `df -h / /srv/nasj-backups && df -i /`
- Check RabbitMQ alarms & queues:
  `sudo rabbitmqctl status --formatter json` and `sudo rabbitmqctl list_queues -p nasj-website name messages messages_ready messages_unacknowledged consumers`
- Never lower RabbitMQ's `4,000,000,000`-byte `disk_free_limit`.
- Never delete active (`current`), `previous`, `pending`, or `recovery-history`-referenced releases in `/srv/nasj-releases/`. Only prune verified unreferenced older releases.

### 4.10 Credential Renewal **[UNTESTED IN PROD / OPERATOR PROCEDURE]**
1. Production verifier token (`/etc/nasj/github-provenance.token`, `root:root 0600`) expires **2026-12-18**.
2. Issue a replacement fine-grained PAT scoped to `wie-challenge/website` with read-only `Actions`, `Contents`, `Attestations`.
3. Atomically replace `/etc/nasj/github-provenance.token` (`install -m 0600 -o root -g root`), verify with `/usr/local/libexec/nasj-verify-release-provenance --main-head "$(git rev-parse main)"`, then revoke the old token.

### 4.11 Backup Restoration **[QUALIFIED ON ISOLATED CLONE]**
```bash
# Decrypt & inspect into an isolated database ONLY (never overwrite live DB without authorization):
sudo age -d -i /etc/nasj/backup.identity /srv/nasj-backups/archives/<key> | \
  sudo -u postgres pg_restore --exit-on-error --no-owner --no-acl --single-transaction --dbname=<isolated_db>
```

### 4.12 Emergency Disablement **[UNTESTED IN PROD / OPERATOR PROCEDURE]**
- Disable attested CD: `sudo rm -f /etc/nasj/enable-attested`
- Disable live AI inference (if enabled): set `AI_LIVE_INFERENCE_ENABLED=false` in runtime env and restart active API/worker slot; assistant falls back to guide mode.
