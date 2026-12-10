# Experimental methodology reconstruction

## Research question and estimand

The archived experiment compares a fine-tuned pretrained multivariate diffusion anomaly model with its pretrained checkpoint and four causal statistical predictors. The experiment predicts/reconstructs heart rate and electrodermal activity over a ten-second horizon, then thresholds the latest residual as an experimental anomaly flag. Scripted perturbations assess whether flags distinguish the perturbed source from matched controls. Natural recordings describe flag frequency during protocol phases. Neither outcome is a medical diagnosis, clinical sensitivity, or false-positive rate.

## Cohorts and partitions

The model development manifest identifies EmpaticaE4Stress (Mendeley Data, version 2; 29 participant IDs in the feature manifest) as the primary source, with participant-disjoint, group-aware split (seed 42). Training and validation contain 81 and 20 windows. Train-only rows fit the scaler. Frozen internal anomaly evaluation has four participant clusters; the selected PhysioNet external synthetic cohort has twelve. External natural analysis includes 98 recordings across aerobic, anaerobic, and stress categories. Internal/external test partitions are consumed. Cross-dataset participant identity is unverified; independence must not be asserted.

The analysis cohort counts differ from the full source dataset enrollment. Counts here refer to the analysis manifests, not every source record. Raw data and full upstream source are not in the frozen archive.

## Features and preprocessing

The archived contract is `hr_bpm` (beats/min), `eda_us` (microsiemens), `motion_energy_g` (g), and `acc_magnitude_g` (g), represented at 1 Hz. HR and EDA are targets; motion channels are conditioning context. A global min–max adapter fit on training rows maps the features to 40 positions; 36 padded channels remain zero/unobserved. No PCA is used. Invalid values, cadence gaps, and participant/session boundaries follow archived quality rules rather than being bridged.

The feature manifest records a 10 s HR offset observed in 12 participants and inferred in 17; EDA offset is inferred. EDA repair and acceleration conversion conventions are not independently validated. The external plan says exact export alignment, HR availability, marker semantics, clinical normality, and cross-dataset identity remain unverified.

## Window and conditioning contract

Each window is 40×100. Four channels carry data; 36 are padding. The first 90 seconds are history and the final 10 seconds the reconstruction target. Conditioning includes 100 positions of each motion channel and 90 positions of HR and EDA: 380 conditioned cells. The final 10 HR and 10 EDA values are masked: 20 target cells. Training windows use 10 s stride; evaluation scoring is scheduled every 5 s.

## Diffusion training objective and score

Let `x` be the 40×100 adapter-scaled data, `m` the observed mask, and `c` the conditioning mask. Per-window mean and sample variance use conditioned cells only; normalized values are clipped to [-10,10]. The effective checkpoint configuration specifies 500 diffusion steps and a linear beta schedule from `beta_start=0.0001` to `beta_end=0.01`; it also records six denoising layers, 128 channels, eight attention heads, time embedding dimension 256, feature embedding dimension 64, and side dimension 320. At diffusion step `t`, the source forms `z_t = sqrt(alpha_t) z_0 + sqrt(1-alpha_t) (0.999 epsilon)`, where `epsilon ~ N(0,I)`, masks unobserved padding, and predicts noise; `alpha_t` refers to the checkpoint buffer `alpha_torch[t]`. The full upstream model implementation and its exact schedule-buffer construction are not bundled, so the numerical per-step alpha coefficients were not independently reconstructed. The implemented loss is:

`L = sum(((epsilon - epsilon_theta(z_t, c, t)) * (m-c))^2) / (sum(m-c)+1e-8)`.

The target mask restricts loss to the 20 hidden physiological cells. Do not substitute a different conventional diffusion objective in the manuscript.

Inference uses three reconstruction samples and 20 DPM-Solver++ steps. Outputs are inverse-normalized; the median sample is used. At the latest completed observation, `s = (|HR - HR_hat| + |EDA - EDA_hat|)/2`, in feature-adapter scaled units. Each model has its own frozen threshold; a flag requires strict `score > threshold`. Thus reconstruction MAE and thresholded anomaly discrimination are separate estimands.

