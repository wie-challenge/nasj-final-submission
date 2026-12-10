# NASJ physiological anomaly research paper workspace

This is an initial scientific audit and manuscript draft based on integration commit `fe6e38b70e9dc5193e138745ec399546939e170c` in a separate local worktree and branch (`research-paper/nasj-kumo`). The integration branch is preserved.

The private frozen package is referenced by identity only:

- Package SHA-256: `3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea`
- Receipt identity: `876dabad73b74d916bb6141f1e75a51414cedf9da3bd9a96591d678b85ffbcb6`
- Backup identity: `53444e38a0043b4ef7c2401118e33303c9e84eec1dbdd07c6a1fd985b17a198a`

No checkpoint, raw dataset, participant-level output, MLflow database, or private archive is included here. Evidence and audit files retain source paths, artifact identities, aggregate values, and explicit uncertainty instead. This draft does not establish clinical validity, independent replication, bitwise reproducibility, or production readiness.

## Evidence status

Artifact/import integrity is reported as verified by the frozen receipt and reproducibility audit. Quantitative values were checked against frozen summary tables and source definitions. This is historical result verification; it is not new evaluation, computational reproduction, or independent replication. The package says the test partitions are consumed and the original seed-42 replay failed its epoch-one tolerance.

## Contents

- `manuscript/main.md`: initial manuscript draft.
- `evidence/`: source-to-claim traceability, methods, results, uncertainty, and reproducibility assessment.
- `tables/verified_results/`: compact aggregate tables; no row-level participant evidence.
- `figures/figure_plan.md`: captions and specifications for nine proposed figures; `generated/` contains aggregate-only plots.
- `references/`: verified bibliographic entries and literature gaps.
- `audit/`: implementation inventory, claims, evidence integrity, and open questions.

Figures use only the aggregate CSVs under `tables/verified_results/` and do not expose participant-level records.
