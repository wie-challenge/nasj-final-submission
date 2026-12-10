# K03 historical Kumo tracking

The importer projects frozen Kaggle evidence into `nasj/wellness/physiological-anomaly-detection` on the existing loopback MLflow service. It first invokes K02 verification and checks the approved receipt identity and SHA-256. It reads verified files from the private content-addressed package. No additional extraction is performed.

```sh
package_dir="$HOME/.local/share/nasj/research/kumo/packages/sha256/3a48d4936b500012996b38bfd71fcb72ab600f73811df548248a187313a435ea"
tracking_uri=http://127.0.0.1:5000
for action in plan import verify status; do
  uv run --extra mlops python -m nasj_ai.research.kumo_mlflow "$action" \
    --package "$package_dir" --tracking-uri "$tracking_uri" --json
done
```

`import --dry-run` is equivalent to `plan`. `plan` inspects the intended batch and any existing experiment without writing. `status` reports the batch marker and run IDs. `verify` checks all metric points, parameters, artifacts, tags, and source identities. Exit codes are 0 for success, 2 for invalid invocation, 3 for invalid or conflicting data, 4 for rejected tracking destinations, 5 for I/O or tracking failure, and 6 when a requested import status is absent.

## Historical records

Six flat comparison runs represent pretrained Kumo, the selected fine-tuned checkpoint, and four statistical baselines. Each uses the same metric namespaces for shared protocols so the dashboard can compare methods directly. Calibration, internal synthetic evaluation, external synthetic evaluation, natural protocol, and sensor-fault results have separate prefixes. Reconstruction MAE is under `validation/reconstruction`. Natural flags and reference flag fractions express the relevant research denominators. Confidence intervals and paired differences are under `bootstrap`, with cohort and metric in the key. Benchmark latency and memory are under `kaggle_benchmark`.

The ablation summary and six seed runs record the two arms and three seeds. The fine-tuning and ablation histories use original epoch numbers as metric steps, with epoch 0 as baseline and epochs 1–5 as training history. Six additional runs represent the actual pretrained and fine-tuned CPU and T4 benchmark configurations. The uncertainty record preserves the 20,000-repetition participant-cluster bootstrap, confidence bounds, paired comparisons, and exploratory limitations. The flat grouping avoids adding artificial training runs.

Each run has exactly one generated `historical_record.json` with aggregate values, parameters, frozen source paths relative to the package, SHA-256 references, and common lineage. This covers the adapter, dataset and split manifests, evaluation protocols, upstream model/source revisions, and the resolved environment. Original seeds are retained when available. Execution timestamps were unavailable in the imported records. MLflow run start and metric timestamps describe local ingestion. The batch identity hashes the entire deterministic plan.

Private source evidence remains in the K02 store. Participant-level scores, raw time series, checkpoints, and original archived files are referenced by digest where relevant. The generated files contain aggregate values and allowlisted metadata. All runs and the experiment carry historical research and approval tags.

## Reconciliation and backup

A per-account lock serializes imports to this experiment from this host. The importer validates the experiment ownership tags and existing deterministic run identities. It writes missing metric points, parameters and generated artifacts, then marks each run complete. The experiment marker records batch completion. MLflow operations span multiple transactions. After interruption, rerun the same command to resume. An unexpected run, duplicate identity, changed source hash, conflicting value, or altered artifact stops the import. No automatic deletion is performed.

Include the MLflow SQLite database and artifact volume in the next normal backup using the existing M03 backup tooling. Keep the K02 source package and receipt under their own private retention. A restored MLflow backup can be cross-checked against that package with `verify`. K03 did not execute a restore drill.

## Local acceptance on 2026-12-08

