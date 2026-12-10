# Wellness architecture decision records

An ADR's status is authoritative. A proposed ADR is a review record, not an accepted decision.
The latest numbered record does not automatically supersede an earlier accepted decision.

| ADR | Subject | Status |
| --- | --- | --- |
| [0001](0001-contract-ownership.md) | Contract ownership | Accepted |
| [0002](0002-naming-conventions.md) | Wire naming | Accepted |
| [0003](0003-versioning-and-distribution.md) | Versioning and distribution | Accepted |
| [0004](0004-identity-and-trust.md) | Identity and trust boundaries | Accepted |
| [0005](0005-time-sequence-and-intervals.md) | Time, sequence and intervals | Accepted |
| [0006](0006-deduplication.md) | Deterministic deduplication | Accepted |
| [0007](0007-summary-metric-ownership.md) | Summary ownership | Accepted |
| [0008](0008-backward-compatibility.md) | Backward compatibility | Accepted |
| [0009](0009-drift-detection.md) | Contract drift detection | Accepted |
| [0010](0010-persistence-deferral.md) | Persistence and worker deferral | Accepted (W1 scope) |
| [0011](0011-iot-and-embedded-boundary.md) | IoT and embedded boundary | Accepted |
| [0012](0012-python-wellness-worker-activation-criteria.md) | Python wellness worker criteria | Proposed; reviewer acceptance required |
| [0013](0013-device-reminder-and-sensor-event-mapping.md) | Reminder and sensor-quality event mapping | Proposed; contract-owner acceptance required |
| [0014](0014-kumo-imu-worker-qualification-proposal.md) | Kumo IMU-only research closure and conditional worker proposal | Proposed; review required |

ADR 0014 resolves the prior filename collision without replacing ADR 0013. ADR 0012 remains
proposed and retains the principle that no Python wellness worker is justified until its
workload and activation gates are accepted. The current runtime topology is described in ADR
0012 and must not be inferred from proposals.
