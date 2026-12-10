# NASJ MLOps — Experiment Tracking & Registry Guide (Phase 2)

This guide covers the shared MLflow experiment-tracking infrastructure in `nasj_ai.mlops` and `infrastructure/mlflow/`.

## 1. Architecture & Dependency Isolation

- **Tracking Server**: Standalone Docker Compose stack (`infrastructure/mlflow/compose.yaml`) running `mlflow==3.18.0` with SQLite metadata (`/mlflow/db/mlflow.db`) and persistent artifact storage (`/mlflow/artifacts` via `--serve-artifacts`).
- **Client Isolation**: `mlflow-skinny==3.18.0` is declared under `[project.optional-dependencies] mlops` in `pyproject.toml`. The Nasouj production `Dockerfile` installs only core dependencies (`--no-dev`), keeping the production assistant image untouched.
- **Database Isolation**: MLflow's SQLite store is completely separate from NASJ's commercial PostgreSQL database and Nasouj's RabbitMQ/Redis services.

## 2. Starting, Stopping & Accessing MLflow

From `ai-backend/`:

```bash
# Start MLflow on http://127.0.0.1:5000
docker compose -f infrastructure/mlflow/compose.yaml up -d --build

# Check health & logs
docker compose -f infrastructure/mlflow/compose.yaml ps
docker compose -f infrastructure/mlflow/compose.yaml logs -f mlflow

# Restart (verifies SQLite + artifact volume persistence)
docker compose -f infrastructure/mlflow/compose.yaml restart mlflow

# Stop
docker compose -f infrastructure/mlflow/compose.yaml down
```

Open the UI locally at <http://127.0.0.1:5000>.

## 3. Running Smoke Experiments

```bash
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.smoke
```

This connects to `http://127.0.0.1:5000`, creates/reuses `nasj/mlops/smoke-tests`, logs synthetic fixture metrics, dataset lineage, and an evaluation report, verifies artifact download, registers a clearly labeled artificial fixture in `nasj-mlops-smoke-test-model`, and logs lineage-only verification runs for `wisdm/v0.1.0` and `ppg_dalia/v0.1.2` if present locally.

## 4. Experiment & Metric Conventions

- **Experiments**:
  - `nasj/wellness/activity-recognition`
  - `nasj/wellness/anomaly-detection`
  - `nasj/wellness/sensor-quality`
  - `nasj/business/operational-classification`
  - `nasj/mlops/smoke-tests`
- **Split-prefixed metrics**: `validation/macro_f1`, `test/macro_f1`, `calibration/false_positive_rate`.
- **Lineage & Leakage Prevention**: `verify_and_build_lineage` validates SHA-256 manifests, rejects superseded releases (`ppg_dalia` `v0.1.0`, `v0.1.1`) unless explicitly authorized, and blocks disallowed columns (`participant_id`, `reference_hr_bpm`, `anomaly_label`, etc.).

## 5. Model Registry & Approval Safeguards

- **Model Names**: `nasj-wellness-activity-classifier`, `nasj-wellness-anomaly-detector`, `nasj-business-operational-classifier` (and `nasj-mlops-smoke-test-model` for smoke tests).
- **Lifecycle**: `candidate`, `evaluated`, `rejected`, `approved` via MLflow 3.x tags and aliases (no deprecated stage APIs).
- **Approval Policy**: `ApprovalRequest` enforces reproducible dataset lineage, clean Git tree (`git_dirty=False`), completed evaluation, non-empty `known_limitations`, runtime compatibility, and explicit human approval. MLflow tags/aliases are descriptive metadata, not an independent security boundary.

## 6. Backup, Restore & Future PostgreSQL Migration

The previous `backup_restore.sh` copied `mlflow.db` out of the running container with
`docker cp`, which can capture an inconsistent SQLite file, and it had no restore step. It now
only forwards to `backup.sh`.

