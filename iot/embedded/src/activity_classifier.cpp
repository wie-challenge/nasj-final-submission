#include "activity_classifier.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

#include "activity_features.hpp"
#include "model_fp32.hpp"
#include "model_int8.hpp"

namespace nasj::wellness {

namespace {

void stable_softmax(const std::array<float, kNumClasses>& logits,
                    std::array<float, kNumClasses>& probs) noexcept {
    float max_logit = logits[0];
    for (int i = 1; i < kNumClasses; ++i) {
        if (logits[i] > max_logit) {
            max_logit = logits[i];
        }
    }
    double sum_exp = 0.0;
    std::array<double, kNumClasses> exp_vals{};
    for (int i = 0; i < kNumClasses; ++i) {
        const double e = std::exp(static_cast<double>(logits[i] - max_logit));
        exp_vals[i] = e;
        sum_exp += e;
    }
    const double inv_sum = (sum_exp > 0.0) ? (1.0 / sum_exp) : 0.0;
    for (int i = 0; i < kNumClasses; ++i) {
        probs[i] = static_cast<float>(exp_vals[i] * inv_sum);
    }
}

ActivityClass argmax_class(const std::array<float, kNumClasses>& probs) noexcept {
    int best_idx = 0;
    float best_p = probs[0];
    for (int i = 1; i < kNumClasses; ++i) {
        if (probs[i] > best_p) {
            best_p = probs[i];
            best_idx = i;
        }
    }
    return static_cast<ActivityClass>(best_idx);
}

bool all_finite(const std::array<float, kNumFeatures>& x) noexcept {
    for (float v : x) {
        if (!std::isfinite(v)) {
            return false;
        }
    }
    return true;
}

int32_t clamp_int8(int32_t v) noexcept {
    if (v < -128) return -128;
    if (v > 127) return 127;
    return v;
}

}  // namespace

InferenceResult classify_features_fp32(
    const FeatureVector& features,
    InferenceStages* stages_out) noexcept {
    InferenceResult res;
    res.mode = RepresentationMode::Fp32;
    res.model_version = model_fp32::kParentVersion;

    if (!features.valid || features.error != ErrorCode::Ok) {
        res.valid = false;
        res.error = features.error;
        res.predicted_class = ActivityClass::Invalid;
        return res;
    }
    if (!all_finite(features.values)) {
        res.valid = false;
        res.error = ErrorCode::NonFiniteInput;
        res.predicted_class = ActivityClass::Invalid;
        return res;
    }

    std::array<float, kNumFeatures> x_std{};
    for (int i = 0; i < kNumFeatures; ++i) {
        x_std[i] = (features.values[i] - model_fp32::kScalerMean[i]) / model_fp32::kScalerScale[i];
    }

    std::array<float, model_fp32::kHidden1> h1{};
    for (int o = 0; o < model_fp32::kHidden1; ++o) {
        float acc = model_fp32::kB0[o];
        const int row_off = o * kNumFeatures;
        for (int i = 0; i < kNumFeatures; ++i) {
            acc += model_fp32::kW0[row_off + i] * x_std[i];
        }
        h1[o] = (acc > 0.0f) ? acc : 0.0f;
    }

    std::array<float, model_fp32::kHidden2> h2{};
    for (int o = 0; o < model_fp32::kHidden2; ++o) {
        float acc = model_fp32::kB1[o];
        const int row_off = o * model_fp32::kHidden1;
        for (int i = 0; i < model_fp32::kHidden1; ++i) {
            acc += model_fp32::kW1[row_off + i] * h1[i];
        }
        h2[o] = (acc > 0.0f) ? acc : 0.0f;
    }

    std::array<float, kNumClasses> logits{};
    for (int o = 0; o < kNumClasses; ++o) {
        float acc = model_fp32::kB2[o];
        const int row_off = o * model_fp32::kHidden2;
        for (int i = 0; i < model_fp32::kHidden2; ++i) {
            acc += model_fp32::kW2[row_off + i] * h2[i];
        }
        logits[o] = acc;
    }

    stable_softmax(logits, res.probabilities);
    res.predicted_class = argmax_class(res.probabilities);
    res.valid = true;
    res.error = ErrorCode::Ok;

    if (stages_out != nullptr) {
        stages_out->features = features.values;
        stages_out->standardized = x_std;
        stages_out->hidden1 = h1;
        stages_out->hidden2 = h2;
        stages_out->logits = logits;
        stages_out->probabilities = res.probabilities;
    }
    return res;
}

InferenceResult classify_features_int8_weight_only(const FeatureVector& features) noexcept {
    InferenceResult res;
    res.mode = RepresentationMode::Int8WeightOnly;
    res.model_version = model_fp32::kParentVersion;

    if (!features.valid || features.error != ErrorCode::Ok) {
        res.valid = false;
        res.error = features.error;
        res.predicted_class = ActivityClass::Invalid;
        return res;
    }
    if (!all_finite(features.values)) {
        res.valid = false;
        res.error = ErrorCode::NonFiniteInput;
        res.predicted_class = ActivityClass::Invalid;
        return res;
    }

    std::array<float, kNumFeatures> x_std{};
    for (int i = 0; i < kNumFeatures; ++i) {
        x_std[i] = (features.values[i] - model_fp32::kScalerMean[i]) / model_fp32::kScalerScale[i];
    }

    std::array<float, model_int8::kHidden1> h1{};
    for (int o = 0; o < model_int8::kHidden1; ++o) {
        float dot = 0.0f;
        const int row_off = o * kNumFeatures;
        for (int i = 0; i < kNumFeatures; ++i) {
            dot += static_cast<float>(model_int8::kW0[row_off + i]) * x_std[i];
        }
        const float acc = dot * model_int8::kW0Scales[o] + model_fp32::kB0[o];
        h1[o] = (acc > 0.0f) ? acc : 0.0f;
    }

    std::array<float, model_int8::kHidden2> h2{};
    for (int o = 0; o < model_int8::kHidden2; ++o) {
        float dot = 0.0f;
        const int row_off = o * model_int8::kHidden1;
        for (int i = 0; i < model_int8::kHidden1; ++i) {
            dot += static_cast<float>(model_int8::kW1[row_off + i]) * h1[i];
        }
        const float acc = dot * model_int8::kW1Scales[o] + model_fp32::kB1[o];
        h2[o] = (acc > 0.0f) ? acc : 0.0f;
    }

    std::array<float, kNumClasses> logits{};
    for (int o = 0; o < kNumClasses; ++o) {
        float dot = 0.0f;
        const int row_off = o * model_int8::kHidden2;
        for (int i = 0; i < model_int8::kHidden2; ++i) {
            dot += static_cast<float>(model_int8::kW2[row_off + i]) * h2[i];
        }
        logits[o] = dot * model_int8::kW2Scales[o] + model_fp32::kB2[o];
    }

    stable_softmax(logits, res.probabilities);
    res.predicted_class = argmax_class(res.probabilities);
    res.valid = true;
    res.error = ErrorCode::Ok;
    return res;
}

InferenceResult classify_features_int8_full(const FeatureVector& features) noexcept {
    InferenceResult res;
    res.mode = RepresentationMode::Int8FullInteger;
    res.model_version = model_fp32::kParentVersion;

    if (!features.valid || features.error != ErrorCode::Ok) {
        res.valid = false;
        res.error = features.error;
        res.predicted_class = ActivityClass::Invalid;
        return res;
    }
    if (!all_finite(features.values)) {
        res.valid = false;
        res.error = ErrorCode::NonFiniteInput;
        res.predicted_class = ActivityClass::Invalid;
        return res;
    }

    std::array<int32_t, kNumFeatures> q0{};
    for (int i = 0; i < kNumFeatures; ++i) {
        const float x_std =
            (features.values[i] - model_fp32::kScalerMean[i]) / model_fp32::kScalerScale[i];
        const int32_t qv = static_cast<int32_t>(std::llrint(
                               static_cast<double>(x_std) / model_int8::kActScales[0])) +
                           model_int8::kActZeroPoints[0];
        q0[i] = clamp_int8(qv) - model_int8::kActZeroPoints[0];
    }

    std::array<int32_t, model_int8::kHidden1> q1{};
    for (int o = 0; o < model_int8::kHidden1; ++o) {
        int32_t acc = model_int8::kB0Int32[o];
        const int row_off = o * kNumFeatures;
        for (int i = 0; i < kNumFeatures; ++i) {
            acc += q0[i] * static_cast<int32_t>(model_int8::kW0[row_off + i]);
        }
        const int32_t acc_relu = (acc > 0) ? acc : 0;
        const double mult = (static_cast<double>(model_int8::kActScales[0]) *
                             static_cast<double>(model_int8::kW0Scales[o])) /
                            static_cast<double>(model_int8::kActScales[1]);
        const int32_t rq =
            static_cast<int32_t>(std::llrint(static_cast<double>(acc_relu) * mult)) +
            model_int8::kActZeroPoints[1];
        q1[o] = clamp_int8(rq) - model_int8::kActZeroPoints[1];
    }

    std::array<int32_t, model_int8::kHidden2> q2{};
    for (int o = 0; o < model_int8::kHidden2; ++o) {
        int32_t acc = model_int8::kB1Int32[o];
        const int row_off = o * model_int8::kHidden1;
        for (int i = 0; i < model_int8::kHidden1; ++i) {
            acc += q1[i] * static_cast<int32_t>(model_int8::kW1[row_off + i]);
        }
        const int32_t acc_relu = (acc > 0) ? acc : 0;
        const double mult = (static_cast<double>(model_int8::kActScales[1]) *
                             static_cast<double>(model_int8::kW1Scales[o])) /
                            static_cast<double>(model_int8::kActScales[2]);
        const int32_t rq =
            static_cast<int32_t>(std::llrint(static_cast<double>(acc_relu) * mult)) +
            model_int8::kActZeroPoints[2];
        q2[o] = clamp_int8(rq) - model_int8::kActZeroPoints[2];
    }

    std::array<float, kNumClasses> logits{};
    for (int o = 0; o < kNumClasses; ++o) {
        int32_t acc = model_int8::kB2Int32[o];
        const int row_off = o * model_int8::kHidden2;
        for (int i = 0; i < model_int8::kHidden2; ++i) {
            acc += q2[i] * static_cast<int32_t>(model_int8::kW2[row_off + i]);
        }
        const double eff_scale = static_cast<double>(model_int8::kActScales[2]) *
                                 static_cast<double>(model_int8::kW2Scales[o]);
        logits[o] = static_cast<float>(static_cast<double>(acc) * eff_scale);
    }

    stable_softmax(logits, res.probabilities);
    res.predicted_class = argmax_class(res.probabilities);
    res.valid = true;
    res.error = ErrorCode::Ok;
    return res;
}

InferenceResult classify_window(const MotionWindow& window, RepresentationMode mode) noexcept {
    const FeatureVector feats = extract_features(window);
    switch (mode) {
        case RepresentationMode::Fp32:
            return classify_features_fp32(feats);
        case RepresentationMode::Int8WeightOnly:
            return classify_features_int8_weight_only(feats);
        case RepresentationMode::Int8FullInteger:
            return classify_features_int8_full(feats);
        default: {
            InferenceResult err;
            err.valid = false;
            err.error = ErrorCode::ModelMismatch;
            err.predicted_class = ActivityClass::Invalid;
            return err;
        }
    }
}

}  // namespace nasj::wellness
