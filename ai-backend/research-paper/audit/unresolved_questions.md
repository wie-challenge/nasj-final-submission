# Unresolved questions and blockers

1. Which primary dataset export/version generated the training features? The
   manifest identity, source DOI and historical narrative need reconciliation.
2. Are the HR/EDA time alignment, EDA parsing/repair, and acceleration
   conversion rules correct for every participant and source export?
3. Are dataset and model redistribution rights compatible with publication,
   and can participant-derived aggregate/row-level files be shared?
4. Can the exact upstream source revision and dependency environment be
   restored from a clean environment? The current archive does not prove this.
5. What caused seed-42 epoch-one replay failure, and how should the
   post-failure continuation-gate amendment be handled in a preregistered
   replication?
6. Are the external participants independent from the training cohort? Cross
   dataset identity is not established.
7. Which natural flag summary is the intended primary estimand: pooled-window
   or participant-macro? This draft reports participant-macro with its
   participant-cluster interval.
8. What clinical endpoint and adjudication procedure would define a
   clinically meaningful anomaly? None is present in the current evidence.
9. What sample size and prospective protocol are required for independent
   validation and device-specific operating-point selection?
10. Does a lightweight baseline retain event performance on a fresh,
    independent cohort at an acceptable alert burden? Existing partitions are
    consumed, so this requires a newly collected or untouched cohort.
