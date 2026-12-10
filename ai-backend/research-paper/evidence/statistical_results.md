# Frozen statistical results and interpretation

Values below are transcribed from frozen aggregate CSV/JSON outputs. No scores were recomputed and no consumed partitions were rescored. Full source paths, definitions, cohorts, and hashes are in `evidence_ledger.csv`.

## Validation reconstruction MAE

| Method | Validation participant-macro MAE |
|---|---:|
| Persistence | 0.0053142402321100235 |
| EWMA, alpha 0.1 | 0.005978814405329823 |
| Rolling median, 30 s | 0.007218736922368407 |
| Linear trend, 30 s | 0.00783359393161818 |
| Fine-tuned Kumo, epoch 4 | 0.020158462598919867 |
| Pretrained Kumo | 0.2565614714287221 |

The archive reports a 92.1428% reduction in validation MAE from pretrained to fine-tuned Kumo, while persistence has the lowest validation MAE. MAE is not anomaly discrimination.

## Synthetic point F1

| Model | Internal, 4 clusters | External, 12 clusters |
|---|---:|---:|
| Rolling median | 0.947368 | 0.884921 |
| EWMA | 0.940397 | 0.879032 |
| Linear trend | 0.884354 | 0.851927 |
| Persistence | 0.832117 | 0.827731 |
| Fine-tuned Kumo | 0.829932 | 0.822811 |
| Pretrained Kumo | 0.048780 | 0.521505 |

Fine-tuning greatly improves Kumo on this frozen synthetic protocol. The four statistical predictors still have higher point F1. Rolling median has the highest point estimate in both cohorts; this does not establish operational superiority.

## External paired F1 differences

Fine-tuned Kumo minus comparator, participant-cluster percentile-bootstrap 95% interval (20,000 repetitions, seed 29001):

| Comparator | Difference | 95% CI | Interpretation |
|---|---:|---:|---|
| Rolling median | -0.062110 | [-0.112662, -0.020364] | Interval below zero on this exploratory frozen cohort |
| EWMA | -0.056222 | [-0.110104, -0.011299] | Interval below zero on this exploratory frozen cohort |
| Persistence | -0.004921 | [-0.055654, 0.043661] | Includes zero; inconclusive |
| Linear trend | -0.029116 | [-0.090271, 0.028034] | Includes zero; inconclusive |

Intervals including zero do not demonstrate superiority or equivalence. Comparisons are not multiplicity-adjusted and omit training-seed uncertainty.

## Event-level results

External overall event recall over 60 synthetic events: fine-tuned Kumo 0.983 (59/60); persistence, rolling median, EWMA, and linear trend each 1.000 (60/60). External matched-new event recall was 0.483 (29/60) for Kumo, 0.650 for persistence, 0.600 for rolling median, 0.617 for EWMA, and 0.583 for linear trend. Overall recall asks whether any scheduled window in an event case was detected; matched-new recall asks whether detection occurs in the newly perturbed portion relative to a matched control.

Participant-cluster 95% CIs for Kumo overall event recall were [0.950, 1.000]; all four baseline overall event intervals were degenerate at [1.000, 1.000]. Matched-new event recall CIs were Kumo [0.233, 0.733], persistence [0.400, 0.883], rolling median [0.350, 0.833], EWMA [0.367, 0.850], and linear trend [0.333, 0.833]. Boundary-degenerate recall intervals and only 12 participant clusters limit the interpretation.

Paired Kumo-minus-comparator intervals for external matched-new event recall: versus persistence -0.167 [-0.350, -0.017]; rolling median -0.117 [-0.300, 0.033]; EWMA -0.133 [-0.333, 0.033]; linear trend -0.100 [-0.383, 0.183]. These small-cluster, unadjusted intervals are imprecise.

## Natural protocol flag fractions

Participant-macro flag fractions among valid windows for fine-tuned Kumo:

| Protocol | Participants with valid scores | Flag fraction | 95% participant-cluster CI |
|---|---:|---:|---:|
| Aerobic | 30/30 | 0.786894 | [0.689141, 0.871616] |
| Anaerobic | 30/31 | 0.901158 | [0.843323, 0.950731] |
| Stress | 34/34 | 0.580643 | [0.466756, 0.694163] |

The aggregate `natural_protocol_comparison.csv` also gives pooled valid-window fractions of 0.821429, 0.897233, and 0.563969. These are different estimands: pooled across windows versus the participant-macro values above. Neither is clinical accuracy, sensitivity, specificity, or false-positive rate. The natural uncertainty file uses 20,000 participant resamples.

## Motion ablation

| Seed | Motion conditioned MAE | Physiology only MAE | Better observed arm |
|---:|---:|---:|---|
| 42 | 0.020158 | 0.020815 | Motion conditioned |
| 43 | 0.019528 | 0.018162 | Physiology only |
| 44 | 0.027313 | 0.015097 | Physiology only |

The frozen analysis reports a 19.2917% mean descriptive MAE reduction for physiology-only; direction varies by seed and there are three pairs. This is exploratory validation evidence, not statistically established superiority, and it says nothing directly about anomaly detection.

## Resource benchmark

| Device/configuration | Mean latency (ms/window) | p95 (ms) | Peak process RSS (MiB) | Peak GPU allocation (MiB) |
|---|---:|---:|---:|---:|
| CPU, 1 thread, fine-tuned | 23816.57 | 23879.76 | 1164.18 | — |
| CPU, 2 threads, fine-tuned | 13659.76 | 13779.13 | 1164.18 | — |
| Tesla T4, fine-tuned | 1157.33 | 1171.66 | 1463.15 | 62.48 |

Two warm-ups and eight measured windows were used per configuration. CPU inference exceeds the five-second scoring interval; measured T4 latency is below it, but process RSS is high and these are not production hardware qualification. CPU/GPU decisions agreed on 7/8 matched windows (87.5%); this cannot establish hardware equivalence. Statistical-comparator group means around 0.41–0.43 ms are aggregate comparison timing, not full production latency.
