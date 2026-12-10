# K09 research integration qualification

Scope is the K02–K08 working-tree integration against base
`218466c58a0300ec6bf49e053f6e0d6f928fd58b`. The private evidence and MLflow
checks use verification operations. No model execution or production mutation
is part of qualification.

## Architecture and dependency matrix

| Boundary | Interface and dependencies | Failure and coverage | Remaining limit |
| --- | --- | --- | --- |
| K02 archive and store | Import CLI, bounded gzip/tar reader, hashed index, private POSIX staging | Path, link, size, inventory, interrupted and concurrent publication fixtures. Extraction reads the verified private staged archive. | Private owner and host administrator are trusted. Metadata verification is not a signature. |
| K03 history | Plan and verification CLI, K02 evidence, optional MLflow client, loopback proxy | Deterministic source IDs, metric histories, tags, provenance, conflict and partial-run reconciliation tests. | The per-account lock covers this importer on one host. Other users and clients can write independently. Multi-run import is not atomic. |
| K04 catalog | Strict private descriptor, K02 and K03 lineage | Digest, lock, atomic publication and repeated verification fixtures. | Executable registration deferred. |
| K05 governance | Diagnostic qualification, release verification, trusted Ed25519 approval, compatibility and activation | Signed-release, key scope, fallback, rollback, and research digest rejection fixtures. | Future physiological serving needs a positive executable acceptance policy and enforced qualification binding. |
| K06 interface | Optional NumPy, engineered schema, causal windows and injectable synthetic transport | Fixed shapes, quality rules, masking, no hidden-target influence, deadlines and null failure results. | No real worker, OS memory limit, or uncooperative-worker termination guarantee. Runtime numerical equivalence remains pending. |
| K07 baselines | Shared K06 scaler and quality gate, pure NumPy predictors, read-only evidence view | Persistence at 89, median over 60–89, EWMA initialized at 0 with alpha 0.1, linear trend fit on 0–29 and evaluated at 39. Synthetic tests cover float precision, leakage and strict thresholds. | Frozen cohorts are consumed. Operational model selection remains pending. |
| K08 recovery | Online SQLite backup, local filesystem watches, versioned manifest and separately mounted MLflow | WAL, concurrent mutation, hash mismatch, unsafe paths and interrupted staging fixtures. Restore checks all SQLite tables, artifact proxy files and K02–K07. | Supported for a quiescent or coordinated local source. Independent database and artifact writers do not have a shared transaction. |

Dependencies flow from recovery and audits to the research verification modules,
then to private storage and tracking. The production application does not import
the offline worker or the research lineage chain. K06 and K07 share the frozen
scaler. The K07 decimal audit view preserves its own schema and does not expand
the serving model schema.

## Findings register

| ID | Severity | Finding and impact | Disposition and evidence |
| --- | --- | --- | --- |
| K09-01 | Low | Synthetic worker JSON accepted duplicate members because the typed parser retained only one value. Ambiguous identity or output fields could pass the protocol parse. | Fixed with the existing strict duplicate-key parser before typed decoding. The duplicate response regression expects execution failure and an absent threshold result. |
| K09-02 | Medium | The generic signed-release verifier authenticates manifest bytes, expected intent/schema and signed approval. It does not independently inspect executable formats or bind a fresh M04 verdict. A digest denylist only covers known byte identities. | No physiological loader, registry resolver, background worker or route reaches production. Keep this candidate excluded. Before introducing a serving path, require typed executable formats, validate actual inputs and outputs, and bind an accepted fresh qualification verdict to the signed release. Existing approved-model compatibility is preserved. |
| K09-03 | Medium | K08 detects changes during observation but cannot prove database and artifact writers completed a joint application transaction before observation started. | Use quiescent or coordinated writers. Existing WAL and concurrent mutation tests exercise rejection during capture. The isolated drill verifies this snapshot, not arbitrary concurrent writes. |
| K09-04 | Informational | NumPy and the historical Torch implementation can differ in reduction arithmetic and floating-point roundoff. | Synthetic tolerance tests qualify the interface only. Full runtime and device parity remain open. |

## CI and privacy

The existing workflow runs on Python 3.12 and 3.14 with locked extras.
Synthetic tests need neither private artifacts nor a GPU, and no hosted run was
triggered. Five expected skips refer to historical local artifacts or sibling
checkout fixtures: statistical v0.1.0, Kumo v0.1.0, Phase 4C comparison v0.1.0,
WISDM v0.1.1, and Phase 7A artifacts or the IoT checkout. These are environment
coverage limits. Preserve that separation in hosted CI.

The source inventory covers tracked edits and non-ignored new integration files,
plus dependency and workflow inputs. Keep large artifacts, participant data,
keys, databases, reports containing private payloads, and virtual environments
out of Git and release packaging. K03 provenance remains aggregate-only.

