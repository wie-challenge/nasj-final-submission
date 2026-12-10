# Research source and evidence inventory

## Scope and identities

Audit base: `fe6e38b70e9dc5193e138745ec399546939e170c`, branch `feat/kumo-physiological-research-mlops`, clean at inspection. The paper branch is separate. Frozen package and receipt identities are recorded in `README.md`. The integration commit has six research integration commits since `218466c58a0300ec6bf49e053f6e0d6f928fd58b`; these establish import, lineage, governance, interface, baseline preservation, recovery, qualification, and handover, not scientific validity.

## Artifact groups inspected

| Group | Frozen package paths | Scientific role | Status |
|---|---|---|---|
| Core implementation | `artifacts/scripts/kumo_{training_data,masked_core,reconstruction_core,finetune,pretrained_baseline,checkpoint_qualification}.py`; `physiological_statistical_baselines.py` | Dataset loading, adapter, masks, loss, sampler, training, selection, baseline predictors | Static source inspected; code map in `../audit/code_audit.md` |
| Evaluation implementation | `artifacts/scripts/kumo_{anomaly_calibration,independent_evaluation}.py`; `physionet_external_blind_scoring.py`; `build_{anomaly_calibration,independent_test}.py` | Threshold selection, controlled synthetic scoring, external protocol, aggregation | Static source and protocol manifests inspected |
| Ablation | `artifacts/scripts/kumo_motion_ablation_{core,train}.py`; `artifacts/manifests/kumo_motion_ablation_protocol_v1.json`; `artifacts/evaluation/kumo_motion_ablation_v1/` | Six exploratory training runs and paired-seed summaries | Aggregate summaries inspected; no checkpoints deserialized |
| Resource benchmark | `artifacts/evaluation/kumo_resource_benchmark_v1/`; `artifacts/manifests/kumo_resource_benchmark_v1.json` | Six device/thread configurations, timing and memory | Frozen summary and benchmark worker inspected |
| Input/manifests | `artifacts/manifests/{dataset_manifest,physiological_feature_manifest,participant_split_manifest,physiological_adapter,kumo_effective_config,kumo_reconstruction_policy,kumo_finetuning_experiment,kumo_environment_manifest}.json` plus protocol manifests | Cohort, features, scaling, partitions, experiment and environment | Static inspection; primary-source permissions remain unresolved |
| Model evidence | `artifacts/models/finetuned/nasj_kumo_physiological_v1/`; `artifacts/models/kumo_pretrained/`; `artifacts/models/finetuned/nasj_kumo_motion_ablation_v1/` | Frozen checkpoints, histories, validation outputs, integrity metadata | Metadata and checkpoint digests referenced; binary weights not loaded |
| Validation and synthetic results | `artifacts/evaluation/{pretrained_baseline,statistical_baselines,anomaly_calibration_v1,anomaly_independent_test_v1}/` | Validation reconstruction and internal controlled perturbations | Frozen aggregate CSVs read; consumed outputs not rescored |
| External and natural recordings | `artifacts/evaluation/physionet_external_evaluation_v1/{analysis,synthetic,uncertainty}/` | Selected external cohort, synthetic cases, natural protocol summary and uncertainty | Frozen aggregates and protocol inspected; raw data not bundled |
| Provenance and reproducibility | Package root `receipt.json`, `original/kumo_final_reproducibility_audit_v1.json`, `original/kumo_research_export_v1.json`, `original/nasj_kumo_research_v1.sha256`; `artifacts/PACKAGE_INDEX.json` | Archive inventory, protected hashes, replay status | Frozen audit records 293 indexed files and 195 protected artifacts; training replay failed at epoch 1 |
| Historical tracking and governance | Repository `docs/kumo-mlflow-history.md`, `docs/kumo-research-{import,catalog,governance,handover}.md`, `docs/kumo-private-recovery.md`, `docs/kumo-k09-qualification.md`; private backup manifest | K02–K10 integration and historical run references | Read-only reports inspected; the already-available local MLflow service was queried with GET only (no service start or writes). Experiment 5 (`nasj/wellness/physiological-anomaly-detection`) and canonical run `04d2025ade094f3a9a07b7f003db02b4` matched archived references, including validation MAE 0.020158462598919867 and internal synthetic F1 0.8299319727891157; the four baseline validation MAEs/F1 values also matched the frozen aggregate tables. |
| Local interface and baselines | Integration repository `src/nasj_ai/wellness/offline_physiology/`, `src/nasj_ai/wellness/anomaly/`, and tests `test_offline_physiology.py`, `test_physiological_baselines.py`, `test_kumo_research_import.py`, `test_kumo_catalog.py`, `test_kumo_recovery.py`, `test_kumo_qualification.py` | Offline validation, adapter boundary, governance and synthetic unit fixtures | Source and test definitions inspected; no test suite run |

## Notebook and execution log availability

The frozen archive contains no `.ipynb` notebook or Kaggle console log. It contains training reports/history, six ablation run reports, source hashes, validation outputs, and an environment manifest. Notebook-cell execution context is therefore not independently inspectable from this export. The original research export includes the source archive and checksum companion; full raw data and complete upstream source are explicitly absent.

## Hash and integrity basis

The receipt records archive SHA-256 `3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea`, 293 indexed files, 295 logical archive members, 195 protected artifacts, and zero unresolved evidence entries. Static checks cover archive structure, indexed files, protected artifacts, research lineage, and source hashes. This is static evidence integrity, not computational reproduction. Key evidence hashes are in `evidence_ledger.csv` and frozen manifests.
