# Comparative Evaluation of Diffusion-Based Physiological Anomaly Detection and Lightweight Statistical Baselines Across Synthetic Perturbations and Natural Protocol Recordings

**Draft status:** Initial evidence-based draft. Numerical results are from frozen aggregate evidence; no new scores were computed. Bracketed reference keys map to `references/references.bib`. Claims that remain unverified are marked in the text and `../audit/claim_verification.md`.

## Abstract

**Background.** Reconstruction-based anomaly detection is attractive for wearable time series because labeled anomalies are scarce, but lower reconstruction error does not necessarily yield better anomaly discrimination. **Objective.** We compared a fine-tuned diffusion-based Kumo model with its pretrained checkpoint and four lightweight causal statistical predictors on archived physiological data, scripted perturbations, and natural protocol recordings. **Methods.** The model used 1 Hz heart-rate, electrodermal-activity, and motion-derived inputs in 100-observation windows, conditioning on 90 seconds of physiological history and motion while masking a 10-second HR/EDA target. Fine-tuning used 81 training and 20 validation windows, with epoch selection by participant-macro validation reconstruction MAE. Frozen thresholds were evaluated on internal (four participant clusters) and selected external synthetic (12 clusters) evidence. Paired participant-cluster percentile bootstrap intervals used 20,000 repetitions. **Results.** Fine-tuning reduced validation MAE from 0.25656 to 0.02016, but persistence achieved 0.00531. Fine-tuned Kumo synthetic point F1 was 0.82993 internal and 0.82281 external, below rolling median (0.94737 and 0.88492) and EWMA (0.94040 and 0.87903). External Kumo-minus-baseline F1 differences were -0.06211 (95% CI -0.11266 to -0.02036) versus rolling median and -0.05622 (-0.11010 to -0.01130) versus EWMA. Matched-new event recall was 0.483 for Kumo and 0.583–0.650 for the statistical baselines. Natural valid-window flag fractions were 0.787 for aerobic, 0.901 for anaerobic, and 0.581 for stress recordings; these are descriptive protocol summaries, not accuracy metrics. Mean inference latency was 13.66 s/window on two-thread CPU and 1.16 s/window on a Tesla T4 in the archived benchmark. **Limitations.** Synthetic events are not clinical labels; natural protocol flags are not accuracy or false-positive rates. The bootstrap has few clusters, training replay failed its epoch-one tolerance, and independent computational reproduction, clinical validation, and production qualification were not completed. **Conclusion.** Fine-tuning improves Kumo over its pretrained state, but simple statistical predictors are stronger on the archived synthetic detection metrics and are substantially cheaper. These findings motivate fresh independent evaluation rather than clinical or deployment claims.

## 1. Introduction

Wearable sensors provide repeated physiological measurements, but interpreting heart rate, electrodermal activity (EDA), and movement is difficult because signals are noisy, activity dependent, and affected by device and alignment choices. An anomaly score based on reconstruction error can indicate disagreement between a model and an observed signal; it does not identify cause or clinical meaning. These distinctions are especially important when anomaly labels are unavailable or are replaced by scripted perturbations.

Diffusion-based reconstruction has been studied for multivariate time-series anomaly detection, alongside classical and neural methods [Pintilie2023]. NVIDIA Kumo-Anomaly is a conditional diffusion model for multivariate sequences [NVIDIAKumoDocs]. This project adapts its pretrained checkpoint to a compact physiological representation and compares it with causal baselines. A benchmark on induced-stress and exercise recordings provides protocol context [Hongn2025], but the present task does not use clinical outcomes.

The research questions are: (1) whether fine-tuning improves reconstruction and synthetic detection over pretrained Kumo; (2) whether the diffusion model improves over simple causal predictors; (3) whether motion conditioning changes physiological reconstruction; and (4) what latency and reproducibility costs remain. Contributions are limited to a retrospective, frozen-evidence comparison, a small exploratory motion ablation, and a source-to-evidence audit. The paper does not claim clinical anomaly detection.

## 2. Related work

Relevant literature includes multivariate time-series anomaly detection using reconstruction and diffusion models [Pintilie2023], model-specific Kumo documentation and source [NVIDIAKumoDocs], and the Empatica E4 stress/exercise data source [AltalebDataset; Hongn2025]. The dataset article describes stress, aerobic and anaerobic protocols; those labels are not equivalent to anomaly adjudication. Detailed coverage of wearable signal artifacts, EDA physiology, participant-independent validation, and statistical baseline comparisons remains to be completed. The reference list is intentionally short pending a verified literature review.

