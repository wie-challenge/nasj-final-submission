# K06 isolated offline physiological interface

K06 implements the engineering interface for the archived physiological contract.
The only compatible worker in this phase is a synthetic test transport. The
canonical checkpoint stays private and unopened by any inference runtime. The
existing K05 decision still denies production activation, and executable MLflow
registration remains deferred.

## Compatibility matrix

| Existing component | Reusable part | Difference and K06 change |
| --- | --- | --- |
| Wellness physiological data schema | Strict schema and provenance conventions | Existing schema can carry raw GSR in arbitrary units. The new engineered schema requires calibrated EDA and exact feature names, units, alignment, and cadence. |
| Phase 3 feasibility worktree | Trailing feature and quality design | Its six-channel summary schema is different from the frozen four-channel adapter. No feasibility worktree edits were needed. |
| IMU Phase 2 and draft PR #10 | Causal windows and research isolation pattern | Their accelerometer and gyroscope features cannot provide physiological targets. K06 has no IMU caller. |
| Statistical anomaly implementation | Separate score and quality concept | Existing predictors use a different contract. K06 implements only frozen Kumo score arithmetic on supplied synthetic samples. |
| Research Kumo worker and lock | Separate process/environment pattern and pinned upstream revision | Existing runner is the two-feature pretrained SDK path and CPU dependency profile. K06 defines a separate wire contract with four features, a frozen adapter and threshold identity, and explicit masks. |
| K04 catalog and K05 qualification | Immutable lineage, research-only classification and serving exclusion | Read-only audit uses the frozen descriptor and package; governance code and eligibility remain unchanged. |

## Input and windows

The strict schema `nasj.kumo-engineered-physiology/1` accepts already-engineered
rows with integer aligned session-relative seconds, declared 1 Hz sampling,
participant and session keys, provenance, EDA calibration, and quality flags.
A null feature represents a missing value. Raw sensor observations are outside
this interface. In particular an ADC or raw GSR value cannot be submitted as
calibrated EDA. The current IMU-only bracelet remains incompatible.

| Ordered feature | Unit | Archived definition |
| --- | --- | --- |
| `hr_bpm` | bpm | HR observation on the aligned 1 Hz clock |
| `eda_us` | microsiemens | Mean calibrated EDA within the trailing half-open second `[t-1,t)` |
| `motion_energy_g` | g | RMS deviation of acceleration vector magnitudes from 1 g within the trailing half-open second `[t-1,t)` |
| `acc_magnitude_g` | g | Mean acceleration vector magnitude within that same second |

The archive pins feature order, offsets, units and the trailing half-open
aggregation. Read-only notebook source inspection corroborated the two
motion formulas and EDA mean. That notebook is outside the frozen package.
The archive documents the ten-second HR offset, inferred alignment uncertainty,
and candidate 64 counts-per-g external conversion. K06 neither applies those
raw sensor conversions nor independently validates them.

Each session uses a 100-observation window ending at the scoring timestamp.
The first eligible endpoint is row 99, followed every five observations on the
session grid. The first 90 HR and EDA values condition reconstruction of the last
10. Motion remains conditioning context throughout the window. No later
observation enters an earlier window. Duplicate and out-of-order timestamps,
or reopening an already closed participant/session block, are rejected. A gap
clears the rolling history. Endpoints stay on the session grid and report
insufficient data until 100 contiguous observations are available. Short
sessions report insufficient data. Window construction excludes interpolation
and filling. The external experiment's sparse natural-window sampling schedule
was an evaluation design and is not reproduced by this offline session grid.

## Preprocessing and quality

The cached checkout at the frozen NVIDIA revision was inspected as source.
The existing checked Git blob for `Kumo-Anomaly/sdk/feature_adapter.py` has
SHA-256 `42baab03437c4da9e3310e41e94c4aea002fe853c57441976d4a1dbeb762fcb9`.
No source was fetched, imported, or executed. The archive verifies the
float32 training-only minima and maxima, scale factor 1, no PCA, and the
four-to-forty channel padding. Scaling uses `(x - min) / (max - min)` with
a denominator of 1 for constant padded columns. The pinned adapter's
float32 non-finite transform convention is retained. The observed-value
quality gate runs first, and finite out-of-range feature values are preserved
at the feature-adapter stage.

The 40-by-100 representation has 400 observed cells, 380 conditioning cells,
and 20 target cells. The remaining 36 channels are never observed. Conditioning
uses a single mean across the 380 conditioning cells and sample standard
deviation with `1e-5` added after the square root. Conditioning values are
clipped to `[-10,10]`. Only the two latest scaled target values remain on the
host for scoring. The worker receives zero for hidden targets and padding.

The base quality policy rejects non-finite values in any of the four features,
nonpositive HR or EDA, and any invalid accelerometer observation over the full
window. Nulls are reported through non-finite rejection, with missing channels
separately identified. An exact float32 EDA flatline over the last 10 points
is diagnostic only. The external-natural profile additionally requires
every row's archived multivariate-validity flag. Contradictory metadata
returns a rejected result. The archived policy has no physiological upper
bounds, flatline rejection, or independent accelerometer plausibility check.
A future version should qualify physical bounds, near-flatline and contact
diagnostics, calibrated sensors, and timestamp alignment separately. It must
preserve the distinction between the archived and proposed policies.

## Worker boundary and score

The injectable transport exchanges bounded JSON using protocol
`nasj.kumo-offline-worker/1`. The client probes worker capabilities, then
submits one masked tensor and its relative timepoints. It requires matching
checkpoint, adapter, reconstruction policy, thresholds and config identities.
The request binds the sampling seed and carries a correlation digest, 3 samples,
and 20 DPM steps. Participant and session labels and actual HR/EDA targets stay
local. A compatible response echoes the identity and correlation digest and
provides three finite normalized reconstructions of both ten-point targets.
The current client requires a synthetic worker and rejects engineered research
observations at execution time.