```bash
# 1. Consistent backup (server stopped for the copy, SQLite online-backup API, SHA256SUMS).
bash infrastructure/mlflow/backup.sh backups/mlflow-$(date -u +%Y%m%d)

# 2. Restore into separate volumes (compose project nasj-mlflow-restore) on 127.0.0.1:5001,
#    probe the restored server through the MLflow API, then compare with the backup.
bash infrastructure/mlflow/restore_verify.sh backups/mlflow-YYYYMMDD

# 3. Remove the restored stack when the report has been archived.
docker compose -f infrastructure/mlflow/compose.yaml -p nasj-mlflow-restore down -v
```

`restore_verify.sh` exits 0 only when `nasj_ai.mlops.restore_check` finds no differences:
SQLite `integrity_check`, row counts and content digests for experiments, runs, params,
metrics, tags, registered models, model versions and aliases, SHA-256 of every artifact, and
the API probe (`restore_api_probe.py`, run inside the restored container), which checks
experiment, run, model, version and alias counts, alias resolution and artifact downloads
through the server. The original `nasj-mlflow` volumes and the backup directory are only read.
The JSON report in the report directory is the evidence for `MLOPS_BACKUP_RESTORE_PASS`.

- **Security**: `127.0.0.1` binding is for trusted local development only. Shared/staging deployments require TLS, authentication/authorization, and migrating `--backend-store-uri` to a dedicated PostgreSQL instance separate from NASJ's commercial database.

## 7. Release Packages, Signed Approval & Activation (M04–M06)

MLflow tags and manifest fields are descriptive only. `assert_model_approved_for_deployment`
(now in `nasj_ai.mlops.registry_gate`) reads two manifest fields and is kept for legacy checks;
it used to treat a missing `lifecycle_status` as `approved`, and now rejects it.

The runtime gate is `nasj_ai.mlops.release.verify_release_for_activation` (install the
`release` extra). A release package is a directory with the model files, `release.json` and
`approval.json`:

- `release.json` lists every file with its SHA-256 and role, the class ordering, feature schema,
  preprocessing parameters, runtime compatibility, dataset lineage, evaluation report (path,
  SHA-256, run, protocol, metrics), training run, git revision, intended use, prohibited uses,
  known limitations and the previous known-good release. Its canonical digest identifies the
  release. Manifests are written once and never overwritten.
- `approval.json` is an Ed25519 signature by a human reviewer over that digest, plus approver
  identity, key id, timestamp, optional expiry, intended use and approved runtime targets.
- Trust comes from an operator-controlled trust store deployed separately from artifacts: approver
  public keys, the models each approver may approve, key validity windows, revoked keys and
  revoked/retired release digests. A package cannot approve itself.

Verification fails closed with a stable reason code (for logs and metrics, never paths or
identifiers): unlisted, missing, symlinked or modified files; lifecycle not `approved`; manifest
edited after signing; unknown, revoked, out-of-scope or expired keys; bad signature; expired or
future-dated approval; revoked release; wrong intended use; runtime not approved; class ordering
or feature schema different from what the runtime expects.

`nasj_ai.mlops.activation.ModelActivationController` is what a runtime calls:

- `decide()` before each inference. It re-verifies the active package every time and returns
  `deterministic_fallback` on any problem (disabled, never activated, corrupt state file,
  tampered or revoked release). It never raises into the caller.
- `activate(package, operator_id=...)` verifies first and leaves state unchanged on failure.
- `disable(reason=...)` is the kill switch.
- `rollback(...)` re-activates the newest earlier release that still verifies and matches the
  runtime's class ordering and feature schema, and disables the slot if none does.
- `post_rollback_health()` returns a label-safe summary for post-rollback checks.

The private signing key stays with the responsible reviewer. Never sign on a reviewer's behalf,
and never commit private keys or trust stores containing them. `generate_approver_keypair` and
`sign_approval` exist for that reviewer's own use.

No NASJ model is approved today. `activity-mlp-compact-l2-v1` remains
`development_only_unapproved`.

## 8. Model-to-Sensor Compatibility (W7)

`nasj_ai.wellness.compatibility` declares each model's inputs (channels, units, sampling rate,
window, execution mode, missing-data behaviour, quality requirements, runtimes, limitations) and
each device's verified capabilities. Print the current matrix with:

