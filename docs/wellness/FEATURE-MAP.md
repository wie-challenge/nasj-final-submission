# NASJ wellness feature identifiers

This map preserves the identifiers supplied by the NASJ wellness backlog. It is a traceability
index, not a release approval or a change to the wire contract.

| ID | Canonical scope | Current boundary |
| --- | --- | --- |
| W01 | TinyML activity recognition | Embedded integration and independent artisan evaluation are separate gates; inference remains disabled until approved. |
| W02 | Activity-aware reminders | Deterministic local reminder logic; does not require network access or active TinyML. |
| W03 | Kumo anomaly detection | IMU-only Phase 2 is exploratory research with negative operational qualification; no production worker or activation. |
| W04 | Daily and weekly wellness summaries | TypeScript owns operational summaries. |
| W05 | Sensor signal processing and quality | IMU acquisition and quality propagation; no inferred PPG, EDA or GSR. |
| W6 | Supporting physical provisioning, credential storage, persistent synchronization, networking and device management | Supporting engineering work; device collection and transport remain disabled until independently qualified and authorized. |
| W7 | Controlled production rollout | Uses the existing single Felcloud production environment and explicit release gates. |
| M01 | Dataset integrity | Preserve dataset lineage, immutable versions, manifests, licenses, participant splits and leakage controls. |
| M02 | Qualification bundle | Reproducible immutable artifact retention and hosted artifact-backed qualification. |
| M03 | MLflow | Private experiment tracking, artifact retention and backup/restore evidence. |
| M04 | Independent model qualification | Participant-separated, representative evaluation with frozen acceptance criteria. |
| M05 | Model lifecycle | Registration, approval/rejection, integrity, compatibility, activation, disable and rollback controls. |
| M06 | Monitoring | Bounded operational and synthetic metrics without sensitive identifiers or claims of live drift monitoring for inactive models. |

The W/M descriptions above retain the backlog's intended meanings. Detailed thresholds,
governance decisions and activation authorization remain owned by the corresponding feature
reviews.