Historical internal seeds use the first four SHA-256 bytes of the
`validation:{participant}:{relative_second}` or
`test:{participant}:{relative_second}` key, interpreted big-endian modulo
`2**31 - 1`. The external notebook source uses
`physionet-external-v1:38001:{session_key}:{relative_second}` with the same
reduction. Matched cases reuse the same seed. A future Torch worker must
qualify its own device RNG behavior.

Host-side scoring reverses conditioning normalization and takes the median
of the three samples per channel at the latest completed observation. It
computes absolute HR and EDA residuals in feature-adapter scaled units, then
takes their mean. The frozen threshold is `0.040283508598804474` and comparison
is strictly greater than. Equality is within the threshold under this rule.
A synthetic threshold exceedance carries no medical, stress-event, or clinical
interpretation.

Results distinguish valid research scores, threshold exceedance, rejected
input, insufficient data, incompatible runtime, unavailable runtime, and
execution failure. Failed and unavailable outcomes have null score and
threshold flag. The host enforces input, request and response sizes and one
in-flight call per client, with no queue. It passes the remaining deadline
to the transport and discards late replies. Tests use an explicitly synthetic
subprocess for timeout propagation. A future supervised worker must enforce
bounded streaming reads, OS-level memory and CPU controls, child-process
termination and reaping, and clean recovery after failure. The configurable
memory setting is a proposed budget. K06 did not measure or change production
resource qualification.

## Environment restoration specification

The evaluated reference stack recorded Python **3.12.15**, PyTorch
**2.7.1+cu126**, CUDA **12.6**, and Tesla T4. A separate initial environment
smoke recorded Python 3.13.16 and PyTorch 2.11.0+cu130. The resolved reference
dependency file identifies the CUDA 12.6 stack, including NumPy 1.26.4, pandas
2.2.3, SciPy 1.15.3, scikit-learn 1.6.1, PyYAML 6.0.2, and relevant CUDA,
cuDNN and Triton dependencies. Its SHA-256 is
`57e9a3aa7db3d8d9e1bfcf19082efcfca88d6f510681b536ca10fbc27806a42d`.

- Upstream `NVIDIA/Kumo-TS` Git revision is
  `ad459475d1302fc8365e7117e39837a8ecb6a7e3`. The required source includes
  `models.main_model.TSDiffuser_Generic`, its diffusion modules, the DPM solver
  utility, and `sdk.feature_adapter.FeatureAdapter` under `Kumo-Anomaly`.
- Pretrained `nvidia/Kumo-Anomaly` revision is
  `5724bc9d0459c1cc8b114a67288925298ed380c8`. Preserve the separately hashed
  canonical fine-tuned checkpoint and effective configuration. Do not substitute
  pretrained weights for it.
- The existing `research/kumo/uv.lock` isolates a CPU Torch 2.7.1 runner. It
  is useful for layout and source pinning and differs from the evaluated CUDA
  stack. The historical CPU benchmark adapted CUDA RNG calls and did not
  establish CPU/GPU decision equivalence.
- After separate authorization, establish redistribution and licensing clearance,
  verify the source revision and approved distribution hashes, and freeze a
  dedicated reference-platform lock, wheel inventory, Python build, driver,
  OS and hardware description. Restore in an isolated unprivileged environment
  with the private package mounted read-only and no network during execution.
  Record exact artifact identities and environment restoration results.
- Offline qualification then needs safe checkpoint loading, synthetic parity
  against the pinned runtime, reproducible reconstruction and masking, hardware
  resource measurements, and fresh authorized independent evaluation before
  any operational claim. Neither consumed held-out split may be reused as
  fresh qualification evidence.

K06 installed no Torch, CUDA, or upstream dependencies into the API environment.
The environment specification has no clean-restoration or numerical runtime
qualification result.

## Repeat validation

```sh
uv run --extra wellness --extra mlops python -m nasj_ai.wellness.offline_physiology.audit
uv run --extra wellness --extra mlops pytest -q tests/unit/test_offline_physiology.py
uv run --extra wellness --extra mlops python -m nasj_ai.mlops.kumo_qualification verify --json
```

Pass `--upstream-adapter /path/to/existing/Kumo-Anomaly/sdk/feature_adapter.py`
to verify the cached source hash as well. The audit reads the frozen metadata
and verifies private lineage. It does not start a worker.

W03 gains an engineered input and causal window contract. W05 gains a synthetic
worker interface and score compatibility checks. M04 records interface evidence
only. M05 production exclusion and the frozen K05 decision remain unchanged.
M06 gains structured offline failure outcomes. Device integration, live
monitoring and production qualification remain open. K07 must preserve the
baseline evidence and thresholds. K08 still needs isolated backup and restore.
K09–K10 should carry forward the regression and provenance evidence and clearly
record which runtime and scientific claims remain unqualified.

## Local acceptance on 2026-12-08

K02–K05 were reverified against the approved artifact, batch, descriptor and
decision identities. The frozen adapter and metadata passed the interface
audit, including the local pinned upstream adapter source hash. Acceptance
used synthetic observations only. The window endpoints were 99, 104 and
109 seconds. An independent calculation matched the conditioning mean and
standard deviation. The tensor contained 400 observed, 380 conditioning and
20 target cells. A synthetic mock score of 0.25 exceeded the frozen threshold.
A worker failure returned a null score and threshold flag. The registry
versions and aliases matched their before-snapshot, and the local activation
service remained absent and inactive.

Python 3.12 and 3.14 each ran 367 passing regression tests with 5 skipped.
The K06 module contributed 34 synthetic tests. No consumed dataset was scored.
