# Figure plan and captions

All plot inputs are aggregate-only rows under `tables/verified_results/`; no
participant-level values are plotted. Source evidence paths and SHA-256 values
are in `evidence/evidence_ledger.csv`. SVGs in `generated/` are draft figures,
not inferential evidence.

| Figure | Status | Caption and intended interpretation | Source, units and limits |
|---|---|---|---|
| 1. Research architecture and data flow | Specification only | Archived engineered inputs pass through participant-aware preprocessing, 40-channel representation, masked reconstruction/baselines, scoring, frozen evaluation and provenance boundary. | Source code and manifests; 1 Hz and 100-row windows. Diagram must distinguish historical experiment from offline interface and clinical/production boundary. |
| 2. Kumo diffusion reconstruction | Specification only | Show the 90-second observed physiological history and motion context conditioning a 10-second masked HR/EDA target, with 3 samples/20 DPM steps and median reconstruction. | `kumo_masked_core.py`, `kumo_reconstruction_core.py`; 40 channels, 380 conditioned and 20 target cells. Do not imply full upstream internals unavailable in archive. |
| 3. Physiological input/conditioning mask | Specification only | Heatmap of four real feature rows and padded channels over 100 seconds; last 10 HR/EDA values masked, motion retained. | 1 Hz, seconds; manifest/mask code. Padding is zero/unobserved; visualization is schematic from contract, not participant data. |
| 4. Validation reconstruction MAE | Generated: `generated/figure4_validation_mae.svg` | Compare 6 frozen model/predictor MAEs; expose that persistence is lowest and fine-tuned Kumo improves only relative to pretrained Kumo. | Frozen aggregate validation table; participant-macro adapter-scaled MAE. Small validation set; not an anomaly metric. |
| 5. Internal/external point F1 | Generated: `generated/figure5_f1.svg` | Grouped point F1 bars show four baselines above fine-tuned Kumo in both cohorts and major fine-tuning improvement over pretrained. | F1, unitless; frozen comparison tables. Internal n=4 and external n=12 participant clusters; descriptive point estimates only. |
| 6. External paired F1 interval forest plot | Generated: `generated/figure6_paired_ci.svg` | Kumo-minus-comparator external paired participant bootstrap differences; intervals below zero for rolling median and EWMA, intervals spanning zero for persistence and linear trend. | F1 difference; 95% percentile intervals, 20,000 resamples. Exploratory, unadjusted, excludes training-seed variation. |
| 7. Natural protocol flag fractions | Generated: `generated/figure7_natural_flags.svg` | Participant-macro fine-tuned Kumo valid-window flag fraction with participant bootstrap interval across protocol categories. | Fraction (0–1); 30/31/34 valid participants. Not clinical FPR, sensitivity, specificity or accuracy. |
| 8. Motion-conditioning ablation | Generated: `generated/figure8_ablation.svg` | Paired seed validation MAE for two conditioning arms; direction varies by seed. | Scaled MAE; n=3 paired seeds. Exploratory, not a significance claim; replay gate issue disclosed. |
| 9. CPU/GPU latency | Generated: `generated/figure9_latency.svg` | Mean and p95 latency by fine-tuned Kumo hardware configuration with 5-second cadence reference. | Milliseconds/window; 8 measured windows/config and 2 warmups. Kaggle T4 is not production qualification; CPU exceeds the cadence. |

Figure 1–3 remain specifications because the archived evidence lacks a
verified full upstream diagram and participant-free acquisition schematic.
