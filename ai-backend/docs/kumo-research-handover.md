# K10 private Kumo research integration handover

The private research integration is complete under
`KUMO_RESEARCH_MLOPS_INTEGRATION_PASS`. This status covers artifact retention,
historical tracking, research governance, offline interface verification,
local recovery, security review, and handover. Operational qualification
remains pending and `PRODUCTION_ACTIVATION_DENIED` applies.

## K09 closure and managed scan exception

On 2026-12-08 the project owner explicitly accepted the completed local security
qualification for the private NASJ physiological research integration. The
K09B register contains no unresolved critical or high-severity findings.
K09-01 and K09-02 are closed in scope. K09-03 records the local recovery
consistency limitation. K09-04 records pending runtime qualification.

- `K09_RESEARCH_INTEGRATION_QUALIFICATION_PASS_WITH_DOCUMENTED_EXCEPTION`
- `LOCAL_SECURITY_QUALIFICATION_PASS`
- `MANAGED_SECURITY_SCAN_BLOCKED_EXTERNAL`
- `MANAGED_SCAN_EXCEPTION_ACCEPTED_FOR_RESEARCH_SCOPE`
- `PRODUCTION_ACTIVATION_DENIED`

The managed scan remains externally blocked and the service-side cause is
unverified. The exception applies only to this private research integration.
Production approval, public distribution, and later operational qualification
remain separate decisions. The [K09 and K09B qualification report](kumo-k09-qualification.md)
preserves the historical partial outcomes and supporting evidence.

## Phase outcomes and architecture

- **K01 — Static artifact qualification passed.** All four exact source
  filenames were located on the Linux Desktop. Independent archive and
  lineage checks covered 295 members, 293 indexed files, 195 protected
  hashes and 58 evidence links. The archive did not supply raw datasets or
  the upstream repository, and the reported seed-42 replay failed.
- **K02 — Private import verified.** The content-addressed importer checks
  frozen hashes, bounded gzip/tar structure, paths, inventory and evidence
  links. Owner-only staging, a digest lock and atomic publication support
  recovery from interruption. Archive identity is
  `3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea`.
  Receipt identity is
  `876dabad73b74d916bb6141f1e75a51414cedf9da3bd9a96591d678b85ffbcb6`,
  and receipt SHA-256 is
  `c9e103172ba85f8586a12d6caf48a903e1cdb9c73b26bd9edf6fc929376e3792`.
  [Import, storage, and pinned hashes](kumo-research-import.md)
- **K03 — Historical ingestion verified.** The loopback MLflow experiment
  `nasj/wellness/physiological-anomaly-detection` (ID `5`) retains 20
  historical runs, including canonical run `04d2025ade094f3a9a07b7f003db02b4`.
  Its 2,478 metric points and 138 parameters preserve the comparison,
  ablation, latency, memory, reconstruction and uncertainty records.
  Aggregate provenance binds source hashes, dataset and split manifests,
  protocols, model/source revisions and resolved environment. Ingestion is
  resumable and verifies the existing batch before accepting a repeat.
  [All 20 run IDs and metrics organization](kumo-mlflow-history.md)
- **K04 — Research descriptor verified.** The private catalog names
  `nasj-kumo-physiological-v1` and binds the package and historical run.
  `EXECUTABLE_MODEL_REGISTRATION_DEFERRED` applies. The live inventory
  matched the two existing model versions and two aliases in the pinned
  backup. [Catalog and registry isolation](kumo-research-catalog.md)
- **K05 — Research qualification decision verified.** The immutable
  research decision records eligibility denial and preserves the candidate,
  policy, checkpoint, and threshold references. The epoch-4 checkpoint SHA-256 is
  `bc34ee8b858bdd87f00e638c302c68dda09068610486c6817d2d80a009680002`.
  Frozen thresholds SHA-256 is
  `f6bb423c44c8de7c2d43d91c93976e6db826c4d760ec9a61e265f9e0e641d7dc`.
  [Research governance and decision](kumo-research-governance.md)