## 3. Materials and Methods

### 3.1 Study design and data

This is a retrospective comparison of a frozen model and existing evaluation outputs. The primary feature manifest names EmpaticaE4Stress version 2 and lists 29 participant identifiers. The participant split is group-aware and participant-disjoint for training, validation, and internal test partitions. The external PhysioNet evaluation selected 12 participants for synthetic perturbation analyses and includes natural protocol summaries from 98 recordings. Its case manifest contains 108 files: 12 unmodified references, 60 physiological-perturbation cases, and 36 sensor-fault cases. Cross-dataset identity overlap is unverified, so the external cohort is not called an independent-person cohort. Raw data are not included in the paper worktree.

### 3.2 Signal representation and windows

The engineered input is sampled at 1 Hz and contains HR (bpm), EDA (µS), motion energy (g), and acceleration magnitude (g). HR/EDA are targets; motion channels are context. A training-only global min–max adapter maps four features into 40 channels; 36 padding channels remain zero. Each model window contains 100 seconds: 90 seconds of history and a 10-second masked HR/EDA target. This creates 380 conditioned cells and 20 hidden physiological target cells. Training stride is 10 seconds; scoring schedule is 5 seconds. The exact preprocessing contains inferred time offsets and signal transforms that need independent verification.

### 3.3 Model, training, and score

The archived Kumo configuration contains 2,439,169 parameters and uses a masked diffusion noise-prediction loss. Training starts from the pinned pretrained checkpoint and updates all parameters using AdamW, learning rate 1e-5, weight decay 1e-4, batch size 2, gradient clipping at 0.5, float32, and five epochs (205 optimizer steps), seed 42. The best checkpoint minimizes participant-macro validation reconstruction MAE; epoch 4 was selected. The sampler generates three samples with 20 DPM-Solver++ steps. The median sample is used, and score is the average of latest-position absolute residuals for HR and EDA in adapter-scaled units. The precise loss and predictor definitions appear in `../evidence/methodology_reconstruction.md`.

### 3.4 Statistical comparators and thresholds

Comparators are persistence, 30-second rolling median, EWMA (alpha 0.1), and 30-second linear trend. They predict HR and EDA separately from the same 90-observation history and use the same residual score. Each method has a distinct frozen threshold calibrated using reference scores; the archived threshold method is 95th percentile with NumPy `higher`, excluding synthetic events. The flag rule is strict score greater than threshold. Thresholds were frozen before external evaluation; no external refit is claimed.

### 3.5 Evaluation outcomes

Evaluation covers validation reconstruction MAE; point-level precision, recall and F1 on internal and external scripted events; overall event recall; matched-new event recall; natural protocol flag fractions and coverage; and resource measurements. For synthetic point F1, positives are scoring opportunities inside physiological-event intervals and negatives are matched unmodified reference opportunities: flagged event points are TP, unflagged or invalid event points are FN, and flagged reference points are FP. Pre-event/post-event points and sensor-fault cases are excluded from this point-F1 calculation. Overall event recall counts a physiological-event case if any scheduled event point is flagged; matched-new event recall requires a flag whose corresponding matched control point is not flagged. Natural protocol labels are not anomaly labels.

### 3.6 Statistical analysis

The preserved uncertainty analysis uses paired participant-cluster percentile bootstrap, 20,000 repetitions, 95% intervals, seed 29001. It resamples four internal or twelve external synthetic participant clusters, preserves paired model comparisons, and excludes training-seed uncertainty. Comparisons are exploratory and not multiplicity adjusted. Natural protocol confidence intervals resample participant clusters within category. No new inferential analysis was performed for this draft.

### 3.7 Ablation and benchmarking

The motion-conditioning ablation compares six five-epoch runs: motion-conditioned and physiology-only arms at seeds 42, 43, and 44. Targets, windows, split and optimizer budget are held according to the archived protocol. The endpoint is validation reconstruction MAE. Resource benchmarking uses two warmups and eight measured windows across CPU one/two thread and Tesla T4 GPU settings. Full implementation and evidence paths are in `../audit/code_audit.md` and `../evidence/evidence_ledger.csv`.

## 4. Results

### 4.1 Training and validation

**Table 1.** Archived training loss and participant-macro validation reconstruction MAE by epoch.

| Epoch | Training noise-prediction loss | Validation MAE | Optimizer steps |
|---:|---:|---:|---:|
| Pretrained (0) | — | 0.256561 | 0 |
| 1 | 0.400498 | 0.027586 | 41 |
| 2 | 0.262366 | 0.033786 | 82 |
| 3 | 0.287833 | 0.026224 | 123 |
| 4 (selected) | 0.235537 | 0.020158 | 164 |
| 5 | 0.234813 | 0.025983 | 205 |

