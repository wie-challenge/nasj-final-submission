# Kumo Phase 2: IMU-only motion anomaly qualification

**Status:** research plan and isolated prototype; unapproved. This phase does not alter, replace, or reinterpret the Phase 4B/4C PPG-DaLiA artifacts.

## Input compatibility finding

The pinned NVIDIA Kumo-Anomaly model card describes numeric tabular input with one or more numeric value columns. At pinned SDK commit `ad459475d1302fc8365e7117e39837a8ecb6a7e3`, `sdk/anomaly_analysis.py` derives the input `target_dim` from the checkpoint and validates sample count; `utils/tsb_ad_preprocessor.py` handles multivariate numeric matrices. The pinned interface does not impose an EDA channel requirement. The checkpoint loaded with `weights_only=True` reports `target_dim=40`; its YAML's `target_dim: 18` is explicitly marked as overridden based on dataset. Raw numeric inputs narrower than the target are right-padded, with padding excluded from the reconstruction score mask.

An isolated synthetic smoke run fed 50 rows by 12 IMU features to that checkpoint and returned 50 finite scores (`torch 2.7.1+cpu`, `nsample=1`). The record is `models/artifacts/wellness/anomaly/kumo_imu_phase2/prototype_benchmark/single_segment_12ch.json`. This proves checkpoint-level input/inference compatibility for this shape only; it does not prove quality. It used a 100-second synthetic context and took 6.88 seconds inside the worker (10.19 seconds including subprocess startup). Peak RSS sampled every 10 ms was 588,759,040 bytes (about 561.5 MiB) against the pre-registered 512 MB budget.

The seeded synthetic comparison in `models/artifacts/wellness/anomaly/kumo_imu_phase2/synthetic_comparison.json` generated raw six-axis 20 Hz windows, extracted the 12 declared features, then injected four controlled feature-series event types. Reference and evaluation sessions use distinct seeds and nonoverlapping windows, but are not participant-disjoint. At each detector's 99th-percentile reference threshold, Kumo had point F1 `0.047`, event recall `0/4`, and took `26.63 s` for evaluation scoring. Rolling MAD had F1 `0.841` and event recall `4/4`; rolling Z-score had F1 `0.569` and event recall `4/4`. Rolling MAD had no unmatched events in this short synthetic interval. Kumo peak RSS was `893,464,576` bytes (about `852 MiB`), above the 512 MB limit. These are single-host engineering checks, not field-quality evidence or Felcloud capacity results. No multi-device/concurrent-service load test was run; the resource gate is **not passed**.

Separate fixture checks label missing intervals, flatline, saturation and disconnection as quality faults, not behavioral anomalies. Missing/disconnected/saturated windows are marked invalid. The current flatline fixture remains marked sample-valid; a sensor quality detector for flatlines is not yet implemented or qualified.

Phase 4B specifically evaluated the PPG-DaLiA motion-energy and EDA configuration. Its feature and calibration results remain tied to that configuration and cannot establish IMU-only performance. Architecture capability, configuration compatibility, dataset compatibility, device capability, and operational qualification are tracked separately in `nasj_ai.wellness.compatibility`.

## IMU feature schema

`imu-motion-anomaly/1.0.0` uses only six IMU axes in the embedded channel order and units: acceleration in g and angular velocity in deg/s. The reference extractor builds 12 features from non-overlapping 40-sample windows at 20 Hz (2 seconds). A feature row becomes available at the final sample timestamp. Gaps over 1.5 nominal sample intervals, nonfinite values, sensor saturation, invalid rate, and missing axes reject the window; values are never fabricated or imputed. The full definitions are in `configs/wellness/imu_motion_anomaly_features_v1.json`.

The current embedded implementation has 77 activity-classifier features, but those are not silently re-used as anomaly inputs: their semantics/schema and physical validation are activity-classification-specific. The Phase 2 schema shares the 20 Hz / 40 sample window and physical bounds, and still needs parity evaluation before claiming embedded validation.

## Execution modes

- **Retrospective batch:** preserve Phase 4B's historical batch behavior as its own family.
- **Causal trailing context:** at each feature timestamp, invoke the pinned scoring function only on a trailing prefix ending at that timestamp, then retain only its last score. The SDK's batch normalization may use the entire supplied prefix, so all earlier scores from that invocation are discarded. Initial candidate warm-up is 40 feature rows (80 seconds at a 2-second cadence); this is an SDK minimum candidate, not a detection-quality claim. The 120-row context cap is a research setting. Causal status requires future-perturbation tests and timestamped output evidence.
- **Periodic:** candidate analysis every 5 minutes over a completed 10-minute history. It reports a historical window result at analysis time; it is not instantaneous detection.

The pure execution wrapper and future-perturbation test are in `anomaly/execution_modes.py` and `tests/unit/test_kumo_imu_qualification.py`. Production scoring, delay, CPU, and backlog evidence still require running the pinned SDK in the isolated environment.