```bash
PYTHONPATH=src python -m nasj_ai.wellness.compatibility
```

The bracelet firmware provides only the MPU6050 (6-axis, g/dps, 20 Hz). The historical Phase 4B
configuration used `eda_us`; that does not make EDA a universal Kumo requirement. Phase 2 tested
12 numeric IMU-derived features against the pinned Kumo checkpoint and established compatibility
for that input shape only. Its synthetic operational evaluation failed, resource use exceeded the
proposed budget, and it remains research-only. `motion_energy` is not validated against the
PPG-DaLiA definition. The activity MLP's inputs match the bracelet, but the model is unapproved
and the hardware is not physically validated.

## 9. Qualification Policies (M04)

`nasj_ai.mlops.qualification` separates three decisions: a model is **qualified** when an
independent evaluation meets an accepted policy, **approved** when a reviewer signs its release
(section 7), and **deployed** when a runtime activates it.

- A policy lists criteria (metric path in the evaluation report, `>=` or `<=`, threshold,
  rationale) and data rules (subject-level separation, session leakage checked, minimum
  participants, evaluation sets already consumed). Its canonical digest freezes it.
- A policy with any `null` threshold stays `proposed`. `accepted` needs every threshold plus
  `accepted_by` and `accepted_at`.
- `evaluate_qualification` refuses evidence produced under another policy digest, evaluation
  data first accessed before the policy was accepted, consumed evaluation sets and too few
  participants. A missing, non-finite or non-numeric metric is a failed criterion.
- `temporal_flip_rate` and `abstention_metrics` compute the two activity criteria that the
  existing evaluation report does not produce.

`configs/wellness/qualification/activity_next_proposed.json` lists the criteria the W4 brief
requires for the activity classifier (macro F1, balanced accuracy, manual-work and stationary
recall, manual-work precision, worst participant, false low motion, abstention, selective
accuracy, temporal stability, ESP32-S3 latency and parity). Every threshold is `null` on
purpose: thresholds and the minimum participant count (set to 8, the size of the previous
held-out split) are reviewer decisions. The WISDM v0.1.1 test split is listed as consumed: the
existing Phase 3 evaluation stays the record of that split and is not re-scored against new
criteria.

## 10. Model-Health Monitoring (M06)

`nasj_ai.mlops.monitoring` keeps aggregate counters per period for an activated model and
compares them with a reference profile built from the release's evaluation data:

- input drift: population stability index per feature (warn 0.10, critical 0.25 by default);
- prediction drift: PSI of the predicted class distribution;
- abstention rate increase, invalid-input rate (sensor quality) and p95 inference latency;
- fewer than 200 inferences in a period gives `insufficient_data`, not a drift verdict.

Critical alerts recommend `disable_and_review` (the activation kill switch); nothing retrains or
promotes a model. `report_to_metrics` emits only the labels `model_name`, `model_version`,
`signal` and `severity`, and `assert_label_safe` rejects any other label. With no active model
the report says `model_active=false`: there is no live drift monitoring while no model is
deployed. The synthetic scenarios in `tests/unit/test_model_monitoring.py` (stable traffic,
input shift, sensor failure, prediction collapse, abstention spike, latency) qualify the
monitor's behaviour only, not any model.

`nasj_ai.mlops.operational_monitoring` adds a synthetic-only aggregate adapter for wellness ingestion
errors, duplicate/rejected telemetry, ingestion latency, outbox backlog, processing delay, retries,
terminal failures, worker health, device sync failures, invalid sensor samples, buffer utilization,
and optional inference errors/latency. It accepts counts and quantiles only; reports contain no
wearer or device dimensions. It is deliberately not wired to the website or an active model. Its
default thresholds are examples for tests, not production SLOs. `tests/unit/test_wellness_operational_monitoring.py`
exercises healthy, overloaded, worker-down, invalid-sensor, full-buffer and inactive-model cases.

## 10.1 Durable restore evidence (M03)