## Training and selection

Fine-tuning starts from the pinned pretrained checkpoint and updates all 2,439,169 parameters. Archived configuration: seed 42, float32, AdamW, learning rate `1e-5`, weight decay `1e-4`, batch size 2, gradient norm clip 0.5, five epochs, 41 steps/epoch, 205 optimizer steps, no scheduler. The data comprise 81 train and 20 validation windows. Selection minimizes participant-macro validation reconstruction MAE with earliest epoch tie-break; epoch 4 was selected. The run report says no test/external data loaded and no threshold calibration during training. Environment: Python 3.13.16, PyTorch 2.11.0+cu130, CUDA 13.0, Tesla T4.

## Baselines and calibration

Each predictor is applied independently to the two scaled physiological histories:

| Method | Exact rule |
|---|---|
| Persistence | Last available history value `x[89]` |
| Rolling median | Median of `x[60:90]`; for 30 values, average the middle pair |
| EWMA | Initialize `x[0]`; recurse `level = 0.1*x[i] + 0.9*level` through `i=89` |
| Linear trend | `np.polyfit(deg=1)` on indices 0–29 for `x[60:90]`; extrapolate to index 39 |

All produce the same mean absolute latest-target residual. The frozen calibration report uses the 95th percentile with NumPy `higher` on 36 valid reference scores/method across four participants; synthetic events are excluded. Frozen thresholds: persistence 0.011638665571808815; rolling median 0.016547714360058308; EWMA 0.015027502729163613; linear trend 0.01448760142506358; fine-tuned Kumo 0.040283508598804474; pretrained Kumo 0.428497850894928.

## Synthetic and natural evaluation

Internal synthetic evaluation compares frozen methods on 20 generated events from four participant clusters. External evaluation selects 12 source participants. The case manifest contains 108 files total: 12 unmodified reference files, 60 physiological-perturbation cases, and 36 sensor-fault cases. Thus each participant contributes one reference plus eight perturbation scenarios. Scoring schedules contain nine windows/case at five-second intervals. Physiological perturbations include sustained HR rises/falls, gradual EDA rise, combined changes, and a brief HR transient. External evaluation reuses internal thresholds without refitting. Point-level precision/recall/F1 use only physiological-event scoring opportunities inside event intervals as positives and matched unmodified reference scoring opportunities as negatives: a flagged event point is TP, an unflagged or invalid event point is FN, and a flagged reference point is FP. Pre-event/post-event points and sensor-fault cases are excluded from this physiological point-F1 calculation. Event recall instead counts event cases with any valid flagged point; matched-new recall counts event cases with at least one event flag whose matched control point is not flagged. These are distinct estimands.

Natural evaluation schedules 12 evenly spaced windows for each of 98 recordings before quality rejection. Valid windows: 280/372 aerobic, 253/384 anaerobic, and 383/420 stress. Protocol labels describe context, not adjudicated anomalies.

## Uncertainty, ablation, resources

The paired percentile bootstrap resamples participant clusters, preserves method pairing, and uses 20,000 repetitions, 95% intervals and seed 29001. It has four internal and twelve external synthetic clusters; is exploratory, unadjusted for multiplicity, and conditional on frozen checkpoint and thresholds. It excludes training-seed uncertainty. Natural categories are resampled separately.

Motion ablation uses three paired seeds (42, 43, 44), identical physiological targets/splits/windows and five-epoch training. Motion conditions on four features/380 cells; physiology-only on two/180. Its endpoint is validation reconstruction MAE, not detection. The manifest records the failed original replay gate for motion seed 42 and a decision to continue exploratorily after observing the failure; disclose this potential bias.

Benchmarks use two warmups and eight measured windows for each of six model/device/thread combinations. CPU one/two-thread and Tesla T4 results are from Kaggle. CPU Kumo latency exceeds a five-second cadence; T4 is faster but does not qualify production hardware. CPU/GPU flag agreement is eight matched windows only.
