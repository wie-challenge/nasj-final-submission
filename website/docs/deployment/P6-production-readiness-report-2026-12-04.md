# NASJ Production Rollout Readiness Report (2026-12-04)

## 1. Executive Summary

All credential-independent deployment qualification, migration recovery, storage/least-privilege hardening, isolated backup restoration, and independent AI backend CI/CD workstreams are complete and verified in isolated disposable environments. Production (`<VPS_IP>`) has **not** been modified, no PRs have been merged, no real-release migration approvals have been installed, and no billable live AI inference has been enabled.

## 2. Repository & Branch Reconciliation

| Repository | Branch / PR | Head SHA | Purpose | Status |
| :--- | :--- | :--- | :--- | :--- |
| `wie-challenge/website` | `feat/nasj-deployment-availability` (PR #284) | `bf48dd9710538cf41f29e14b8f9ab5a95c976a4c` (+ this report) | D5 blue-green recovery, P6-D migration recovery, P6.4 storage/least-privilege hardening, P6-C.2/P6-D/P6.4 docs | Local suite passed; awaiting merge authorization |
| `wie-challenge/website` | `qual/nasj-integrated-dec01` (PR #286) | `1de022de6745dfeaac94d70184a2c70401e4452b` | Validation-only integration CI branch (`Checks` workflow) | Preserved; validation-only |
| `wie-challenge/website` | `security/nasj-cross-spawn` (PR #285) | `873c90a456f67da559a178a67222be123764de49` | Cross-spawn & SMTP dependency advisory fixes | Preserved untouched |
| `wie-challenge/website` | `feat/nasj-ai-pilot` (PR #270) | `f87b8e8e5e34752036084d52294d732795df5d38` | Private NASJ assistant pilot integration | Preserved untouched |
| `wie-challenge/ai-backend` (private) | `feat/nasj-ai-pilot-worker` (PR #3) | `fd098999c4e269b2d06fcb2b068c018513b23864` | AI-P6 packaging, security audit, restricted SSH deploy qualification | Local pytest (56 passed), ruff, mypy (38 files), deploy tests (8/8) passed |

## 3. Qualification Summary

- **Stage A (P6-C.2 Worker Qualification — PASS):** Verified on blue-green guest (`127.0.0.1:22232`, DB `nasj_p6_3_migration`). Confirmed `apps/api/src/jobs/outbox.ts` commits `CommerceProjection`, `CommerceNotice`, `EventReceipt`, and `OutboxEvent` (`status='DELIVERED'`) atomically in one `db.$transaction`, with logging and next poll strictly post-commit and no broker ack stage. Qualified post-commit `SIGKILL` (`137`), retry recovery (`RETRY` -> `DELIVERED`), D5 handover interruption (`ROLLED_BACK_D5_TRANSACTION`), candidate worker post-commit kill + rollback, and clean blue/green cycles. Fixed `nasj-bluegreen-recover.service` (`RuntimeDirectoryPreserve=yes`) and `nasj-bluegreen-recover.py` slot env preparation.
- **Stage B (P6-D Migration Recovery — PASS):** Verified on `127.0.0.1:22234` and `127.0.0.1:22232`. Extended `nasj-bluegreen-recover.py` and `deploy.sh` with `MIGRATION_OBSERVATIONS`, `_prisma_migrations` SHA-256 + `deploy-check-schema.mjs` validation, `.reconcile` operator recovery for `partial_applied`, safe reconciliation for `completed_unrecorded`, preservation of `post_backup_app_writes`, and explicit `INCOMPATIBLE_ROLLBACK_REJECTED` (exit `11`). Verified subsequent authorized deployments (`S1`, `S2`) succeed after recovery.
- **Stage C (P6-B Attested Deployment — Prepared, Blocked Only on Short-Lived PAT & Migration Approval):**
  - Verified `2593906e7a122e4b55ae67f4ebcb4c9b1c79c488` artifact `15754670358` (`sha256:52ab6c12...`, bundle `sha256:3dbd3204...`) is unexpired (`expires_at: 2026-12-10T17:20:32Z`).
  - Replay guest (`22232`) preserves `provenance-claims/2593906e.../digest`.
  - Independent guest (`22233`) provisioned with `gh 2.106.0`, `jq 1.8.2`, `nasj-verify-release-provenance`, `/etc/nasj/enable-attested`, cached `release.tar.gz`, allowlisted CONNECT proxy, and healthy readiness (`{"status":"ready"}`).
  - Bounded runner prepared at `.qualification.Do1qD0/p6.2-lifecycle-20261203/run_stage_c_attested.sh` (cleans `/etc/nasj/github-provenance.token` on every exit trap).
- **Stage D (P6.4 Hardening — PASS):** Added preflight free space (`MIN_DEPLOY_FREE_BYTES=4536870912` + `RELEASE_EXTRACT_RESERVE_BYTES=1610612736`) and inode (`MIN_DEPLOY_INODES_EXTRACT=60000`, `MIN_DEPLOY_FREE_INODES=10000`) guards in `deploy.sh` without lowering RabbitMQ's 4.0 GB guard. Tightened manual auth (`uid==0`, `mode & 022 == 0`), removed unneeded `ReadWritePaths=/run/nasj-bluegreen` from `nasj-worker@.service`, and prioritized `/etc/nasj/deploy.conf` in `nasj-bluegreen-recover.py`.
- **Stage J (AI-P5 Live Inference Evaluation — Ready, Disabled by Default):**
  - Current `nasj_ai/core/config.py` supports `llm_provider: Literal["fake", "nvidia"] = "fake"` with `OpenAICompatibleChat` (`llm_base_url="https://integrate.api.nvidia.com/v1"`, `NASJ_AI_LLM_API_KEY`, `NASJ_AI_CHAT_MODEL`), bounded by `llm_timeout_seconds=60`, `llm_max_output_tokens=1024`, `llm_requests_per_minute=35`, `worker_concurrency=4`, and Redis-backed `MinuteRateLimiter` (`nasouj:rl:<provider>-<hash12>:<minute>`).
  - **Recommendation:** Keep `llm_provider="fake"` until operator enables live inference; for initial low-volume pilot, NVIDIA NIM (`https://integrate.api.nvidia.com/v1`) requires zero code changes (`OpenAICompatibleChat`), while any paid OpenAI-compatible provider (e.g., OpenAI/OpenRouter) can reuse `OpenAICompatibleChat` with hard monthly spend caps on the provider account, `llm_requests_per_minute <= 35`, `llm_max_output_tokens <= 1024`, and immediate kill-switch via `NASJ_AI_LLM_PROVIDER=fake` + service restart.
- **Stage K (AI-P6 Independent CI/CD — Implemented & Locally Verified):**
  - Added `nasj-ai-ssh-command.sh`, `nasj-ai-deploy.sh`, `test_nasj_ai_deploy.py` (8/8 pass), and `.github/workflows/ci.yml` deploy-qualification job. Documented that `wie-challenge/ai-backend` is `PRIVATE`, so GitHub public Sigstore OIDC artifact attestations are unavailable unless made public or replaced by an explicit release-signing policy.
- **Stage L (Operational & DR Verification — PASS):**
  - Verified `/srv/nasj-backups` mount (`nosuid,nodev,noexec`), decrypted `20261203T170304Z-19770964-7ca2-4add-b16f-b2d45ef75589.dump.age` with `age`, restored into isolated `nasj_dr_verify` (`146` tables, `44` migrations matching manifest `NASJ_EVIDENCE:146:44:...`), and dropped `nasj_dr_verify`.
  - **Remaining VPS DR Limitations:** Local encrypted backups reside on `/dev/vdb1` on the same VPS; full-VPS loss requires Neon off-host recovery (`backup-neon.conf`) and reprovisioning via Ansible (`infrastructure/ansible`). D6 remains deferred.

## 4. Verifier Token Renewal (`2026-12-18`)

The existing local verifier token at `~/.config/nasj/production-verifier.token` expires on **2026-12-18**. Before expiry:
1. Generate a replacement read-only verification token in the target environment/provider with minimal read scope.
2. Atomically replace `~/.config/nasj/production-verifier.token` (`install -m 0600 /dev/stdin ~/.config/nasj/production-verifier.token`).
3. Verify read-only connectivity without printing the token, then revoke the old token.

## 5. Production Deployment Order & Rollback Commands

1. **Pre-cutover:** Merge approved PRs (`#285` security fix if desired, `#284` deployment hardening) into `main` and wait for `CI and production` artifact + Sigstore attestation.
2. **Release Migration Approval (if schema changes are pending):** Install `/etc/nasj/approvals/<sha>` (`0600 root:root`) with exact `expand-contract <prev_sha> sha256:<bundle_digest>`.
3. **Deploy:** Trigger restricted SSH deploy (`nasj-deploy <sha> sha256:<digest> --attested`).
4. **Verify:** Check `https://<host>/api/health/ready`, `nasj-worker` status, and `readlink -f /srv/nasj`.
5. **Abort / Rollback:**
   - If `pending` exists after interruption: inspect `/var/lib/nasj-deploy/pending` and run `sudo /usr/local/sbin/nasj-bluegreen-recover` (never force-remove `pending` or auto-restore DB).
   - If activated release is unhealthy and rollback is schema-compatible: run `nasj-deploy <previous_sha> sha256:<previous_digest>` (or blue-green rollback via `nasj-bluegreen-recover`).

## 6. Consolidated Operator Actions Required

1. **Stage C Completion (Disposable Guests Only):** Provide a short-lived fine-grained GitHub PAT (`wie-challenge/website`, `Metadata: Read`, `Actions: Read`) to run `.qualification.Do1qD0/p6.2-lifecycle-20261203/run_stage_c_attested.sh --install-approval` (or without `--install-approval` if installing `/etc/nasj/approvals/2593906e7a122e4b55ae67f4ebcb4c9b1c79c488` manually).
2. **PR Merge Authorization:** Explicitly authorize merging `wie-challenge/website` PR #284 (and PR #285 / PR #270 as desired) and `wie-challenge/ai-backend` PR #3.
3. **Production Migration & Rollout Authorization:** Explicitly authorize installing `/etc/nasj/approvals/<sha>` and executing production rollout on `<VPS_IP>`.
4. **Live AI Inference Authorization (AI-P5):** Explicitly authorize provisioning `NASJ_AI_LLM_API_KEY`, `NASJ_AI_CHAT_MODEL`, and setting `NASJ_AI_LLM_PROVIDER=nvidia` (or approved provider) with spend caps.
