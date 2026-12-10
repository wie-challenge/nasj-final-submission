# Wellness PR qualification and rollout readiness

> **Historical.** The device integration described here was removed on 10 December 2026. See the
> [wearable boundary](../05-iot/wearable-overview.md).

This runbook records a safe review and merge sequence for website #307/#308, AI #10,
and IoT #5. It does not authorize a merge, production migration, deployment, physical
telemetry, or model activation.

## CI and rollout acceptance

Website and AI retain hosted CI and authorized automatic production delivery to the
existing Felcloud VPS. IoT qualification runs locally, including firmware target builds
and resource checks. Firmware flashing is manual.

Website E2E verifies the pinned simulator snapshot in `vendor/iot` and runs it
through authenticated HTTPS, NestJS, PostgreSQL, the worker, and the browser
dashboard. No private checkout credential is required. Refresh the snapshot from a
reviewed IoT commit and require connected browser E2E to pass on each refresh.
AI artifact qualification reads the model export from its existing verified bundle.

## Review and merge order

All merges require completed required checks, independent review, and the relevant
authorization. Safe dependency order after those gates are satisfied:

1. **IoT #5** — simulator transfer evidence and disabled-by-default firmware sync
   policy. It supplies the exact simulator commit consumed by the website E2E. This
   PR does not qualify physical transport or authorize telemetry.
2. **AI #10** — dataset integrity, artifact retrieval hooks, qualification proposal,
   and synthetic monitoring. The artifact-backed job remains skipped until a trusted
   durable artifact URL and digest are configured. No model is approved by merging it.
3. **Website #308** — deployment diagnostics. It may be merged only after its checks
   and deployment-script review pass. It improves future failure localization; it does
   not prove the root cause of run `47706138435` is fixed.
4. **Website #307** — persistent wellness API, migration, processing and dashboard.
   Merge last, after hosted E2E passes with the vendored IoT simulator and after migration,
   consent, retention, backup and deployment approvals are recorded.

Website `main` pushes currently have `PRODUCTION_DEPLOY_ENABLED=true`. Merging either
website PR can start the production release/deployment workflow. Before a merge that
is not explicitly approved to deploy, an authorized repository owner must disable that
variable and verify that the deployment job is skipped. Restore it only for a separately
authorized, reviewed production release. Do not rely on the PR's draft state to prevent
a main-branch deployment.

## Production database migration controls for #307

The migration is additive: `20261206120000_wellness_persistence`. Its SQL was exercised
against disposable PostgreSQL 16 and 17 and the migration safety check verifies the
pre-existing schema and rows. That is not a production backup or an authorization to
apply it.

Before any production migration:

1. Record the approved code SHA, migration name, current schema/migration status, and
   the expected additive DDL. Confirm the active application release and that both the
   current and candidate application versions tolerate the expanded schema.
2. Follow the existing [production deployment recovery runbook](../07-operations/deployment.md):
   obtain a fresh off-host Neon recovery point, verify the encrypted local archive,
   and independently restore the off-host backup to an isolated PostgreSQL 16 instance.
   The protected `backup-before-migrate` hook must succeed for the exact candidate SHA.
3. Confirm the production database is still on its expected migration head and that
   the approved artifact and migration checksums match the reviewed PR. Take the
   authorized maintenance window and stop only the services required by the approved
   deployment procedure.
4. Apply the reviewed artifact's pending migrations once using the deployment's
   controlled `pnpm db:migrate` / Prisma `migrate deploy` path. Capture the command
   result without printing connection strings, credentials, or health-data payloads.
5. Verify `_prisma_migrations`, API readiness, dashboard no-data behavior, worker
   health, outbox backlog, and the exact active release SHA. Use synthetic fixtures only.
   Do not enable physical ingestion or model inference during this verification.

Prisma migrations are append-only. **Do not roll back by dropping these tables or
reversing the migration.** On application failure, use the existing blue/green code
rollback only if the previous application version is compatible with the expanded
schema. Preserve the migration and data, stop further deployment, and prepare a
reviewed forward-fix. Restoring a database backup is a separate, explicitly authorized
recovery decision with assessed data-loss implications; never do it automatically.

## Production-impact classification and explicit gates

| PR | Production impact if merged to protected main | Gate before merge/deploy |
|---|---|---|
| IoT #5 | No physical networking is enabled; repository release/deploy workflow must still be reviewed. | Required IoT checks; owner review; keep physical telemetry and model activation disabled. |
| AI #10 | MLOps code may enter the backend release path; no approved model or Kumo runtime is added. | Python 3.12/3.14 checks; configure artifact source before claiming artifact-backed qualification; owner/model approval remains separate. |
| Website #308 | Changes automatic deployment diagnostics on the website server path. | Hosted checks, deployment-script review, production deploy authorization; no claim of original failure resolution without server evidence. |
| Website #307 | Adds production database objects and API/dashboard paths; a main push can run the website deployment automatically. | Hosted PostgreSQL 16/17 and real browser E2E, approved backup/restore drill, reviewed migration and retention/consent governance, explicit production authorization. |

Physical collection, TinyML/Kumo inference, real-data retention periods and production
migration/deployment each require separate qualification and explicit authorization.
