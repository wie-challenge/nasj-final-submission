# Provenance

This repository was assembled on 10 December 2026 from the team's source repositories. Git history was
not carried over. History and review stay in the source repositories.

## Sources

| Part | Source | Revision |
|---|---|---|
| `website/` | `wie-challenge/website`, `main` | `da848a9` (Redesign NASJ identity interfaces) |
| `ai-backend/` | `wie-challenge/ai-backend`, `main` | `1c834fd` (merge of PR #14) |
| `docs/wellness/` | `wie-challenge/docs`, `contracts/wellness`, branch `codex/wellness-final-docs` | `19e7b7d` (not on any remote at assembly time) |
| `docs/data-retention.md` | `wie-challenge/docs`, `data-retention.md`, same branch | `19e7b7d` |
| `docs/architecture/`, `docs/diagrams/`, `docs/operations/` | local `nasj-documentation`, 10 Dec 2026 | n/a |

The submission's diagram PNGs and editable SVGs were refreshed from the reviewed Markdown diagram set in
`nasj-documentation/diagrams/`, generated from `nasj-documentation/report-v2/source/diagrams/`. The
architecture report and README links now use those assets. Its architecture and website-pipeline variants
match the 9 December workflow review; the Word report uses its separately mapped seven-figure set. Replay
identifiers in the diagram are the same qualification references documented in the report. The six earlier
filenames remain as compatibility copies of the refreshed images; new links use the nine canonical filenames.

## Kumo and MLOps work merged into `ai-backend/` beyond `main`

| Source | What it adds |
|---|---|
| PR #10 (draft), `codex/mlops-operational-completion` at `3f78a0f` | Integrity and qualification hooks, retained reproducible qualification bundles, operational monitoring, Kumo IMU qualification evidence |
| Local branch `feat/kumo-physiological-research-mlops` at `fe6e38b` (not pushed) | Private research import, catalog and governance, offline physiological interface, statistical baselines, private recovery, positive authorization at activation and rollback, handover |
| PR #13, `feat/wellness-dataset-engineering` at `cdd8559` | The pinned Kumo upstream checkpoint (29.6 MB) with its license, config and source manifest |
| Uncommitted files in two local worktrees | The `research-paper/` workspace and five Phase 3 files (`kumo-physiological-phase3-feasibility.md`, `import_empatica_e4_archive.py`, two dataset source manifests, one feature config) |

Four files conflicted between PR #10 and `main` and were resolved to `main`'s newer, type-checked versions:
`scripts/diagnose_kumo_imu_phase2b.py`, `scripts/evaluate_kumo_imu_synthetic.py`,
`tests/unit/test_kumo_imu_qualification.py` and `src/nasj_ai/assistant_v1/safeguards.py` (`main` redesigned the
budget guard that PR #10 was patching).

## Changes made during assembly

- `ai-backend/pyproject.toml`: ruff `extend-exclude = ["research-paper"]`. One Phase 3 script was reformatted
  with `ruff format`.
- `website/docs/`: records that no live document or script cites (batch reports, backlog audits, raw evidence
  dumps, documentation-maintenance reports; 461 files) were removed. They remain in the website repository at
  `da848a9`. [`website/docs/README.md`](../website/docs/README.md) was updated to match.
- Added: the root `README.md`, `.gitignore`, this file, [`docs/README.md`](README.md) and
  [`ai-backend/docs/README.md`](../ai-backend/docs/README.md).
- `diagrams/source/` was dropped because it duplicated `diagrams/svg/` byte for byte.
- `website/README.md` and `ai-backend/README.md` were rewritten for the single repository. The AI backend
  README now covers the engine the website uses, wellness ML, Kumo and MLOps. Links to the `docs` repository
  were retargeted to documents in this repository, and two console messages in `website/scripts/setup-demo.ts`
  now point at the showroom scenario guide.
- `docs/data-retention.md` was added because the website README and the wellness runbook both cite it as
  policy. Its opening note was updated for this layout, and the runbook's link to it was corrected.
- The clipped six-diagram set in `docs/diagrams/` was replaced in the README and architecture report with
  the refreshed nine-diagram set. Its generated SVG layout checks all report zero overlap or clipping.

## Redactions

Identifiers that point at private infrastructure or individuals were replaced before publication. Dates,
results and findings are unchanged. Raw logs were edited only where they printed these values.

| Placeholder | Replaces |
|---|---|
| `<VPS_IP>` | The production server's IP address |
| `<workspace>`, `<data-root>`, `<repo>` | Directories on a team member's workstation: project root, dataset root, and the website checkout in raw logs |
| `~/` | A team member's home directory |
| `<workstation>` | The workstation's hostname in log lines |
| `<redacted-email>` | Personal e-mail addresses recorded in a sandbox payment record |
| "the infrastructure owner" | A team member's handle, used as a role name in the Nasouj plan and checklist |

The unit-test fixture in `website/apps/api/test/unit/dhmad-adapter.test.ts` now uses `seller@example.test`.
The scripts in `website/apps/api/test/pg-harness/` derive the repository root from their own location instead
of a hard-coded workstation path.

## Not included

The `iot` repository, the rest of the `docs` repository, raw datasets (about 30 GB), trained model files other
than the pinned Kumo checkpoint, MLflow data, virtual environments and caches.

## Checks run when assembled

For `ai-backend/`: `ruff check .`, `ruff format --check .`, `mypy src tests scripts` (strict) and `pytest`
all passed on the merged tree. Of the website, only the DHMAD adapter unit test file and three harness
scripts were run, in a scratch copy that borrowed an existing checkout's dependencies. Its full suites were
not run on this export.
