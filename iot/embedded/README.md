# NASJ Wellness Activity Classifier — Portable C++17 Library

Hardware-independent C++17 inference library for the frozen `activity-mlp-compact-l2-v1` (`v0.2.0`) prototype model.

> **Qualification**: WISDM prototype research only (`development_only_unapproved`). Host x86_64 builds do not constitute ESP32-S3 hardware validation.

## Features

- Fixed `40 x 6` input (`20 Hz`, `accel_x/y/z_g`, `gyro_x/y/z_dps`).
- Zero dynamic heap allocation in the inference hot path (`std::array` only).
- All 77 features matching Python `feature_schema_version 1.0.0`.
- Supports FP32 (`RepresentationMode::Fp32`), INT8 weight-only (`Int8WeightOnly`), and INT8 full-integer (`Int8FullInteger`).
- Explicit invalid-input rejection (`NonFiniteInput`, `OutOfBoundsAccel`, `OutOfBoundsGyro`, `SensorInvalidFlag`, `InvalidSamplingRate`).

## Build & Test (Host)

```bash
make all
make test
make sanitize
./build/parity_bench_cli --bench
```