## PR #10 and commit plan

Read-only comparison against draft head
`3f78a0f9259c6df92ccec0f8bde668edd9f88e62` shows shared editing in
`docs/mlops.md`. The draft's IMU modules, retention bundle and operational
monitoring are separate from the physiological protocol. Dependency locks,
release verification and the recovery scripts have no direct draft overlap.
Land or reconcile the IMU work first, then replay and retest this integration
against the resulting base. Preserve both traceability sections. Suggested
local commits after approval are private import and history, catalog and
governance, offline interface and baselines, and recovery and qualification.

## Repeat validation

Run from the feature worktree. Pass the verified backup and expected manifest
digest from the K08 guide. The restore command below starts and stops its own
temporary loopback verification service.

```sh
uv sync --locked --all-extras
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests scripts
uv run pytest -o addopts='' -q -rs
uv run python scripts/verify_wellness_contracts.py
uv run python scripts/check_content.py
uv run python scripts/deploy/test_nasj_ai_deploy.py
uv pip check --python .venv/bin/python
uv build
uv run python -m nasj_ai.mlops.kumo_recovery verify-restored \
  --backup-dir "$backup" --expected-manifest-sha256 "$sha" \
  --restore-dir "$restored" --restored-uri http://127.0.0.1:5548
```

Repeat the test and packaging checks in separate environments selected with
`UV_PYTHON=3.12` and `UV_PYTHON=3.14`. The K08 77.868-second measurement
was repeat verification only. RTO and offsite recovery remain unqualified.

## M01–M06 traceability

- M01 frozen dataset evidence and lineage are locally verified. Both held-out partitions remain consumed.
- M02 private artifact integrity and local recovery are verified. Hosted retention, offsite recovery and redistribution permissions remain open.
- M03 historical tracking and local restoration are verified. Cross-host import transactions remain outside scope.
- M04 archived evaluation and synthetic interface qualification are separate from executable or operational qualification. Exact seed-42 replay failed, and bitwise and full computational reproduction remain unestablished.
- M05 production activation remains denied. Registry mutations and production promotion were outside scope.
- M06 structured offline failure reporting is tested. Live monitoring remains pending.

K10 should consolidate these records and preserve the unresolved publication
provenance, licensing, physical sensor, clinical, CPU/GPU parity, runtime,
production resource and disaster recovery limits.

## Local regression results

Python 3.12.15 reported 405 passed and 5 skipped in 6.41 seconds. Python
3.14.10 reported 405 passed and 5 skipped in 6.50 seconds. Ruff, mypy,
wellness contract and content checks, deployment-script fixtures, locked
dependency installation, package builds and isolated API/worker imports
passed. The core wheel imports did not load NumPy, MLflow or Torch.
Both final wheels and source distributions passed a targeted member-name
inventory scan. A targeted source secret-pattern scan found no matches.

The 2026-12-08 locked dependency audit used pip-audit with exported hashes
and the default PyPI vulnerability service. It reported no known vulnerabilities
in that scope. Other advisory sources were outside this check.

The managed security scan backend was unavailable in this session. This
report records local defensive inspection and regression evidence without
claiming the managed review completed. The generic release contract gap in
K09-02 remains open. The combined K09 qualification is partial.

## K09B model authorization

The original K09-02 reproduction exercised a controller that accepted a
trusted synthetic signature over opaque header bytes and had no mandatory M04
evidence check. That confirmed an unenforced authorization contract at the
controller boundary. The shipping API and worker do not instantiate the
controller or load candidates, so a production execution bypass was not
demonstrated. The generic verifier continues to authenticate the package and
human approval. The controller now adds a mandatory positive authorization
decision at every model selection point.

### Call paths and trust boundaries

- **API and worker startup.** The service entry points have no release or
  registry discovery or model loading. Controller startup in the fixture calls
  `decide()` and revalidates the configured path and pinned release digest.
  Invalid state, absent profiles and rejected releases lead to deterministic
  fallback.
- **Explicit activation and local state.** `activate()` verifies the signed
  release before parsing executable bytes and checking M04 evidence. State
  stores a digest and a path. Editing either cannot establish model
  eligibility. The accepted policy, protocol and feature/preprocessing profile
  come from trusted application setup. There is no environment override for
  that profile or for model discovery.
- **Registry discovery and aliases.** Tracking and recovery inspect metadata.
  A catalog descriptor, tag or alias supplies no authorization. If a future
  caller resolves an alias to a path, the path is subject to the same checks.
- **Fallback and rollback.** Fallback selects the deterministic application
  behavior. Rollback checks signed identity and current authorization for each
  historical path, skips ineligible targets and disables the slot when none
  qualify. Key and release revocation and configured expiry also apply.
