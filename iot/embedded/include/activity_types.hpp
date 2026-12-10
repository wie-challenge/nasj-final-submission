#pragma once

#include <array>
#include <cstdint>

namespace nasj::wellness {

inline constexpr int32_t kWindowLength = 40;
inline constexpr int32_t kNumChannels = 6;
inline constexpr int32_t kNumFeatures = 77;
inline constexpr int32_t kNumClasses = 4;
inline constexpr float kDefaultSamplingHz = 20.0f;
inline constexpr float kMaxAbsAccelG = 16.0f;
inline constexpr float kMaxAbsGyroDps = 2000.0f;
inline constexpr float kMotionDeviationG = 0.1f;

// Matches serialized class_ordering in selected/v0.2.0:
// ["manual_work_proxy", "other", "stationary_proxy", "walking"]
enum class ActivityClass : uint8_t {
    ManualWorkProxy = 0,
    Other = 1,
    StationaryProxy = 2,
    Walking = 3,
    Invalid = 255,
};

enum class ErrorCode : uint8_t {
    Ok = 0,
    InvalidWindowDimensions = 1,
    NonFiniteInput = 2,
    OutOfBoundsAccel = 3,
    OutOfBoundsGyro = 4,
    InvalidSamplingRate = 5,
    SensorInvalidFlag = 6,
    NumericalOverflow = 7,
    ModelMismatch = 8,
};

enum class RepresentationMode : uint8_t {
    Fp32 = 0,
    Int8WeightOnly = 1,
    Int8FullInteger = 2,
};

// Channel order: [accel_x_g, accel_y_g, accel_z_g, gyro_x_dps, gyro_y_dps, gyro_z_dps]
struct MotionWindow {
    std::array<float, kWindowLength * kNumChannels> samples{};
    float sampling_frequency_hz = kDefaultSamplingHz;
    bool sensor_valid = true;
};

struct FeatureVector {
    std::array<float, kNumFeatures> values{};
    bool valid = false;
    ErrorCode error = ErrorCode::Ok;
};

struct InferenceStages {
    std::array<float, kNumFeatures> features{};
    std::array<float, kNumFeatures> standardized{};
    std::array<float, 32> hidden1{};
    std::array<float, 16> hidden2{};
    std::array<float, kNumClasses> logits{};
    std::array<float, kNumClasses> probabilities{};
};

struct InferenceResult {
    ActivityClass predicted_class = ActivityClass::Invalid;
    std::array<float, kNumClasses> probabilities{};
    bool valid = false;
    ErrorCode error = ErrorCode::Ok;
    RepresentationMode mode = RepresentationMode::Fp32;
    const char* model_version = "v0.2.0";
};

inline const char* activity_class_name(ActivityClass cls) noexcept {
    switch (cls) {
        case ActivityClass::ManualWorkProxy:
            return "manual_work_proxy";
        case ActivityClass::Other:
            return "other";
        case ActivityClass::StationaryProxy:
            return "stationary_proxy";
        case ActivityClass::Walking:
            return "walking";
        case ActivityClass::Invalid:
        default:
            return "invalid";
    }
}

}  // namespace nasj::wellness
