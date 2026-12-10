# NASJ — Phase 7A: Repository Consolidation & MLOps CI/CD Qualification

## 1. Repository Structure (4 Independent Git Repositories)

- `ai-backend/` (`feat/wellness-dataset-engineering`): Python `>=3.12,<3.15` (`uv`), FastAPI Nasouj assistant, wellness dataset engineering, TinyML training/evaluation/export, statistical & Kumo anomaly research, local MLflow infrastructure, deterministic Python wellness summaries, and MLOps lifecycle/approval controls.
- `iot/` (`main`): TypeScript `@nasj/wearable-simulator` (`iot/simulator/`) and portable C++17 TinyML classifier (`iot/embedded/`). Physical bracelet firmware (`iot/firmware/`) remains deferred/unqualified on hardware.
- `website/` (`fix/remove-duplicate-escrow-panel`): `pnpm` monorepo (`@nasj/contracts`, `@nasj/api`, `@nasj/web`) hosting commercial NASJ marketplace, Nasouj, DHMAD sandbox, and the private `/wellness` dashboard & `/api/v1/wellness/me/*` endpoints (zero Python/PyTorch/MLflow/Kumo runtime dependencies).
- `docs/` (`main`): Product requirements, backlog, and architecture trackers.

## 2. AI Architecture & Status Classification

| Component | Status | Runtime Location |
| --- | --- | --- |
| Nasouj conversational assistant | Completed software | `ai-backend/` + `website/` |
| Deterministic wellness summaries & `/wellness` UI | Completed software | `website/packages/contracts/src/wellness.ts`, `apps/api`, `apps/web` |
| TinyML activity classifier (`activity-mlp-compact-l2-v1`, `77→32→16→4`, FP32, `3,092` params) | Prototype candidate (`development_only_unapproved`) | `ai-backend/models/artifacts/wellness/activity/selected/v0.2.0/`, `iot/embedded/` |
| Rolling MAD & NVIDIA Kumo Anomaly | Research-only (not deployed) | `ai-backend/src/nasj_ai/wellness/anomaly/`, `ai-backend/research/` |
| Physical ESP32-S3 bracelet, BLE/Wi-Fi sync, `POST /api/v1/wellness/me/telemetry` | Deferred (`503 PHYSICAL_INGESTION_DISABLED`) | Deferred |

## 3. Dataset Lineage & TinyML Summary

- **Activity**: `wisdm_watch_activity:v0.1.1:44bc79d8629e` (WISDM smartwatch ADL proxy; 4 classes: `manual_work_proxy`, `other`, `stationary_proxy`, `walking`; 8 held-out test participants).
- **Physiology / Anomaly**: `ppg_dalia_wellness:v0.1.0` (PPG-DaLiA).
- **TinyML Model**: `activity-mlp-compact-l2-v1` (`v0.2.0` selected bundle, `v0.1.0` C++17 FP32 export), training run `c8874ab95fde4692b72408235b34fdd1`, final evaluation run `58747bf9b8614792bd3c7cc83feb56ed`.
- **Kumo Comparative Research**: Kumo remains research-only; neither Kumo nor Rolling MAD is deployed to production or exposed to wearers.

## 4. Model Registry, Artifact Management & Lifecycle Controls

- **Local MLflow (`ai-backend/infrastructure/mlflow/`)**: `mlflow==3.18.0`, bound to `127.0.0.1:5000`, backed by persistent Docker volumes (`mlflow-db` SQLite + `mlflow-artifacts`), containing active experiments (`nasj/mlops/smoke-tests`, `nasj/wellness/activity-recognition`, `nasj/wellness/anomaly-detection`, `52` runs) and registered models (`nasj-mlops-smoke-test-model`, `nasj-wellness-activity-classifier`).
- **Frozen Export Checksums**:
  - `iot/embedded/models/model_fp32.hpp`: `870ffa93aa8869ddde8f3cbc3e6b03efcc92737fe95e403acfea83a42aa52888`
  - `iot/embedded/models/model_int8.hpp`: `d6e1bb9d9db223149027035c04952627bbfd551213e53a8b2ad448ee51eac4cf`
- **Lifecycle & Approval Gate (`nasj_ai.mlops.registry`)**:
  - States: `candidate`, `evaluated`, `rejected`, `approved`, `retired`.
  - `ApprovalRequest` + `ModelRollbackMetadata` + `assert_model_approved_for_deployment` enforce human approval, clean git state, reproducible dataset lineage, checksum match, runtime compatibility, and known limitations. Unapproved models (`development_only_unapproved`) are rejected before promotion.
  - Cross-repo verification command: `PYTHONPATH=src .venv/bin/python scripts/verify_model_artifacts.py`.

## 5. CI/CD Workflows & Production Deployment Safeguards

- **`ai-backend/.github/workflows/ci.yml`**: Matrix Python `3.12` & `3.14`, `uv sync --locked --all-extras`, `ruff check`, `ruff format --check`, strict `mypy`, `pytest`, `check_content.py`, `pip-audit`, `uv build`, isolated wheel import check.
- **`iot/.github/workflows/simulator.yml`**: `simulator` job (`pnpm install --frozen-lockfile`, `pnpm audit --audit-level=high`, `lint`, `typecheck`, `test`, `build`, `demo`) + `embedded` job (frozen model SHA-256 verification, GCC & Clang C++17 builds + `make test`, ASan + UBSan `make sanitize`).
- **`website/.github/workflows/ci.yml` & `checks.yml`**: Single production target (`https://nasj-platform.ddns.net`, no staging website), branch gate (`main`), `required` job gate, `gitleaks`, `semgrep`, `actionlint`, `zizmor`, `pnpm audit`, immutable release tarball + SHA-256 + `actions/attest` + `postgres:16.11-alpine` smoke test, `concurrency: nasj-production`, and `scripts/deploy/deploy.sh` (`flock`, trusted path checks, `prisma migrate deploy`, health checks, and automatic `switch_to "$old_target"` rollback on failure).

## 6. Security Boundaries, Backup & Reproduction Commands

- Commercial NASJ APIs reject wearable fields; `/wellness` enforces wearer-only self-access (`401`/`403` for unauthenticated/admin/cross-wearer) and `POST /api/v1/wellness/me/telemetry` returns `503 PHYSICAL_INGESTION_DISABLED`.
- MLflow backup & integrity check: `bash infrastructure/mlflow/backup_restore.sh`.
- MLflow restart persistence test: `docker compose -f infrastructure/mlflow/compose.yaml restart mlflow`.
