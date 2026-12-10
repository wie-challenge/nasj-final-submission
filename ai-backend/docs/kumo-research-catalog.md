# K04 physiological research catalog

The canonical research candidate is `nasj-kumo-physiological-v1`, candidate
version `1.0.0`, using descriptor schema `nasj.research-model/1`. The
research package has its own version, `1.0.0`. The selected epoch is 4 and
the checkpoint is identified by SHA-256. The K03 historical run ID is a
tracking identifier. Executable registry version and production release version
are both null.

The catalog entry lives under
`~/.local/share/nasj/research/kumo/catalog/nasj-kumo-physiological-v1/1.0.0/research-descriptor.json`.
It is stored separately from the frozen K02 package and ordinary serving
artifacts. The CLI verifies the K02 receipt, then verifies the complete K03 batch
through the loopback server and discovers the canonical run by historical record
identity. Creation writes a private staged file, syncs it and publishes it
atomically under a candidate-version lock. Rerun `create` to recover a
recognized interrupted staging file. A corrupt or conflicting published record
causes a failure and remains available for investigation. Descriptor identity
hashes the canonical fields with the identity field excluded. The file hash
covers all bytes. Git HEAD is recorded alongside a deterministic digest of
the research modules and the shared schema source. Verification binds the
published record to the current implementation fingerprint. A changed
implementation requires explicit review of the descriptor version.

```sh
package="$HOME/.local/share/nasj/research/kumo/packages/sha256/3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea"
catalog="$HOME/.local/share/nasj/research/kumo/catalog"
for action in plan create verify status; do
  uv run --extra mlops python -m nasj_ai.research.kumo_catalog_cli "$action" \
    --package "$package" --storage "$catalog" --tracking-uri http://127.0.0.1:5000 --json
done
```

`plan` performs read-only verification and computes the expected descriptor.
`verify` and `status` validate the published descriptor and its evidence.
A healthy repeat `create` returns `ALREADY_CREATED`. The command uses exit
0 for success, 2 for usage, 3 for invalid or conflicting evidence, 4 for
an unsafe destination, 5 for I/O or tracking failure, and 6 for an absent descriptor.

## Lineage and archived contract

The descriptor links the private archive and receipt, checkpoint, thresholds,
effective configuration, adapter, reconstruction policy, dependency
specification, and upstream and pretrained source revisions. It links the six
method comparison runs, uncertainty analysis, six Kaggle benchmarks, and seven
ablation evidence records. The pretrained and ablation checkpoints remain
historical and exploratory evidence.

Dataset references identify EmpaticaE4Stress version 2 and PhysioNet Wearable
Device Dataset from Induced Stress and Structured Exercise Sessions version
1.0.1. Internal partition IDs hash the split-manifest digest and archived role.
External partition identity hashes the external plan digest and role. These
identities expose no participant or session records. Reference intervals are
candidate intervals. Exact export alignment and clinical normality remain
unverified.

The archived contract uses HR in bpm, calibrated EDA in microsiemens, motion
energy and accelerometer magnitude in g. Its four 1 Hz engineered features
map to a masked 40-channel representation. A 100-second window covers
90 seconds of history and 10 seconds of reconstruction targets, with scores
at five-second intervals. It specifies three reconstruction samples, 20 DPM
steps and 2,439,169 parameters. The scaling fit used the training partition.
This contract is a description of archived evidence. Runtime qualification is
pending. The existing synthetic physiological schema uses raw GSR in arbitrary
units, and the current IMU-only device lacks qualified HR and calibrated EDA.

The baseline catalog preserves persistence, rolling median, EWMA and linear
trend definitions and their frozen thresholds and historical evaluation
references. Rolling median remains a candidate for future operational
qualification.

## Qualification mapping

| Descriptor field | Archived source |
| --- | --- |
| Research-only and runtime qualification | K02 verified receipt fields |
| Production, clinical, public redistribution, bitwise reproducibility, clean-environment execution, publication provenance, and dataset redistribution | Final audit fields of the same names |
| `original_training_replay_passed` | Final audit `original_training_replay_gate_passed` |
| `full_computational_reproduction_performed` | Final audit `end_to_end_computational_reproduction_performed` |
| `internal_test_partition_consumed` | Internal report `test_partition_consumed` |
| `external_evaluation_partition_consumed` | External report `external_evaluation_complete`, with the consumed partition recorded in the final audit limitations |
| Production resource qualification | Kaggle benchmark manifest `production_resource_qualification_complete` |

The historical fine-tuned CPU runs averaged 23,816.567284375196 ms and
13,659.756950625024 ms with one and two threads. Both measured
1,164.18359375 MiB peak process RSS. They exceeded both proposed budgets
of 5,000 ms and 512 MiB. The T4 run averaged 1,157.3258001249087 ms and
measured 1,463.1484375 MiB process RSS. Both CPU configurations had 87.5%
flag agreement with GPU over eight matched windows. Resource qualification is
limited to those archived Kaggle diagnostics.

## Registry isolation and traceability

MLflow 3.18.0's model registration helper expects an MLmodel directory. The
lower-level create-version API can attach a source URI but does not qualify the
source as executable. The reserved namespace
`nasj-wellness-physiological-anomaly-detector-research` remains absent from
the registry. Registration is `EXECUTABLE_MODEL_REGISTRATION_DEFERRED`.
The catalog provides no MLmodel file, predict implementation, approval, or alias.

The descriptor is outside discovery roots, provides none of the serving
manifest files, and is absent from the existing model name and device compatibility
maps. The legacy promotion gate requires explicit approval. Activation and
rollback require a verified signed release and matching runtime contract. Tests
exercise these boundaries and confirm deterministic fallback on rejection.
The existing experimental Kumo adapter is explicitly configured against its
own checkpoint and two-feature contract and does not discover catalog entries.
Its direct configuration path is not an approval or a substitute for future
runtime authorization.

- M02 now records a private versioned research identity and checked checkpoint, threshold, and baseline lineage.
- M03 links the descriptor to the verified historical batch. Existing model versions and aliases remain unchanged.
- M04 records an archived contract and negative CPU resource evidence. Executable, hardware, and clinical qualifications remain open.
- K05 remains a separate governance phase. Offline runtime work requires a compatible isolated adapter, a reproducible environment, input quality and sensor validation, resource qualification, and verification using appropriately authorized independent data.

The original seed-42 replay failed. Bitwise and full computational reproduction
and clean-environment restoration remain unqualified. Internal and external
evaluation partitions are consumed. Publication provenance and redistribution
permissions require independent verification. CPU and GPU decision equivalence
and clinical performance remain unestablished.

## Local acceptance on 2026-12-08

Plan, create, verify, repeat create, and status completed against the verified
K02 package and K03 experiment 5. The canonical run is
[04d2025ade094f3a9a07b7f003db02b4](http://127.0.0.1:5000/#/experiments/5/runs/04d2025ade094f3a9a07b7f003db02b4).
A separate reader verified 19 private file references, all 20 historical
run links, partition identities, baseline thresholds, resource values, and
release rejection for both the catalog directory and the frozen package.
The second create returned `ALREADY_CREATED` with identical hashes.
The registry and aliases matched the before-snapshot.

| Identity | SHA-256 |
| --- | --- |
| Descriptor fields | `9b946a85869de73b5a9467db934135960e3b966ab3dd2bcdeaa3483f67e3e446` |
| Published descriptor file | `cc38d7294797f343a2ddbc746dd209bf41ecbd0529e2ff44310dc0ee1b3d6fd6` |
| Implementation source | `812e6a05e8e9ca25215a6c103b7b452dc472c15e618e27c417a90578f6e233a4` |
