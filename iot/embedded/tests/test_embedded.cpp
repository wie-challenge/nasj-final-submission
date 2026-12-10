#include "activity_classifier.hpp"
#include "activity_features.hpp"
#include "model_fp32.hpp"
#include "model_int8.hpp"

#include <cassert>
#include <cmath>
#include <iostream>
#include <limits>

using namespace nasj::wellness;

namespace {

MotionWindow make_constant_window(float ax, float ay, float az, float gx, float gy, float gz) {
    MotionWindow w;
    for (int t = 0; t < kWindowLength; ++t) {
        const int b = t * kNumChannels;
        w.samples[b + 0] = ax;
        w.samples[b + 1] = ay;
        w.samples[b + 2] = az;
        w.samples[b + 3] = gx;
        w.samples[b + 4] = gy;
        w.samples[b + 5] = gz;
    }
    return w;
}

void test_constant_gravity_and_zero_motion() {
    const MotionWindow w1 = make_constant_window(0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);
    const InferenceResult r1 = classify_window(w1, RepresentationMode::Fp32);
    assert(r1.valid);
    assert(r1.error == ErrorCode::Ok);
    assert(r1.predicted_class != ActivityClass::Invalid);
    float sum_p = 0.0f;
    for (float p : r1.probabilities) {
        assert(std::isfinite(p) && p >= 0.0f && p <= 1.0f);
        sum_p += p;
    }
    assert(std::fabs(sum_p - 1.0f) < 1e-5f);

    const MotionWindow w0 = make_constant_window(0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
    const InferenceResult r0 = classify_window(w0, RepresentationMode::Fp32);
    assert(r0.valid);
}

void test_periodic_and_orientation_change() {
    MotionWindow wp;
    for (int t = 0; t < kWindowLength; ++t) {
        const float phase = 6.2831853f * static_cast<float>(t) / 20.0f;
        const int b = t * kNumChannels;
        wp.samples[b + 0] = 0.3f * std::sin(phase);
        wp.samples[b + 1] = 0.2f * std::cos(phase);
        wp.samples[b + 2] = 1.0f + 0.15f * std::sin(2.0f * phase);
        wp.samples[b + 3] = 40.0f * std::sin(phase);
        wp.samples[b + 4] = 30.0f * std::cos(phase);
        wp.samples[b + 5] = 10.0f * std::sin(phase);
    }
    const InferenceResult r_fp32 = classify_window(wp, RepresentationMode::Fp32);
    const InferenceResult r_wo = classify_window(wp, RepresentationMode::Int8WeightOnly);
    const InferenceResult r_full = classify_window(wp, RepresentationMode::Int8FullInteger);
    assert(r_fp32.valid && r_wo.valid && r_full.valid);
    assert(r_fp32.predicted_class == r_wo.predicted_class);
}

void test_zero_variance_features_standardize_to_zero() {
    FeatureVector fv;
    fv.valid = true;
    fv.error = ErrorCode::Ok;
    for (int i = 0; i < kNumFeatures; ++i) {
        fv.values[i] = model_fp32::kScalerMean[i];
    }
    InferenceStages stages;
    const InferenceResult res = classify_features_fp32(fv, &stages);
    assert(res.valid);
    for (int i = 0; i < kNumFeatures; ++i) {
        assert(std::fabs(stages.standardized[i]) < 1e-6f);
    }
}

void test_invalid_inputs_rejected() {
    // Non-finite NaN
    MotionWindow w_nan = make_constant_window(0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);
    w_nan.samples[10] = std::numeric_limits<float>::quiet_NaN();
    const InferenceResult r_nan = classify_window(w_nan);
    assert(!r_nan.valid);
    assert(r_nan.predicted_class == ActivityClass::Invalid);
    assert(r_nan.error == ErrorCode::NonFiniteInput);

    // Out-of-bounds accel
    MotionWindow w_oob_a = make_constant_window(20.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);
    const InferenceResult r_oob_a = classify_window(w_oob_a);
    assert(!r_oob_a.valid);
    assert(r_oob_a.error == ErrorCode::OutOfBoundsAccel);

    // Out-of-bounds gyro
    MotionWindow w_oob_g = make_constant_window(0.0f, 0.0f, 1.0f, 2500.0f, 0.0f, 0.0f);
    const InferenceResult r_oob_g = classify_window(w_oob_g);
    assert(!r_oob_g.valid);
    assert(r_oob_g.error == ErrorCode::OutOfBoundsGyro);

    // Sensor invalid flag
    MotionWindow w_inv = make_constant_window(0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);
    w_inv.sensor_valid = false;
    const InferenceResult r_inv = classify_window(w_inv);
    assert(!r_inv.valid);
    assert(r_inv.error == ErrorCode::SensorInvalidFlag);

    // Invalid sampling rate
    MotionWindow w_sr = make_constant_window(0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);
    w_sr.sampling_frequency_hz = 0.0f;
    const InferenceResult r_sr = classify_window(w_sr);
    assert(!r_sr.valid);
    assert(r_sr.error == ErrorCode::InvalidSamplingRate);
}

void test_extreme_finite_bounds_accepted() {
    const MotionWindow w_ext = make_constant_window(15.5f, -15.5f, 15.5f, 1950.0f, -1950.0f, 1950.0f);
    const InferenceResult r1 = classify_window(w_ext, RepresentationMode::Fp32);
    const InferenceResult r2 = classify_window(w_ext, RepresentationMode::Int8FullInteger);
    assert(r1.valid && r2.valid);
}

}  // namespace

int main() {
    test_constant_gravity_and_zero_motion();
    test_periodic_and_orientation_change();
    test_zero_variance_features_standardize_to_zero();
    test_invalid_inputs_rejected();
    test_extreme_finite_bounds_accepted();
    std::cout << "All C++ embedded tests passed.\n";
    return 0;
}