- **K06 — Archived interface contract verified.** The isolated offline
  interface validates sensor, feature, window and output contracts, and
  returns structured failure when execution or inputs are invalid. Interface
  qualification used synthetic fixtures.
  `ACTUAL_KUMO_RUNTIME_QUALIFICATION_PENDING` applies.
  [Offline interface and environment specification](kumo-offline-physiology.md)
- **K07 — Statistical baseline evidence verified.** Persistence, rolling
  median, EWMA and linear trend retain their archived definitions and frozen
  thresholds. The offline compatibility evidence regenerated its published
  identity. `STATISTICAL_OPERATIONAL_QUALIFICATION_PENDING` applies.
  [Baseline evidence and compatibility](kumo-statistical-baselines.md)
- **K08 — `LOCAL_RESEARCH_RECOVERY_VERIFIED`.** Backup identity is
  `53444e38a0043b4ef7c2401118e33303c9e84eec1dbdd07c6a1fd985b17a198a`.
  The 617-file backup and isolated restoration verified 71 SQLite tables
  and 314 artifact proxy files. K09B repeated restoration verification in
  90.264 seconds and stopped the loopback restore service. SQLite snapshots
  and filesystem change detection require coordination or quiescence across
  independent writers. The drill provides no RTO or physical disk-loss
  assurance. `OFFSITE_DISASTER_RECOVERY_PENDING` applies.
  [Backup and restoration commands](kumo-private-recovery.md)
