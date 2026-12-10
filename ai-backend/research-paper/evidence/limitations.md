# Limitations and threats to validity

## Data and participants

- Development uses 29 participant IDs in the EmpaticaE4Stress feature manifest and a small participant-disjoint validation set. Exact export alignment is not independently verified.
- HR timing offset was observed for 12 participants and inferred for 17; EDA offset is inferred. EDA repair and acceleration conversion conventions require independent signal-level validation.
- Cross-dataset participant overlap is unknown. External analysis cannot be assumed participant-independent from training without identity verification.
- Dataset redistribution rights are unverified. This worktree contains aggregate results only.

## Synthetic perturbations and labels

- Scripted perturbations are not adjudicated clinical anomalies.
- Source reference segments are proxies, not verified normal physiology.
- A limited set of durations and amplitudes may favor tested perturbation shapes and frozen thresholds.
- Aerobic, anaerobic and stress labels are protocol context, not anomaly ground truth. Flag fractions are not accuracy, sensitivity, specificity or false-positive rate.

## Uncertainty and selection

- The internal bootstrap has four participant clusters; external synthetic bootstrap has twelve selected participants.
- Estimates condition on one frozen checkpoint and thresholds; training-seed uncertainty is omitted.
- Comparisons are exploratory and not multiplicity-adjusted; some intervals are degenerate at metric boundaries.
- Pooled-window and participant-macro natural flag fractions differ; the manuscript labels each denominator explicitly.
- Motion ablation has three paired seeds, and its continuation gate was amended after a replay failure was observed.

## Method and hardware

- Diffusion reconstruction has much higher latency and memory demand than simple predictors. CPU mean latency exceeds the five-second scoring cadence.
- Kaggle T4 measurements are not production qualification. Eight CPU/GPU paired windows do not establish flag equivalence.
- Original training replay failed at epoch one and root cause is unknown. Bitwise reproducibility is not established.
- Full end-to-end computational reproduction, clean environment restoration, and independent replication were not performed.

## Clinical and ethical scope

- No clinical endpoint, clinician adjudication, disease cohort, or prospective intended-use evaluation supports diagnostic claims.
- Physiological recordings are sensitive. Minimize access, keep the archive controlled, and publish aggregate results only unless licensing, consent and re-identification risks are separately reviewed.
- The offline interface accepts engineered values; it does not qualify sensor acquisition or a medical device. Research-only use is the present scope.
- Production activation and public model/data redistribution are not approved.
