# Kumo and MLOps qualification status

This records the completed development-only work in the candidate branch. No production deployment, model activation, real wearer-data collection, or hosted artifact upload occurred.

## Kumo

| Gate | Status | Evidence |
|---|---|---|
| Input tensor, ordering, padding, mask, window and aggregation | PARTIAL | [Phase 2B diagnostic](evidence/kumo-phase2b/phase2b-diagnostic.json); dimensional behavior is verified, but the pretrained channel semantics are unproven. |
| Negative synthetic result diagnosed | PASS | [Diagnostic report](evidence/kumo-phase2b/phase2b-diagnostic.json) and [comparison](evidence/kumo-phase2b/synthetic-comparison.json); 0/4 qualifying events, point F1 0.0471. |
| Actual SDK causal prefix probe | PASS, bounded | Two real SDK calls on an exact 100-row prefix were deterministic with zero score delta when later rows changed. The SDK's default batch preprocessing is confirmed non-causal. |
| Resource budget | FAIL | 703.2 MiB peak RSS exceeds 512 MiB; 7.43 rows/s. |
| Phase 2B research | COMPLETE, negative | [Diagnostic plots and qualification JSON](evidence/kumo-phase2b/). No weight/threshold tuning or held-out data was used. |
| Independent qualification | NOT RUN | No independent artisan cohort; pre-registered minimum is 20 participants and 100 events. |
| Operational qualification/activation | NOT APPROVED | Research-only; no candidate release or activation. |

Statistical baselines scored the same synthetic reference/evaluation rows and are causal online. Their metrics and compute profile are recorded in [baseline-compute-profile.json](evidence/kumo-phase2b/baseline-compute-profile.json); Kumo's batch context differs, so latency and causality are not context-matched.

## MLOps

| Gate | Status | Evidence |
|---|---|---|
| M01 dataset integrity | PASS for artifact integrity and participant/time splits; PARTIAL for byte reproducibility | [Dataset evidence](evidence/wellness-dataset-qualification-2026-12-07.json). |
| M02 hosted artifact qualification | PARTIAL / BLOCKED_EXTERNAL | [Storage implementation and owner steps](wellness-qualification-storage.md); local bundle retained, but no eligible immutable release and two bundle manifests lack declared license provenance. |
| M03 MLflow | PASS | Run `556f9b507ed2462eb1263fb026224084`; final isolated backup/restore passed with 5 experiments, 58 runs, 2 registered models, 2 versions, 2 aliases and 294 artifact files. See [restore summary](evidence/mlflow-restore-2026-12-07.json). |
| M04 automated qualification | PASS for fail-closed runner; candidate does not qualify | [Qualification report](evidence/kumo-phase2b/qualification.json) verifies the pre-registered policy, schema, checkpoint shape, causal probe and metrics. It rejects the 512 MiB resource failure and synthetic performance; independent evidence is absent. |
| M05 release lifecycle | PASS for controls | Existing signed manifests, lineage, runtime compatibility, approvals, disable, rollback and deterministic fallback are covered by the full test suite. The Kumo candidate was not signed or activated. |
| M06 monitoring | PASS for offline synthetic replay; live monitoring NOT RUN | [Replay evidence](evidence/wellness-offline-monitoring-replay-2026-12-07.json); no live service or personal data was used. |
| AI CI | PASS on Python 3.12 and 3.14 | Both versions: 287 tests, Ruff check/format, mypy, contract/parity, content, deploy-script checks, dependency audit, build and isolated wheel imports. |

The local dependency audit found no known dependency vulnerabilities; `pip-audit` skipped the unpublished `nasj-ai` package because it is not on PyPI. Test warnings are existing scikit-learn convergence/batch-size warnings and Python 3.14 MLflow deprecations.
