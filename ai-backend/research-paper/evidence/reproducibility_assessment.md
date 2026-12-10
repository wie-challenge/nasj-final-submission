# Reproducibility and evidence status

## Distinct claims

| Concept | Meaning | Current status |
|---|---|---|
| Artifact integrity | Frozen files match hashes and package index | Receipt reports pass: 293 indexed files, 195 protected artifacts, zero unresolved evidence links |
| Historical result verification | Existing outputs and provenance are consistent with frozen references | Verified to the level of preserved aggregate tables; no independent full replay |
| Training replay | Rerun training under original protocol and compare to frozen outputs | Original seed-42 replay failed epoch-one tolerance; later epochs and selected metrics were close |
| Computational reproducibility | Recreate computation from raw data, source, environment and code | Not performed; raw data and complete upstream repository absent; clean restore not computationally exercised |
| Independent scientific replication | Separate team/cohort/setup reproduces results | Not performed |
| Clinical validation | Compare with adjudicated clinical endpoints in intended population | Not performed |
| Production qualification | Establish safety, latency, memory, device parity, monitoring and operating controls | Not performed; production activation denied |

## Frozen replay finding

The static reproducibility report says the original seed-42 motion-conditioned replay failed the epoch-one tolerance (`atol=1e-5`, `rtol=1e-4`): epoch 1 differed by about 0.0001024. Epochs 2–5 passed the archived comparison; epoch-4 and final MAEs were very close. Root cause is unresolved numerical variability. Bitwise reproducibility was not established. The completed run was retained and exploratory ablation continued after the replay failure was observed. The continuation gate was amended; the original tolerance and protocol were not. This ordering is a potential post-result decision bias and must be disclosed.

## What package integrity establishes

The receipt establishes archive structure, indexed file integrity, protected artifact hashes, source hashes and lineage references. It supports saying the preserved result files are traceable to the frozen package and protocols. It does not establish that the computation can be recreated from the archived environment, that all upstream code is available, that redistribution is permitted, or that a new independent evaluation will reproduce the results.

## Blockers

1. Raw datasets and complete upstream Kumo-TS checkout are not bundled.
2. Environment restoration from the research archive was not computationally tested.
3. Seed-42 replay failed at epoch one; root cause is unresolved and bitwise reproducibility is false.
4. Internal and external evaluation partitions are consumed; no new estimate should be generated from them.
5. CPU/GPU comparison covers eight windows and does not establish decision equivalence.
6. Publication provenance and primary-data redistribution permissions need independent confirmation.
7. Clinical validation, independent replication and production qualification are incomplete.

## Publication language

Use “frozen results were verified against archived aggregate evidence and lineage.” Do not say “reproduced,” “replicated,” “clinically validated,” “production ready,” or “bitwise reproducible” without new evidence.
