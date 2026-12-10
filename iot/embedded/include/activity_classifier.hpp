#pragma once

#include "activity_types.hpp"

namespace nasj::wellness {

// Run end-to-end activity classification (feature extraction + standardization + MLP + softmax).
InferenceResult classify_window(
    const MotionWindow& window,
    RepresentationMode mode = RepresentationMode::Fp32) noexcept;

// Run FP32 inference from pre-extracted 77 features, optionally populating intermediate stages.
InferenceResult classify_features_fp32(
    const FeatureVector& features,
    InferenceStages* stages_out = nullptr) noexcept;

// Run INT8 weight-only inference from pre-extracted 77 features.
InferenceResult classify_features_int8_weight_only(const FeatureVector& features) noexcept;

// Run INT8 full-integer inference (int8 weights/acts, int32 acc, fp32 softmax) from 77 features.
InferenceResult classify_features_int8_full(const FeatureVector& features) noexcept;

}  // namespace nasj::wellness
