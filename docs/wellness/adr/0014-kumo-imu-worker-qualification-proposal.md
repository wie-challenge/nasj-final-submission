# ADR 0014: Kumo IMU-only research closure and conditional worker proposal

Status: proposed — review required. ADR 0012 remains authoritative until a reviewer accepts a superseding decision.

## Context

ADR 0012 records that the previously evaluated statistical detectors and Kumo configuration require an EDA channel unavailable on the current IMU-only bracelet, and that no model is approved for operational use. That observation describes the evaluated configuration. The pinned NVIDIA Kumo-Anomaly model card and SDK accept numeric multivariate inputs and do not establish EDA as a universal architecture requirement. Phase 4B's motion-energy plus EDA benchmark is preserved as historical evidence for that configuration; it is not evidence for an IMU-only configuration.

The Phase 2 research candidate derives versioned numeric features from the bracelet's six-axis accelerometer and gyroscope stream. The pinned checkpoint accepted the tested 12 numeric features with `target_dim=40`; this establishes input compatibility for that tested configuration only. The experiment is retained as MLflow run `cc0a081e7ee64600a045fc9ff2920aec` in `nasj/wellness/kumo-imu-phase2`.

The exploratory synthetic comparison recorded point-level F1 of 0.047 for Kumo and 0.841 for rolling MAD, while event recall was 0/4 and 4/4 respectively. Those event results are distinct from point-level F1; neither establishes performance on independent artisan data. The evaluation sessions were separately seeded, not participant-disjoint. Kumo peak RSS was 893 MB against the proposed 512 MB budget. The causal wrapper passed its generic wrapper checks, but pinned-SDK causal integration remains unqualified. These results close Phase 2 with a negative operational qualification; they do not justify further threshold tuning, fine-tuning, worker deployment, telemetry activation, or production use.

## Proposed decision

1. Preserve TypeScript ownership of operational daily and weekly summaries.
2. Keep model training, offline evaluation, and release verification in the Python research environment.
3. Keep the disabled worker prototype isolated to research. No production queue, systemd service, or infrastructure is justified. If a worker is proposed again, require independent evaluation, verified model release, physical device compatibility, approved collection/consent/retention, measured production resource fit, operational safety controls, and explicit activation authorization.
4. Do not provision production queues, systemd services, or infrastructure until all activation criteria are met.
5. Keep feature telemetry proposal-only. Physical collection requires a separately approved contract, explicit capability and consent gates, and approved retention. No raw IMU collection is activated here.
6. Preserve rolling MAD only as a lightweight candidate for future independent evaluation. Do not activate it from synthetic results alone. The product does not require an operational anomaly detector for offline reminders or TypeScript-owned summaries.

## Consequences

Input compatibility alone cannot change model qualification. Synthetic injections and WISDM activity labels cannot serve as representative anomaly evidence. The original PPG-DaLiA EDA experiment remains reproducible and retains its previous research-only status. ADR 0012 must not be marked accepted or superseded by implementation alone.
