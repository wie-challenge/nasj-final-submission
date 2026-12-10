# K07 statistical baseline preservation

The four frozen statistical methods are available through the K06 offline
interface for synthetic arithmetic only. The read-only audit creates a
versioned view of the existing catalog, historical runs, and evidence hashes.
It adds no private catalog file and makes no MLflow writes.

## Compatibility matrix

| Component | Archived requirement | K07 decision |
| --- | --- | --- |
| Existing wellness anomaly detectors | Predict the last HR/EDA target from a fixed 90-row history and average absolute scaled residuals | Existing rolling z-score/MAD and EWMA detectors standardize per-observation residuals. Existing EWMA initializes from warm-up mean and variance. Their score semantics and thresholds differ, so they remain separate. |
| Draft PR #10 IMU baselines | Four engineered physiological features with only HR and EDA entering prediction | The IMU branch uses motion features and variance-scaled residuals. Its feature contract and online scoring remain unchanged. |
| K06 engineered input, windows, quality and scaling | 1 Hz, 100 rows, 90 history rows, 10 target rows, five-second stride | Reuse K06 validation, causal boundaries and quality handling. Both K06 and K07 call the same float32 frozen scaler. |
| K06 Kumo reconstruction | Conditioning-only normalization and masked diffusion | Statistical predictions use the adapter-scaled HR/EDA directly. They use no Kumo normalization, motion conditioning or random seed. |
| K03/K04/K05 evidence | Existing runs, per-method thresholds, qualified research-only boundary | K07 verifies the existing runs and catalog associations, binds additional aggregate tables by hash, and preserves the production denial. |

## Frozen definitions

In a single window, let `x[0]` through `x[89]` be the first 90 pairs
of adapter-scaled HR and EDA. `x[99]` is the latest observation, ten
positions after `x[89]`. The other target values are never used by the
predictors. The four methods apply the following definition independently
to each physiological feature.

| Method ID | Lookback | Exact prediction |
| --- | ---: | --- |
| `persistence` | 1 | Return `x[89]`. |
| `rolling_median_30s` | 30 | Median of `x[60:90]`. For 30 rows this averages the middle two ordered values. |
| `ewma_alpha_0_1` | 90 | Initialize level to `x[0]`, then apply `level = 0.1*x[i] + 0.9*level` for `i=1..89`. Use the final level for the latest target. |
| `linear_trend_30s` | 30 | Fit slope and intercept with `np.polyfit(deg=1)` on local indices 0–29 for `x[60:90]`. Evaluate slope times 39 plus intercept. |

The saved train-only min–max transform is float32. The first 90 physiological
pairs and final target are widened to float64 for fitting and residuals. The
score is the mean of the two absolute differences from the latest targets,
in feature-adapter scaled units. Tests check numerical tolerances. This
does not establish bitwise parity across NumPy versions and platforms.

Missing values, invalid numbers, nonpositive HR/EDA, invalid motion flags,
cadence gaps, and participant/session boundaries follow K06. Even though
motion values never enter the predictors, a motion quality rejection still
invalidates the window. An EDA flatline is an archived diagnostic. It can
change independently of a prediction when target values vary. Rejected or
unavailable outputs carry null scores and flags.

## Thresholds and historical evidence

The threshold file is verified by SHA-256
`f6bb423c44c8de7c2d43d91c93976e6db826c4d760ec9a61e265f9e0e641d7dc`.
Calibration used the 95th percentile with NumPy's `higher` method on 36
valid reference scores per method across four participants. The archived
calibration excluded synthetic events. Every method uses its own threshold
with a strict greater-than comparison. Equality does not produce an exceedance.

| Method | Threshold | Validation macro MAE | Internal synthetic F1 | External synthetic F1 |
| --- | ---: | ---: | ---: | ---: |
| Persistence | 0.011638665571808815 | 0.0053142402321100235 | 0.832116788321168 | 0.8277310924369747 |
| Rolling median | 0.016547714360058308 | 0.007218736922368407 | 0.9473684210526315 | 0.8849206349206349 |
| EWMA | 0.015027502729163613 | 0.005978814405329823 | 0.9403973509933775 | 0.8790322580645161 |
| Linear trend | 0.01448760142506358 | 0.00783359393161818 | 0.8843537414965986 | 0.8519269776876268 |
| Fine-tuned Kumo | 0.040283508598804474 | 0.020158462598919867 | 0.8299319727891157 | 0.8228105906313645 |
| Pretrained Kumo | 0.428497850894928 | 0.2565614714287221 | 0.048780487804878044 | 0.521505376344086 |

