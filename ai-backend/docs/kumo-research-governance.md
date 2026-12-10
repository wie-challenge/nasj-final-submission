# K05 physiological research governance

The K05 operation evaluates the frozen Kumo physiological candidate and records
`PRODUCTION_ACTIVATION_DENIED`. It verifies the K02 package, K03 historical batch,
and K04 descriptor before producing any decision. The K04 descriptor byte hash
and identity are explicitly pinned. The decision preserves the archive, receipt,
batch, descriptor, checkpoint, thresholds, canonical historical run, and a digest
map for the benchmark, evaluation, ablation, and audit sources.

## Boundary matrix

| Entry point inspected | Existing control | K05 evidence or change | Remaining boundary |
| --- | --- | --- | --- |
| M04 qualification | Accepted policy digest, post-acceptance access, independent cohort and metric checks | Reused criterion evaluator for historical diagnostics. Both consumed partition IDs are explicit in the proposed policy. Unit tests reject stale and consumed evidence. | A reviewer must accept a separate operational policy before fresh evidence is accessed. |
| Signed release loading | Strict release and approval manifests, file hashes, Ed25519 signature, trusted key scope and validity, intended use, target runtime and feature schema | Frozen research digests and identities are rejected. A valid synthetic signature cannot authorize renamed research bytes. Direct checks reject the private catalog and package. | The general release format still relies on trusted reviewers to bind independently qualified evidence. K05 adds the frozen-candidate exclusion and creates no new trust authorities. |
| Historical MLflow tracking and alias metadata | Dedicated experiment, explicit operational model name map, no runtime alias resolver | Simulated production alias still reaches the release gate and is denied. Live registry and aliases were compared before and after. | A future alias resolver must continue to require the same release gate. |
| Legacy promotion gate | Explicit approval and lifecycle status | Research-only metadata or the catalog model identity causes rejection even when approval flags are changed. | This helper is a legacy metadata check. Signed release verification is the runtime gate. |
| TinyML artifact loading | Strict manifest, schema and class checks, fixed artifact files | The Joblib file must match its listed checksum and passes the frozen digest check on the same open handle used for deserialization. Synthetic renamed checkpoint bytes are rejected before deserialization. | The development loader is for trusted NASJ bundles. Artifact checksums do not grant human approval. |
| Startup, config, and environment | API and assistant worker do not discover local wellness models. Configured assistant model names are provider settings. | Tests verify that proposed wellness model-path and active-model environment keys cannot wire a local checkpoint into production. The private descriptor is outside all serving roots. | The experimental Kumo CLI still has explicit offline file configuration. K05 does not qualify that adapter or change it into a serving path. |
| Activation, disable, fallback, rollback | Controller verifies the signed release on activate and per decision. Rollback re-verifies history. Failure selects deterministic fallback. | Synthetic tests reject research activation and rollback and preserve an existing approved release. | There was no local NASJ worker activation state to compare. K05 did not connect to or test a production service. |
| IMU and device compatibility | Explicit required channels, units, sampling rate and hardware validation | The existing compatibility checker rejects the four-feature physiological archived contract. HR and calibrated EDA are unavailable on the IMU-only bracelet. | Calibrated sensors, validated alignment and quality gates, and an offline compatible adapter are pending. |
| Background discovery and automated deployment | No background wellness model resolver on the checked-out base. Auto CD packages the application for eligible main pushes. | No deployment workflow changes. PR #10's IMU worker is an offline prototype and a separate workstream. | Any future production worker needs qualified selection and runtime wiring. |

The production exclusion rule uses frozen SHA-256 identities as well as
catalog names. The same bytes remain ineligible after a filename, directory,
alias, or manifest-name change. This rule covers the frozen checkpoint,
archive, and published descriptor. A future derived executable must undergo
its own qualification, integration review, and scoped trusted approval.

## Decision and storage

The private `nasj.research-qualification/1` record separates artifact integrity,
research evidence, historical ingestion, catalog verification, executability,
reproducibility, resource and device qualification, clinical validation,
redistribution, approval, and activation. A valid operation can return production
denial. The proposed M04 policy uses the repository schema floor for participant
count and has no reviewer acceptance or eligibility verdict. It compares only the
four historical CPU criteria to the proposed limits. An accepted future policy
must separately specify the population, endpoints, evidence, and intended use.
The absence of clinical validation prohibits unsupported medical claims. A
future nonclinical use must be qualified for its own intended use.