- **Offline evaluation and firmware.** Historical MLP/RF development loaders
  and numeric export tools are offline paths outside the controller. Legacy
  Joblib loading is confined to offline workflows with trusted local inputs.
  C++ headers and firmware binaries are outside this Python gate.
- **Physiological research.** K02–K05 preserve and verify lineage and research
  governance. K06/K07 consume research-only contracts. No research pipeline
  registers an executable model or reaches an application serving loader.

### Format and evidence binding

The controller has one positive profile for the Python activity classifier.
Its capability identifier is `nasj.numpy-activity-mlp/1`. The format uses the
numeric NPZ names emitted by the existing TinyML exporter. The validator
accepts only stored NPY v1 arrays with little-endian float32 or float64 values,
finite coefficients and biases, positive scales, bounded shapes, and layer
connections that match the input count and signed output classes. The
archive and its total member sizes are capped at 1 MiB, with at most fourteen
unique members and a 1 KiB array-header limit. Parsing is in memory and
excludes object arrays and archive extraction. The controller supplies the
validated immutable byte snapshot. A serving adapter would have to consume
that snapshot and be separately integrated.

The signed release covers `qualification.json`. The evidence binds the exact
model, version, weight digest, evaluation run and report. A non-circular
candidate digest over the remaining signed manifest binds the artifact
inventory, feature contract, class ordering, preprocessing and runtime.
The numeric activity format has no separate runtime threshold contract.
M04 policy thresholds are bound by the accepted policy digest. Verification
recomputes the M04 result from evidence. The accepted policy must predate
first evaluation-data access. Evaluation must precede human approval, and
the operator can enforce freshness when the approved policy requires it.
Verification performs no new evaluation and consumes no partition. M04
checks the accepted policy's consumed dataset IDs and participant minimum.
Verification of dataset provenance and independence remains a responsibility
of the trusted qualification and approval process.

Keeping cryptographic verification generic preserves historical release
inspection. Putting the authorization check only in a future serving
integration would leave controller state and rollback under-gated. Reusing
the offline Joblib loader would add arbitrary object deserialization to
the controller. The existing synthetic signed headers can still be
verified for integrity and authenticity. An older deployment package without
bound evidence is ineligible and falls back deterministically. A migration
requires a supported numeric package, applicable independent evidence under
an accepted policy and newly scoped approval.

### Findings disposition

- **K09-01 Low, closed.** The strict duplicate-key regression remains in
  place for offline responses.
- **K09-02 Medium, closed at the controller.** Synthetic valid signatures
  over unsupported bytes and missing or mismatched evidence are rejected.
  Numeric activity activation, state revalidation, signed-digest checks,
  revocation-aware rollback and deterministic fallback are covered. Actual
  operational migration and a serving consumer remain deferred.
- **K09-03 Medium, recovery limitation retained.** SQLite online backup
  supplies database snapshot consistency. Filesystem change detection
  supplies evidence over the observation interval. Coordination or
  quiescence is required across independent writers. The local drill
  establishes neither an RTO nor physical disaster recovery.
- **K09-04 Informational, runtime qualification pending.** The protocol and
  tolerance fixtures cover synthetic arithmetic. Historical Torch parity,
  actual Kumo execution and physical deployment remain unqualified.
- **Managed scan, external blocker.** This session exposes no managed scanner
  action, and the repository workflow only configures a dependency audit.
  The service-side cause of the missing integration is unverified.
  `MANAGED_SECURITY_SCAN_BLOCKED_EXTERNAL` keeps K09 partial.

### Proposed local commits

Retain the four K09 integration groupings. Add a fifth local commit for
mandatory model authorization, synthetic regressions, immutable K05
verification compatibility and the K09B findings. Reconcile with the IMU
draft in its own review. Keep private evidence and audit logs outside Git.

### K09B verification results

Python 3.12.15 and 3.14.10 each passed 423 tests with the five expected
local-artifact skips. Both passed mypy, contract and content checks,
deployment-script fixtures, dependency consistency, package builds, and
core wheel imports in fresh environments without NumPy, Torch, CuPy or
MLflow. Ruff check, format and changed-module security rules passed.
The source-wide security rule output remains available in the private
acceptance evidence. It includes existing assertions, offline subprocesses,
SQLite schema-derived SQL and the recovery container network binding.
The recovery service published its host port only on loopback.

The live K02–K07 results matched the prior K09 results and the isolated
restoration. K05 revalidated the historical publication by its pinned
content digest and recomputed the decision from current verified inputs,
using the original implementation identity for comparison. The K08 backup
and the isolated restored service verified 314 artifact proxy files and
the original registry identities. The temporary service stopped after
verification. Live registry reads matched the backup. The original K09
evidence and verified backup remain separate from K09B evidence.