## Data and evaluation limits

WISDM is available for exploratory input and feature-pipeline checks only. Its activity labels are not anomaly ground truth. Existing synthetic IMU generators can support engineering fault injection and controlled deviations, but those injections cannot establish field validity. The prior PPG-DaLiA held-out set has already been consumed by Phase 4C and will not be reused as independent evidence. The repository contains no independent, representative artisan-motion dataset with anomaly annotations. Therefore independent performance qualification is pending.

The proposed acceptance criteria are pre-registered in `configs/wellness/kumo_imu_phase2_acceptance.yaml` (SHA-256 `09f44f42cae802829684492eeff8ca33941bd7f054b8436672398e6f4eb914ae`) before collecting an independent evaluation. They require participant-separated reference/calibration/evaluation splits, identical alert policies, at least 20 evaluation participants and 100 anomaly events, event recall at least 0.85, no more than 1 false alert/hour, point F1 lift at least 0.05 over the best lightweight comparator, median delay at most 30 seconds, and resource limits. These are proposed research decision criteria, not medical or operational safety claims. Compare Kumo with rolling Z-score, rolling MAD, EWMA and a robust multivariate baseline on identical IMU features. Report point and event metrics, alerts/hour, delay, score availability, warm-up, participant results, CPU, RSS, throughput, initialization, and backlog. Evaluate abrupt/sustained intensity changes, repetition-pattern changes and gradual drift separately from missing intervals, flatline, saturation and disconnection.

## Operations, telemetry, and worker boundary

The candidate worker architecture is documented in ADR 0012 amendment proposal and remains disabled. A separate optional motion-feature observation contract is proposed under `docs/contracts/wellness/v2-proposal/`; no existing contract consumer or physical collection path is changed. Collection capability and consent must both be explicitly enabled before any implementation could emit such observations.

If later justified, a worker consumes only authenticated, authorized, validated feature observations; owns an idempotent versioned anomaly result; uses bounded retries, backpressure, and kill/rollback controls; and stays separate from assistant queues and TypeScript-owned daily/weekly summaries. No production queue, service or infrastructure is provisioned in this phase. Resource assumptions for Felcloud and concurrent services must be measured in an isolated production-representative environment; production load testing is out of scope.

## Decision gates

| Gate | Current result | Evidence / remaining work |
|---|---|---|
| `KUMO_IMU_INPUT_COMPATIBILITY` | **PASS: input/checkpoint smoke only** | Pinned model card and SDK accept numeric multivariate inputs; checkpoint target_dim=40 verified with weights_only=True; synthetic 50x12 input returns 50 finite scores; compatibility matrix tests both configurations. |
| `KUMO_IMU_FEATURE_SCHEMA_VALIDATED` | **PARTIAL** | Versioned definitions and quality rejection are implemented and exercised through synthetic raw windows; no representative physical IMU or embedded parity validation. Flatline detection remains unimplemented. |
| `KUMO_CAUSAL_EXECUTION_VERIFIED` | **PASS: wrapper property only** | Future-perturbation test proves emitted wrapper score does not see rows after its timestamp. Pinned SDK integration and performance are pending. |
| `KUMO_SYNTHETIC_EVALUATION_COMPLETE` | **PASS: exploratory engineering benchmark only; candidate criteria failed** | Four injected feature-series events and separate sensor-fault categories are recorded after raw synthetic IMU feature extraction. Kumo F1 0.047 / event recall 0 of 4 vs rolling MAD F1 0.841 / event recall 4 of 4; this synthetic input does not support incremental Kumo value. |
| `KUMO_INDEPENDENT_EVALUATION_PASS` | **PENDING / unavailable** | No independent representative artisan-motion set with anomaly labels. |
| `KUMO_RESOURCE_BUDGET_PASS` | **NOT PASS** | Synthetic 400-row evaluation sampled 893,464,576 B peak RSS (>512 MB preregistered limit). Felcloud concurrency and sustainable workload remain unmeasured. |
| `KUMO_MODEL_RELEASE_VERIFIED` | **NOT PASS** | Current Kumo artifact is a pretrained research checkpoint, not a verified NASJ release. |
| `PYTHON_WELLNESS_WORKLOAD_JUSTIFIED` | **NOT PASS** | No qualified result or measured workload case yet. |
| `PYTHON_WELLNESS_WORKER_AUTHORIZED` | **NOT AUTHORIZED** | ADR 0012 remains authoritative and proposed. |
| `KUMO_OPERATIONAL_ACTIVATION_AUTHORIZED` | **NOT AUTHORIZED** | No model/device/input/consent/resource qualification or explicit activation authorization. |

No prior benchmark is reclassified. No model, collection, worker, production queue, or service is activated by this research phase.