The best fine-tuned checkpoint has validation participant-macro MAE 0.0201585; pretrained Kumo has 0.2565615. Persistence is lower at 0.0053142. Fine-tuning therefore improves Kumo relative to its pretrained checkpoint, but not against persistence on this reconstruction endpoint.

### 4.2 Synthetic point metrics

**Table 2.** Point F1 on internal and selected external synthetic physiological perturbations.

| Model | Internal F1 | External F1 |
|---|---:|---:|
| Persistence | 0.832117 | 0.827731 |
| Rolling median | 0.947368 | 0.884921 |
| EWMA | 0.940397 | 0.879032 |
| Linear trend | 0.884354 | 0.851927 |
| Fine-tuned Kumo | 0.829932 | 0.822811 |
| Pretrained Kumo | 0.048780 | 0.521505 |

All four statistical predictors exceed fine-tuned Kumo point F1 in both archived synthetic cohorts. Fine-tuning improves over pretrained Kumo by a wide margin.

### 4.3 Paired uncertainty and event recall

External fine-tuned Kumo-minus-comparator point-F1 differences and paired participant-cluster intervals are shown in Table 3. Intervals for persistence and linear trend include zero and do not establish superiority or equivalence. Comparisons are exploratory and unadjusted.

**Table 3.** Paired external synthetic point-F1 differences (Kumo minus comparator).

| Comparator | Kumo minus comparator F1 | Paired 95% CI |
|---|---:|---:|
| Rolling median | -0.062110 | [-0.112662, -0.020364] |
| EWMA | -0.056222 | [-0.110104, -0.011299] |
| Persistence | -0.004921 | [-0.055654, 0.043661] |
| Linear trend | -0.029116 | [-0.090271, 0.028034] |

Overall event recall counts a case as detected if at least one valid event point is flagged. Matched-new recall additionally requires that the aligned matched-control point is not flagged. Table 4 shows these case-level estimates and participant-cluster intervals. Point F1 counts event scoring opportunities, so it answers a different question from case-level event recall.

**Table 4.** External case-level event recall across 60 synthetic physiological events; intervals are participant-cluster percentile bootstrap 95% CIs.

| Method | Overall detected events / 60 (recall; 95% CI) | Matched-new detected events / 60 (recall; 95% CI) |
|---|---|---|
| Fine-tuned Kumo | 59/60 (0.983; [0.950, 1.000]) | 29/60 (0.483; [0.233, 0.733]) |
| Persistence | 60/60 (1.000; [1.000, 1.000]) | 39/60 (0.650; [0.400, 0.883]) |
| Rolling median | 60/60 (1.000; [1.000, 1.000]) | 36/60 (0.600; [0.350, 0.833]) |
| EWMA | 60/60 (1.000; [1.000, 1.000]) | 37/60 (0.617; [0.367, 0.850]) |
| Linear trend | 60/60 (1.000; [1.000, 1.000]) | 35/60 (0.583; [0.333, 0.833]) |

The paired matched-new recall difference excludes zero only versus persistence (-0.167; 95% CI [-0.350, -0.017]); intervals versus rolling median (-0.117; [-0.300, 0.033]), EWMA (-0.133; [-0.333, 0.033]), and trend (-0.100; [-0.383, 0.183]) include zero.

### 4.4 Natural protocol recordings

**Table 5.** Fine-tuned Kumo flag fractions across natural protocol recordings.

| Protocol | Participants with valid scores | Participant-macro valid-window flag fraction (95% CI) | Pooled valid-window fraction |
|---|---:|---:|---:|
| Aerobic | 30/30 | 0.786894 [0.689141, 0.871616] | 0.821429 |
| Anaerobic | 30/31 | 0.901158 [0.843323, 0.950731] | 0.897233 |
| Stress | 34/34 | 0.580643 [0.466756, 0.694163] | 0.563969 |

The participant-macro and pooled-window columns use different estimands. These summaries quantify model flag behavior under recorded protocols; they do not estimate clinical accuracy, sensitivity, specificity, or false-positive rates.

### 4.5 Motion ablation and resource use

Motion-conditioned validation MAE was lower for seed 42, while physiology-only was lower for seeds 43 and 44 (Table 6). The archive reports a descriptive 19.2917% mean MAE reduction for physiology-only, but three seed pairs cannot support a stable superiority claim. The original replay gate failure and post-failure continuation decision further qualify interpretation.

