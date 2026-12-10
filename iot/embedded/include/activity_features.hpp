#pragma once

#include "activity_types.hpp"

namespace nasj::wellness {

// Validate raw 40x6 motion window (finite values, sampling rate > 0, sensor_valid, physical bounds).
ErrorCode validate_motion_window(const MotionWindow& window) noexcept;

// Extract all 77 features matching Python feature_schema_version 1.0.0 without dynamic allocation.
FeatureVector extract_features(const MotionWindow& window) noexcept;

}  // namespace nasj::wellness