The audit verifies the K02 package and K04 descriptor, checks the complete K03
batch, and compares the six archived method summaries to MLflow. It verifies
the archived calibration and internal scoring function structure as source
syntax. External scoring references the same archived predictor. The audit
binds the protocol manifests, consumed partitions, natural flag fractions,
sensor-fault tables, matched-control evidence, bootstrap intervals, paired
comparisons, resource measurements, and exploratory ablation by SHA-256.
The external matched-new-event recall is preserved from the archive without
adding a metric to the historic MLflow runs. The view distinguishes that
value from internal matched-new-event counts and overall event recall.

Persistence led validation reconstruction MAE. Rolling median led point F1
under both frozen synthetic protocols. Fine-tuning improved Kumo over the
pretrained variant. The archived 20,000-repetition participant-cluster
bootstrap, with four internal and twelve external synthetic participants,
reported fine-tuned-minus-rolling-median F1 differences of about -0.1174
(95% interval [-0.2246, -0.0434]) internally and -0.0621
([-0.1127, -0.0204]) externally. These paired intervals describe the
frozen protocols and sampled participants. The comparisons are exploratory,
without multiplicity adjustment or training-seed uncertainty. Natural
protocol flag fractions carry no clinical false-positive interpretation.

The historical fine-tuned Kaggle CPU configurations measured all four
statistical methods together at means of 0.4296968674771051 ms and
0.4108880512694668 ms per comparison group with one and two threads.
Corresponding Kumo means were 23,816.567284375196 ms and
13,659.756950625024 ms. The group timings do not provide method-specific
production latency, memory, or end-to-end measurements. Per-method
historical validation timing remains referenced separately.

Rolling median remains a candidate for separate lightweight operational
qualification. Future selection requires fresh independent evaluation,
verified signal quality, event recall, false-alert burden, latency, memory,
hardware compatibility, and privacy evidence. No statistical method has an
executable registry version, serving alias, or production approval. The
archived evaluation partitions remain consumed.

## Repeat verification

```sh
uv run --extra wellness --extra mlops python -m nasj_ai.wellness.offline_physiology.baseline_audit
uv run --extra wellness --extra mlops pytest -q tests/unit/test_physiological_baselines.py
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_qualification verify --json
```

The audit returns a deterministic `nasj.statistical-baseline-audit/1` view.
Each method includes `nasj.physiological-baselines/1`, its input schema, exact
parameters, threshold, adapter and evidence identities, resource reference,
historical run, and pending operational qualification. The view identity is
a hash of the canonical fields excluding the identity field.

## Traceability and K08

W03 and W05 gain reuse evidence for the archived input, quality and window
contract and synthetic baseline arithmetic. M01–M03 gain verified frozen
lineage and historical evaluation references. M04 records statistical
comparisons and pending independent qualification. M05 retains the existing
production exclusion. M06 remains unchanged for live monitoring.

K08 must preserve the private K02 package and receipt, K04 descriptor, K05
decision, and loopback MLflow database and artifact volume. The K07 audit
view can be regenerated after restoration. Test the restore in isolation
and compare all frozen identities and historical run associations before
relying on it.

## Local verification on 2026-12-08

The read-only audit returned view identity
`4572025505aaa270f5e84de6015f7d0358999db0986560ac90d78a8918085a0a`
with 27 verified source references. All four baseline runs remain in
experiment 5.

| Baseline | Historical MLflow run |
| --- | --- |
| Persistence | [578c79e0627747f384d9473e25344770](http://127.0.0.1:5000/#/experiments/5/runs/578c79e0627747f384d9473e25344770) |
| Rolling median | [97067630aff947389bdbf5cbf9c9a3b7](http://127.0.0.1:5000/#/experiments/5/runs/97067630aff947389bdbf5cbf9c9a3b7) |
| EWMA | [3a7e889d464d4b17825e1a30ab3d58a5](http://127.0.0.1:5000/#/experiments/5/runs/3a7e889d464d4b17825e1a30ab3d58a5) |
| Linear trend | [fdaa9d288d394dd5a2eca6a6a079424f](http://127.0.0.1:5000/#/experiments/5/runs/fdaa9d288d394dd5a2eca6a6a079424f) |

Python 3.12 and 3.14 each reported 384 passing tests and 5 skipped, including
17 K07 synthetic arithmetic and provenance tests.

Repeating the audit produced byte-identical output. Independent checks verified
all 27 source hashes, the six thresholds, and the catalog run associations.
Synthetic acceptance with the actual frozen scaler yielded a residual within
1e-6 of 0.125 for each method. Varying hidden targets before the scored endpoint
left the residuals unchanged. The K02–K06 verification outputs, all 20
historical runs, registry versions and aliases, and local activation service
state matched their before-snapshots.