Experiment [5](http://127.0.0.1:5000/#/experiments/5) contains 20 finished runs with 2,478 metric points, 138 parameters, and 420,781 bytes of generated aggregate provenance. The repeat import returned `ALREADY_IMPORTED` with the same run IDs and artifacts. Independent client and private source checks confirmed the aggregate values, hashes, model lineage, and privacy projection. Batch identity is `50ce7603d38c1ce6d7b87b0402b5802e00c910491d4fe788e1a4b164d3a1d911`.

| Historical record | MLflow run ID |
| --- | --- |
| `ablation-motion_conditioned-42` | [`c5f28e9db7f844e3ab6d41cbd171c882`](http://127.0.0.1:5000/#/experiments/5/runs/c5f28e9db7f844e3ab6d41cbd171c882) |
| `ablation-motion_conditioned-43` | [`da27e1a179404ae3b6576f219b693d4a`](http://127.0.0.1:5000/#/experiments/5/runs/da27e1a179404ae3b6576f219b693d4a) |
| `ablation-motion_conditioned-44` | [`ccbf34d41ff14464aeb5197774ff7fc9`](http://127.0.0.1:5000/#/experiments/5/runs/ccbf34d41ff14464aeb5197774ff7fc9) |
| `ablation-physiology_only-42` | [`7e97b29b5020480d97207e7ec32be585`](http://127.0.0.1:5000/#/experiments/5/runs/7e97b29b5020480d97207e7ec32be585) |
| `ablation-physiology_only-43` | [`a4a8f88b35144aed9687f3283b844308`](http://127.0.0.1:5000/#/experiments/5/runs/a4a8f88b35144aed9687f3283b844308) |
| `ablation-physiology_only-44` | [`6de2e432aecb4cb6b888aea613353809`](http://127.0.0.1:5000/#/experiments/5/runs/6de2e432aecb4cb6b888aea613353809) |
| `ablation-summary` | [`eaa9c20d199942cb8f4bb8c5af15da83`](http://127.0.0.1:5000/#/experiments/5/runs/eaa9c20d199942cb8f4bb8c5af15da83) |
| `benchmark-kumo_finetuned_epoch_4_cpu_threads_1` | [`988849a2ea01440dbef167aa3616fd86`](http://127.0.0.1:5000/#/experiments/5/runs/988849a2ea01440dbef167aa3616fd86) |
| `benchmark-kumo_finetuned_epoch_4_cpu_threads_2` | [`8490f66ac9bd4594bf0a331d186bb77f`](http://127.0.0.1:5000/#/experiments/5/runs/8490f66ac9bd4594bf0a331d186bb77f) |
| `benchmark-kumo_finetuned_epoch_4_cuda_0_threads_1` | [`7967b2e5afbb459d93fd42f81a2c4f86`](http://127.0.0.1:5000/#/experiments/5/runs/7967b2e5afbb459d93fd42f81a2c4f86) |
| `benchmark-kumo_pretrained_cpu_threads_1` | [`ed0422590edf40b0853c724e35f6715b`](http://127.0.0.1:5000/#/experiments/5/runs/ed0422590edf40b0853c724e35f6715b) |
| `benchmark-kumo_pretrained_cpu_threads_2` | [`97f8d8b220a5492ba53edd87189fa064`](http://127.0.0.1:5000/#/experiments/5/runs/97f8d8b220a5492ba53edd87189fa064) |
| `benchmark-kumo_pretrained_cuda_0_threads_1` | [`037adb5203d34dcebeaaaaddcdf74401`](http://127.0.0.1:5000/#/experiments/5/runs/037adb5203d34dcebeaaaaddcdf74401) |
| `ewma_alpha_0_1` | [`3a7e889d464d4b17825e1a30ab3d58a5`](http://127.0.0.1:5000/#/experiments/5/runs/3a7e889d464d4b17825e1a30ab3d58a5) |
| `kumo_finetuned_epoch_4` | [`04d2025ade094f3a9a07b7f003db02b4`](http://127.0.0.1:5000/#/experiments/5/runs/04d2025ade094f3a9a07b7f003db02b4) |
| `kumo_pretrained` | [`80c2b94238744c98b888ab0292ddbd73`](http://127.0.0.1:5000/#/experiments/5/runs/80c2b94238744c98b888ab0292ddbd73) |
| `linear_trend_30s` | [`fdaa9d288d394dd5a2eca6a6a079424f`](http://127.0.0.1:5000/#/experiments/5/runs/fdaa9d288d394dd5a2eca6a6a079424f) |
| `persistence` | [`578c79e0627747f384d9473e25344770`](http://127.0.0.1:5000/#/experiments/5/runs/578c79e0627747f384d9473e25344770) |
| `rolling_median_30s` | [`97067630aff947389bdbf5cbf9c9a3b7`](http://127.0.0.1:5000/#/experiments/5/runs/97067630aff947389bdbf5cbf9c9a3b7) |
| `uncertainty` | [`67cb23d1e03c4e5b9d495fca5618411e`](http://127.0.0.1:5000/#/experiments/5/runs/67cb23d1e03c4e5b9d495fca5618411e) |

M03 has locally verified historical ingestion, source provenance, idempotency, and registry isolation for this package. The existing registry versions and aliases are unchanged. The original seed-42 replay failed. Bitwise and full computational reproduction, clean-environment restoration, clinical validation, and production hardware qualification remain open. The evaluation partitions are consumed. Synthetic outcomes and natural protocol flagging carry no clinical performance claim. Publication provenance and redistribution rights remain unverified, and CPU/GPU decisions have no established equivalence.