The decision is stored separately under
`~/.local/share/nasj/research/kumo/qualification/nasj-kumo-physiological-v1/nasj-kumo-physiological-governance-v1/qualification-decision.json`.
Publication uses an owner-only staged file and a per-candidate policy lock.
Conflict and corruption fail closed. Retry `evaluate` to recover an interrupted
private staging file. The decision identity hashes its canonical fields with
the identity field excluded. The file SHA-256 covers the complete stored
record. The implementation digest covers the relevant source independently
of Git HEAD. The decision is unsigned and cannot grant approval.

## Historical evidence and limitations

The frozen Kaggle CPU means were 23,816.567284375196 ms with one thread and
13,659.756950625024 ms with two threads. Both used 1,164.18359375 MiB peak process
RSS. Both CPU measurements fail the proposed 5,000 ms scoring interval and
512 MiB process budget. The record also preserves p95 and maximum window
latencies, the T4 mean of 1,157.3258001249087 ms, GPU allocation separately
from process RSS, and 87.5% CPU/GPU flag agreement over eight windows per CPU
configuration. End-to-end latency, concurrency, sustained capacity, and
production hardware were outside the historical benchmark. These measurements
were recorded in Kaggle.

Fine-tuning improved Kumo over the pretrained configuration. Rolling median
led both frozen synthetic point-F1 comparisons, and persistence led validation
reconstruction MAE. Statistical methods require separate operational
qualification. The two held-out partitions are already consumed. The
motion-conditioning ablation remains exploratory. Natural protocol reference
flag fractions describe research observations and carry no clinical accuracy
claim. Candidate reference intervals lack verified clinical normality. Exact
seed-42 replay failed. Bitwise reproduction, full computational reproduction,
clean-environment execution, independent publication provenance, redistribution
clearance, and CPU/GPU equivalence remain unresolved.

## Commands

```sh
package="$HOME/.local/share/nasj/research/kumo/packages/sha256/3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea"
catalog="$HOME/.local/share/nasj/research/kumo/catalog"
decisions="$HOME/.local/share/nasj/research/kumo/qualification"
for action in evaluate verify status explain; do
  uv run --extra mlops python -m nasj_ai.mlops.kumo_qualification "$action" \
    --package "$package" --catalog "$catalog" --storage "$decisions" \
    --tracking-uri http://127.0.0.1:5000 --json
done
```

The exit code is 0 for successful evaluation or explanation, including production
denial, 2 for usage error, 3 for invalid or conflicting evidence, 4 for an unsafe
destination or unexpected authorization, 5 for I/O or tracking failure, and 6
for an absent published decision. Repeat evaluation returns `ALREADY_EVALUATED`.

M04 gains a verified diagnostic decision with consumed-data constraints. Runtime,
device, and independent operational evaluation remain open. M05 gains a tested
frozen research exclusion while retaining existing trust and release controls.
K06 requires a qualified offline interface and independent environment restoration.
K07 can preserve the verified statistical references for separate future
qualification. K08 still needs an isolated backup and restore drill for the
combined private stores and tracking data. K09 and K10 should carry forward the
regression evidence and remaining limits.

## Local acceptance on 2026-12-08

The archived package, historical batch, and catalog verified against their
approved identities. The private qualification decision was published and
verified independently against the source digests, benchmark rows, and
canonical MLflow run. Read-only release verification denied both the actual
catalog directory and frozen package. Repeat evaluation reused the same
decision. The local worker remained absent/inactive, and the MLflow registry
and aliases matched the before-snapshot.

| Identity | SHA-256 |
| --- | --- |
| Qualification decision fields | `f7eaeed2117bbd1b7215a025fd572d42f9e415cddfbf792a4f19e985724bba6b` |
| Published qualification file | `a64d98c31700575da4a56e2a46d3684727cc38a35f8c3fb443a8c4d8d323ccc0` |
| Proposed diagnostic policy | `f48e158c58c33edf5a39aa39c5d3999d2d13c5fa516792fbfb829742f953d78f` |
| Implementation source | `e9d8f3b4659fd6d2c39182cd42d70e9dd25e38feea8cf0285ccd6bbe56105f99` |

Python 3.12 and 3.14 each reported 333 tests passed and 5 skipped. Both ran
the release and trust-store regressions, deterministic fallback and rollback
checks, and K02–K04 regression tests. The regression fixtures exercise
approved behavior without signing the actual candidate.
