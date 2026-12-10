# NASJ Wellness AI — Phase 3F: Embedded Optimization, Quantization & Portable C++ Inference

> **Qualification Scope**: Qualified **at most for WISDM-based prototype research** (`development_only_unapproved`). Host x86_64 builds and benchmarks do **not** represent ESP32-S3 / MPU6050 hardware performance.

## 1. Embedded Architecture Decision

We evaluated four deployment approaches for the frozen `77 -> 32 -> 16 -> 4` MLP (`3,092` parameters):

1. **Portable C++17 FP32 inference (Selected)**: Zero external runtime dependencies, `12,368 B` weights/biases + `616 B` scaler, `0` dynamic heap allocations, `0.765 µs` median host inference (`2.365 µs` end-to-end), `1.84e-6` max probability diff vs Python, and simplest maintainability.
2. **Portable C++17 INT8 weight-only**: `3,040 B` INT8 weights + `208 B` FP32 scales, `98.91%` validation agreement, `0.0005` macro-F1 drop; slightly slower on host due to per-element int8->fp32 cast.
3. **Portable C++17 INT8 full-integer**: `int8` weights/activations + `int32` accumulators (`max_abs_acc = 2,495,723 << 2^31 - 1`), failed the `>= 98%` agreement target (`97.56%` on validation).
4. **TensorFlow Lite Micro / ESP-DL**: Unnecessary runtime/build complexity for a `3,092`-parameter dense MLP with no convolutions or recurrent layers.

## 2. Deterministic Export & Portable C++17 Library

- **Python Modules**: `quantization.py`, `embedded_export.py`, `embedded_evaluation.py`, `phase3f.py` under `ai-backend/src/nasj_ai/wellness/tinyml/`.
- **C++17 Library**: `iot/embedded/` (`activity_types.hpp`, `activity_features.hpp/.cpp`, `activity_classifier.hpp/.cpp`, `models/model_fp32.hpp`, `models/model_int8.hpp`, `CMakeLists.txt`, `Makefile`, `tests/`).
- **Features**: All 77 features from `feature_schema_version 1.0.0` (population `ddof=0` std, linear percentiles, mean-absolute-deviation from mean, jerk RMS, SMA, strict `< 0.0` ZCR, active fraction).
- **Safety**: Fixed `std::array` buffers, `0` heap allocations in hot path, explicit rejection for `NaN`/`Inf`, `|accel| > 16 g`, `|gyro| > 2000 dps`, invalid sampling rate, and `sensor_valid == false`.

## 3. Parity, Quantization & Benchmark Results

- **Python-to-C++ FP32 Parity (154 windows)**: `max_feature_abs_diff = 1.48e-4`, `max_probability_abs_diff = 1.84e-6`, `100%` prediction agreement (`0` disagreements).
- **Validation Comparison (25,576 windows)**:
  - `fp32_reference`: Macro F1 `0.748455`, Bal Acc `0.825524`, Manual-Work Rec `0.797655`.
  - `int8_weight_only`: Macro F1 `0.747942`, Bal Acc `0.827466`, Manual-Work Rec `0.791559`, Agreement `0.989130` (PASS).
  - `int8_full_integer`: Macro F1 `0.746526`, Bal Acc `0.827260`, Manual-Work Rec `0.793200`, Agreement `0.975602` (FAIL `< 0.98`).
- **Host Latency (x86_64 GCC 16.2.1 `-O2`)**: Features `1.522 µs` (p95 `1.642 µs`), FP32 infer `0.765 µs` (p95 `0.823 µs`), End-to-End FP32 `2.365 µs` (p95 `2.437 µs`).

## 4. Reproducible Commands

```bash
# In ai-backend/
uv run --extra wellness --extra mlops python -m nasj_ai.wellness.tinyml.phase3f verify-parent
uv run --extra wellness --extra mlops python -m nasj_ai.wellness.tinyml.phase3f run-all

# In iot/embedded/
make clean all test sanitize
./build/parity_bench_cli --bench
```