The isolated restore verification completed on 2026-12-06. The sanitized counts-only record is
[`docs/evidence/mlflow-restore-2026-12-06.json`](evidence/mlflow-restore-2026-12-06.json): 4
experiments, 52 runs, 2 registered models, 2 aliases, and 254 artifact files matched before and
after restoration, and the restored API probe passed. The restore used separate local volumes and
a separate port; it did not touch production. The raw backup and detailed restore directory remain
local operational artifacts and are intentionally not committed.

## 10.2 Activity policy proposal

The 12 activity criteria remain unaccepted in
`configs/wellness/qualification/activity_next_proposed.json`. The proposed threshold review and
independent artisan evaluation protocol are recorded in
[`docs/activity-qualification-policy-proposal.md`](activity-qualification-policy-proposal.md).
Null thresholds and the proposed status are deliberate; an owner must accept a complete policy
before qualification data is accessed.

## 10.3 Reproducible artifact-backed qualification (M02)

The default CI suite remains independent of ignored data/model artifacts. Tests that conditionally
check those local releases skip when the artifacts are absent. The separate
`artifact-backed-wellness-qualification` workflow job runs only when manually dispatched with both
an HTTPS bundle URL and its trusted SHA-256. The bundle contains `data/processed/`,
`data/sources/`, `models/artifacts/`, the matching `iot/embedded/models/model_fp32.hpp`, and an embedded
`qualification-bundle.json` content manifest. Its extractor checks exact member paths, sizes and
SHA-256 values, rejects links and special files, and limits uncompressed content to 1,000,000,000
bytes and the compressed archive to 750,000,000 bytes. The installer requires the trusted archive
SHA-256 as an explicit argument, checks a local sidecar when present, and refuses to merge into a
pre-existing artifact tree with extra or different files. The content manifest records source
revisions, dataset lineage, preprocessing/configuration metadata and declared license inventory;
manifests without a license declaration are listed explicitly. A `.manifest.json` sidecar records
the archive digest and size. This job runs the artifact-backed WISDM, anomaly and portable firmware
parity suites. Pinned raw WISDM and PPG-DaLiA digests are in
`data/sources/*.yaml` and are enforced by dataset download and import commands.

The verified qualification bundle supplies the IoT FP32 model header for parity.
The manual job needs no IoT repository credential. Run firmware compilation and
C++ parity locally in IoT. Hosted AI CI and production delivery to Felcloud retain
their existing controls.

No immutable qualification bundle URL has been provisioned in the repository's artifact store yet.
An authorized maintainer must publish the bundle to an HTTPS object with retention and access
controls, then provide its SHA-256 to the manual workflow. Example bundle creation from a clean
NASJ checkout after restoring the immutable research artifacts:

Local artifact-backed qualification was run on 2026-12-07 using the existing ignored dataset and
model artifacts. The historical temporary bundle was 363,752,475 bytes with SHA-256
`1b1fb2942e242c0cff67c01212639c2d0d500ac86d8d91652f26812e05242e5c`; safe extraction and the
six artifact-dependent suites passed 30 tests with no failures or skips. Sanitized evidence is in
[`docs/evidence/wellness-qualification-local-2026-12-07.json`](evidence/wellness-qualification-local-2026-12-07.json).
That archive was deleted. Its digest is historical evidence and must not be reused. Regenerate
and retain a new archive outside Git; it will have its own digest. This local result does not pass
M02's trusted hosted retrieval gate, which still requires an access-controlled immutable HTTPS
object and its trusted release record.

```bash
uv run --frozen python scripts/create_wellness_qualification_bundle.py \
  --iot-header ../iot/embedded/models/model_fp32.hpp \
  --output "$HOME/.local/share/nasj/wellness-qualification/wellness-qualification.tar.gz"
BUNDLE_SHA256="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["archive"]["sha256"])' \
  "$HOME/.local/share/nasj/wellness-qualification/wellness-qualification.tar.gz.manifest.json")"
uv run --frozen python scripts/unpack_wellness_qualification_bundle.py \
  "$HOME/.local/share/nasj/wellness-qualification/wellness-qualification.tar.gz" \
  --expected-sha256 "$BUNDLE_SHA256"
```

