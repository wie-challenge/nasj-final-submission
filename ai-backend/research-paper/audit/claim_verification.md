# Claim verification and publication controls

Use classifications in `evidence/evidence_ledger.csv`:

- **VERIFIED**: directly supported by frozen source/output and recorded hash.
- **DERIVED**: arithmetic directly derived from verified aggregates. No new
  anomaly score has been derived in this paper audit.
- **INTERPRETATION**: scientific reading of verified findings, limited to the
  sampled protocol and cohort.
- **UNVERIFIED**: provenance or method detail still needs independent evidence.
- **NOT ESTABLISHED**: the available evidence does not support the claim.

## Safe statements

- Fine-tuning lowered Kumo validation reconstruction MAE relative to its
  pretrained state, while persistence was lower still.
- Statistical predictors produced higher point F1 than fine-tuned Kumo in
  both frozen synthetic cohorts; paired external F1 intervals for rolling
  median and EWMA were below zero for Kumo-minus-comparator differences.
- The external matched-new event recall point estimate was lower for Kumo
  than for each statistical baseline.
- Participant-macro natural flag fractions were high and are descriptive
  only; protocol labels are not anomaly labels.
- Diffusion inference was substantially slower than the five-second cadence
  on measured CPUs; T4 results are limited to the benchmark environment.
- Static package integrity passed while original replay and full
  computational reproducibility did not.

## Prohibited by current evidence

No diagnosis, clinical accuracy, sensitivity, specificity, false-positive
rate, patient benefit, clinical anomaly label, generalization to independent
people, device equivalence, production readiness, or bitwise reproducibility
claim is supported. Do not treat artifact integrity as scientific validity.

## Open discrepancies to resolve before submission

1. The natural result has multiple valid summaries: participant-macro
   fractions in `natural_participant_macro.csv` and pooled window fractions in
   `natural_protocol_comparison.csv`. Report the correct denominator and CI.
2. The original primary-source dataset references in archived reports and
   current feature manifests differ; confirm source version, exact export,
   data license and whether public derived evidence may be redistributed.
3. Verify publication provenance for cited upstream model/training lineage.
4. Obtain a complete, frozen upstream source snapshot or a durable exact
   revision link and license review.
5. Clarify whether external data participants are independent of training
   identities.
6. Resolve the failed seed-42 epoch-one replay and disclose the post-result
   continuation decision; do not rerun on consumed partitions to repair the
   discrepancy.