**Table 6.** Motion-conditioning ablation validation MAE by paired training seed.

| Seed | Motion-conditioned MAE | Physiology-only MAE |
|---:|---:|---:|
| 42 | 0.020158 | 0.020815 |
| 43 | 0.019528 | 0.018162 |
| 44 | 0.027313 | 0.015097 |

Fine-tuned Kumo resource measurements are summarized in Table 7. CPU inference exceeds the five-second scoring cadence. The 87.5% CPU/GPU flag agreement uses eight windows and does not establish device equivalence.

**Table 7.** Archived fine-tuned Kumo latency and memory measurements by device configuration.

| Hardware | Mean latency (ms/window) | p95 latency (ms/window) | Peak process RSS (MiB) | Peak GPU allocation (MiB) |
|---|---:|---:|---:|---:|
| CPU, one thread | 23,816.57 | 23,879.76 | 1,164.18 | — |
| CPU, two threads | 13,659.76 | 13,779.13 | 1,164.18 | — |
| Tesla T4 | 1,157.33 | 1,171.66 | 1,463.15 | 62.48 |

## 5. Discussion

Fine-tuning markedly improves the pretrained Kumo reconstruction and synthetic F1 results. Yet this improvement does not make the diffusion model the strongest comparator: simple causal predictions yield lower validation MAE for persistence and higher point F1 for all four baselines on the frozen synthetic protocols. A model can reconstruct usual signal behavior accurately without separating perturbation windows from controls well. Conversely, low residuals do not establish detection validity.

The result is consistent with a practical concern in generative detection: reconstruction capacity and score calibration interact. Here the simple methods have fewer parameters, tiny measured inference time, and competitive or better event metrics. Rolling median and EWMA appear promising for future operational research, but only on a new untouched cohort with a prospectively defined event and alert-burden endpoint. No winner is established for clinical use.

Motion conditioning did not consistently improve validation reconstruction across three paired seeds. Two physiology-only runs had lower MAE, but the ablation is small and affected by the replay-gate amendment. It neither establishes that motion is harmful nor tests whether motion may help under another cohort or detection endpoint.

Diffusion inference is costly relative to the five-second cadence on CPU and substantially more resource intensive than statistical alternatives. The T4 benchmark suggests faster inference in that environment but not production readiness, device equivalence, or a reliable latency distribution. Eight measurements and eight paired flags are insufficient for hardware qualification.

Generalization remains unknown because cohorts are selected and small, cross-dataset participant overlap is unverified, raw datasets/upstream source are not archived here, and training replay is not fully reproducible. Future work should prioritize source provenance, a clean reproducibility package, a preregistered evaluation on untouched participants, device-specific performance, and clinically adjudicated endpoints only if the intended use warrants them.

## 6. Limitations and threats to validity

Data alignment and signal repair are incompletely verified. Synthetic perturbations are not clinical anomalies; source windows are not proven normal. Bootstrap clusters are few and selected; confidence intervals condition on one checkpoint and omit training variation. No multiplicity adjustment was applied. The motion ablation is exploratory and has a post-result continuation decision. Natural flags lack anomaly labels. CPU/GPU equivalence is not established. The seed-42 replay failed the original epoch-one tolerance, full computational reproduction and clean environment restoration were not completed, and clinical/production qualification remains open. Full limitations are in `../evidence/limitations.md`.

## 7. Ethical and privacy considerations

Wearable physiology is sensitive. Data access and retention should be minimized; the paper worktree contains only aggregate evidence and no participant identifiers. Before external release, verify dataset license/consent, model terms, and the risk of re-identification from any proposed granular results. The offline interface accepts engineered features but does not qualify hardware acquisition. The model is research-only and is not authorized for clinical or production decisions.

## 8. Conclusion and future work

Frozen results support a limited conclusion: fine-tuning improves Kumo relative to its pretrained checkpoint, while four statistical baselines outperform it on the preserved synthetic point-F1 comparisons and have far lower measured computation cost. Event-recall interpretation depends on the event definition, and natural protocol flag fractions have no clinical accuracy interpretation. Next priorities are to resolve data provenance and licensing, preserve a clean source/environment reconstruction, preregister fresh participant-independent evaluation, expand the paired-seed ablation, and define clinical outcomes before any clinical claim. Existing test partitions must remain untouched.

## 9. References

See `../references/references.bib`; only bibliographic items checked against source records are included. A broader literature review remains necessary.