Keep the archive and its `.manifest.json` sidecar together outside Git and make both read-only
after verification. Do not publish restricted raw data to a public artifact store. The hosted
manual job requires an access-controlled HTTPS object and the exact digest recorded in the sidecar.

The replacement bundle was generated, installed and qualified on 2026-12-07. Its retained local
archive digest, exact revisions and 30/30 test result are recorded in
[`docs/evidence/wellness-qualification-retained-2026-12-07.json`](evidence/wellness-qualification-retained-2026-12-07.json).
The hosted M02 gate remains blocked on an authorized immutable HTTPS location and trusted
URL/digest configuration.

The URL and expected digest must come from a trusted release record. Until that object is published,
CI does not claim the artifact-backed qualification job ran; local execution can use the immutable
verified artifacts supplied separately.

## 11. Python Wellness Worker

Not built, by decision: see `docs/contracts/wellness/adr/0012-python-wellness-worker-activation-criteria.md`
in the docs repository (status: proposed). Live summaries stay owned by the website TypeScript
module (ADR 0007); a Python worker is reconsidered only when it has a verified, compatible,
consented model workload that fits the production host.

## Private physiological research retention (K02)

The [Kumo research importer](kumo-research-import.md) adds local M01 frozen evidence
lineage verification and local M02 private artifact retention. Hosted artifact
qualification, licensing, and production release qualification remain open. The
importer publishes to a private content-addressed store independent of serving and
MLflow.

## Historical physiological research tracking (K03)

The [historical Kumo ingestion guide](kumo-mlflow-history.md) records M03 local
qualification for the frozen Kaggle package. It links the verified experiment
and every historical run, and documents privacy, repeat import, and recovery.

## Physiological research catalog (K04)

The [Kumo research catalog](kumo-research-catalog.md) records M02 private
descriptor lineage, the M03 historical run association, and the M04 archived
contract and resource findings. The descriptor is outside serving discovery.
Executable registry creation remains deferred pending offline qualification.

## Physiological research governance (K05)

The [Kumo governance decision](kumo-research-governance.md) records M04
historical diagnostics and consumed evaluation partitions, and the M05
frozen research identity exclusion. Production activation remains denied.
The boundary matrix documents the checks exercised and the remaining runtime,
independent evaluation, and approval work.

## Isolated offline physiological interface (K06)

The [Kumo offline interface guide](kumo-offline-physiology.md) records W03
engineered-input and window coverage, W05 synthetic worker and scoring tests,
M04 offline interface evidence, unchanged M05 governance, and M06 offline
failure outcomes. Actual runtime, physical sensors, and live monitoring remain
outside the qualified scope.

## Statistical physiological baselines (K07)

The [baseline preservation guide](kumo-statistical-baselines.md) records the
exact frozen definitions and thresholds, read-only historical verification,
and synthetic arithmetic checks. It reuses K06 input and preprocessing and
leaves production eligibility and live monitoring unchanged.

## Private physiological research recovery (K08)

The [private recovery guide](kumo-private-recovery.md) extends local M02 and
M03 recovery to the frozen research package, descriptor, decision, and full
MLflow store. K08 uses a read-only consistency fence and restores to a
separate loopback service. Offsite recovery and runtime reproduction remain
outside this scope.

## Physiological integration review (K09)

The [K09 qualification report](kumo-k09-qualification.md) consolidates the
review across M01–M06 and records the limits of production authorization,
offline numerical parity, and local recovery.

## Physiological research handover (K10)

The [K10 research handover](kumo-research-handover.md) records the final
research-scope disposition, frozen artifact and experiment lineage, repeat
commands, and M01–M06 traceability. K09 closed as
`K09_RESEARCH_INTEGRATION_QUALIFICATION_PASS_WITH_DOCUMENTED_EXCEPTION`.
The exception covers the externally blocked managed scan for this private
research scope. `PRODUCTION_ACTIVATION_DENIED` remains in force.

The [physiological integration diagram](kumo-physiological-architecture.md)
shows the archive, offline interface, research MLOps and operational
authorization boundaries. The [W01–W05 traceability matrix](wellness-w01-w05-traceability.md)
ties host and build evidence to its verified scope and records physical
and operational qualification gaps.