- **K09 — Pass with documented exception.** Both Python 3.12 and 3.14 passed
  423 tests with five expected local-fixture skips. Ruff, mypy, contracts,
  content, deployment fixtures, locked dependency checks, package builds,
  and isolated core wheel imports passed. Dependency audits reported no
  known vulnerabilities in the audited locked environments. The K09B gate
  requires numeric format validation, a compatible profile, signed release
  approval and exact M04 evidence on every controller decision. Startup
  state, explicit activation and rollback share the gate and fall back
  deterministically. [Authorization paths and tests](kumo-k09-qualification.md#k09b-model-authorization)
- **K10 — Documentation and traceability complete.** This handover links
  the phase guides and records the exception, traceability, repeat commands,
  worktree state and operational prerequisites. K10 used documentation and
  read-only evidence checks.

The existing API and worker stay independent of private evidence, the MLflow
installation, Torch, and CUDA. Research artifacts stay in private local
storage. MLflow stores aggregate historical records and digest references.
The research catalog is file-backed and separate from executable discovery.
This keeps registry metadata and research governance outside the release
approval boundary.

## M01–M06 traceability matrix

- **M01 — Locally verified historical dataset lineage.** K02, K03 and K05
  preserve dataset, split, protocol, checkpoint and threshold identities.
  Raw dataset reconstruction and reproducibility remain open. Both held-out
  partitions are consumed.
- **M02 — Locally verified artifact retention and recovery.** K02 pins and
  verifies the private package and receipt. K08 verifies local restoration.
  Offsite and hosted retention, publication provenance, and redistribution
  rights remain open.
- **M03 — Locally verified historical tracking and registry isolation.**
  K03, K04 and K08 verify ingestion, descriptors, aliases and isolated
  recovery. Executable registration and production registry onboarding
  remain deferred.
- **M04 — Verified research decision and operational authorization logic.**
  K05 preserves the frozen denial. K06/K07 verify research contracts and
  historical baselines. K09B tests accepted-policy, evidence, freshness and
  consumption checks on synthetic releases. Fresh independent evaluation,
  actual Kumo execution and scientific qualification remain pending.
- **M05 — Verified fail-closed governance in local tests.** K05 and K09B
  cover research isolation, exact release binding, fallback and rollback.
  Production approval, signatures, promotion and deployment remain outside
  this handover.
- **M06 — Verified offline failure reporting.** K06/K07 exercise structured
  failures and K09B covers deterministic fallback and rollback health.
  Production telemetry, drift monitoring and operational alerting remain
  pending.

## Repeat the private import and inspect lineage

From the research worktree, use the directory containing the four original
files. On the reviewed host it is the XDG Desktop, `$HOME/Desktop`. These
commands are for a future operator. K10 ran no imports or service mutations.

```sh
source_dir="$HOME/Desktop"
root="$HOME/.local/share/nasj/research/kumo"
store="$root/packages/sha256"
archive=3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea
package="$store/$archive"
uri=http://127.0.0.1:5000

uv run --locked --extra wellness --extra mlops python -m nasj_ai.research.kumo_import \
  validate --source "$source_dir" --json
uv run --locked --extra wellness --extra mlops python -m nasj_ai.research.kumo_import \
  import --dry-run --source "$source_dir" --storage "$store" --json
uv run --locked --extra wellness --extra mlops python -m nasj_ai.research.kumo_import \
  import --source "$source_dir" --storage "$store" --json
uv run --locked --extra wellness --extra mlops python -m nasj_ai.research.kumo_import \
  verify --storage "$store" --json
uv run --locked --extra wellness --extra mlops python -m nasj_ai.research.kumo_mlflow \
  verify --package "$package" --tracking-uri "$uri" --json
```

The source files are `nasj_kumo_research_v1.tar.gz`,
`nasj_kumo_research_v1.sha256`, `kumo_research_export_v1.json`, and
`kumo_final_reproducibility_audit_v1.json`. The private root also contains
`catalog/`, `qualification/`, `backups/`, `restores/`, and phase acceptance
records. The [historical ingestion guide](kumo-mlflow-history.md) contains the
write command for an authorized target. The recovery guide includes hash-pinned
backup verification and isolated restore commands.

## Operational prerequisites and Git handover

The historical CPU benchmark exceeded the proposed 5-second scoring and
512-MiB process RSS limits. The limited comparison reported 87.5% CPU/GPU
flag agreement. Computational reproduction, clean-environment runtime
restoration, deployment hardware and sensor parity, and clinical validity
remain unestablished. Synthetic perturbations and natural flag fractions
provide research evidence without clinical labels. Future operational
qualification requires intact upstream and dataset provenance, a reproduced
runtime, compatible hardware and preprocessing, acceptable resource
measurements, independently approved fresh evaluation, and scoped production
governance. Public redistribution still requires separate approval.

The isolated worktree is on `feat/kumo-physiological-research-mlops` at
`218466c58a0300ec6bf49e053f6e0d6f928fd58b`. The last recorded draft PR #10 head
was `3f78a0f9259c6df92ccec0f8bde668edd9f88e62`. K10 used the recorded comparison
and the local operational-completion worktree, with no remote refresh.
The proposed local commit groups are import and history, catalog and governance,
offline interface and baselines, recovery and qualification, and authorization
and handover. The handover is uncommitted. Keep original archives, weights,
participant evidence, credentials, local environments and MLflow storage out
of Git and build inputs.

## Handover index and merge gate

- [Physiological architecture and production boundary](kumo-physiological-architecture.md)
- [Research methodology, historical evaluations and MLflow run lineage](kumo-mlflow-history.md)
- [Model lineage and limitations](kumo-research-catalog.md), [offline interface](kumo-offline-physiology.md) and [statistical baselines](kumo-statistical-baselines.md)
- [Qualification governance and scientific limitations](kumo-research-governance.md)
- [Security findings](kumo-k09-qualification.md), [managed-scan exception](#k09-closure-and-managed-scan-exception) and [private recovery runbooks](kumo-private-recovery.md)
- [W01–W05 traceability](wellness-w01-w05-traceability.md) and [M01–M06 traceability](#m01m06-traceability-matrix)
- [Future workstreams and Git integration](#operational-prerequisites-and-git-handover)

Before any merge to main, hold a separate deployment-readiness review.
Verify legacy release compatibility, existing production model availability,
database and configuration compatibility, rollback readiness, production
startup and fallback behavior, and explicit operational approval. Recheck
the deployment trigger and its repository variable immediately before merge.
Passing CI provides validation evidence. Deployment requires separate
authorization. The six proposed checkpoints cover import, tracking and
catalog, governance and interface, baselines and recovery, authorization,
and final documentation.
