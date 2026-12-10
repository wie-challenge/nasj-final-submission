# Activity classifier qualification policy proposal

**Status: proposed for owner review; not accepted and not an activation approval.** The canonical
machine policy remains `proposed` with null thresholds until an authorized owner accepts a complete
policy. Do not run a qualification verdict from this note.

## Candidate thresholds and definitions

| Criterion | Candidate threshold | Basis and qualification caveat |
|---|---:|---|
| Macro F1 | >= 0.65 | Carry forward the pre-frozen engineering floor in the v0.2.0 selection record. Four-class macro average; evaluate only on a newly collected, independent artisan cohort. |
| Balanced accuracy | >= 0.70 | Carry forward the pre-frozen engineering floor. Unweighted mean recall across all four labels. |
| Manual-work recall | >= 0.65 | Carry forward the pre-frozen engineering floor; labels remain WISDM-derived proxies until artisan activities are independently labeled. |
| Stationary recall | null | No approved criterion or independent artisan evidence. A stationary wrist is not confirmed rest. Owner and product safety review required. |
| Manual-work precision | null | No pre-agreed minimum or independent artisan evidence. Choose after calibration with artisan labels and a cost review of false activity accumulation. |
| Worst-participant macro F1 | >= 0.45 | Carry forward the pre-frozen engineering floor; report participant-level minimum with participant-cluster confidence intervals. This is only a starting floor, not evidence of adequate equity. |
| False-low-motion rate | <= 0.25 | Carry forward the pre-frozen engineering ceiling. Define as manual-work windows mapped to stationary/low-motion divided by all eligible manual-work windows, including abstentions in the denominator. |
| Abstention rate | null | The no-rejection reference remains the deterministic fallback. A proposed ceiling needs calibration-set coverage and fallback analysis. |
| Selective accuracy | null | Must be paired with the accepted abstention ceiling and computed only on non-abstained windows; no confidence threshold is currently authorized. |
| Temporal flip rate | null | Define as adjacent one-second prediction changes divided by within-session adjacent pairs; never join separate sessions. A target requires a wearer-impact review and artisan calibration data. |
| ESP32-S3 inference p99 | <= 1000 ms (provisional engineering cap) | One-second inference stride is the hard upper bound, measured on the target with feature extraction included. A safer production margin remains unestablished; physical measurements are required before acceptance. |
| ESP32-S3 max logit absolute difference | null | Existing `1e-5` is a portable probability-difference tolerance, not a logit-difference threshold. Define a numerically justified logit bound from the exact FP32 implementation and target arithmetic before evaluation. |

The numeric floors above are candidates copied from the existing pre-frozen engineering acceptance
record or from the one-second inference schedule. They are not selected from the consumed WISDM test
results. The WISDM v0.1.1 test split remains consumed and must not be used to tune or accept these
values. The current host validation/calibration evidence is not representative of Tunisian artisan
work or of the final ESP32-S3 board and cannot qualify the candidate.

## Required independent artisan evaluation

Before accessing any held-out data, an owner and an independent reviewer must freeze the complete
policy digest, inclusion rules, statistical analysis plan, uncertainty reporting, and the decision
rule for missing channels. Recruit a consented cohort across artisan activity types, work styles,
bracelet fit, handedness, and participant demographics. Record synchronized bracelet IMU and
independently annotated task/rest transitions; retain sensor quality and missingness labels. Split
by participant, not by window. Keep calibration participants disjoint from the final evaluation
participants, and seal final labels until the policy is frozen. Report per-participant and aggregate
metrics with cluster bootstrap intervals, transition and abstention metrics, and error examples.
Do not call a wrist-stationary interval confirmed rest without a separate validated signal.

## Remaining owner decisions

An owner must decide the six null thresholds (stationary recall, manual-work precision, abstention,
selective accuracy, temporal flip rate, and logit parity), whether the provisional inference limit is
suitable, the minimum independent cohort size and subgroup reporting, and whether this reminder-support
use is acceptable given the observed proxy limitations. The current proposal does not authorize data
collection, model approval, or firmware activation.
