#pragma once

#include "activity_types.hpp"
#include "nasj_motion/mpu6050.hpp"

#include <array>
#include <cstdint>

namespace nasj::firmware {

inline constexpr int32_t kPipelineWindowSamples = nasj::wellness::kWindowLength;  // 40
inline constexpr int32_t kPipelineStrideSamples = 20;
inline constexpr float kPipelineSampleHz = nasj::wellness::kDefaultSamplingHz;  // 20.0 Hz
inline constexpr int64_t kPipelineDefaultMaxGapMs = 250;

struct PipelineStepResult {
    bool window_ready = false;
    bool discontinuity_reset = false;
    nasj::wellness::InferenceResult inference{};
    int64_t window_start_ms = 0;
    int64_t window_end_ms = 0;
};

class MotionPipeline {
public:
    explicit MotionPipeline(int64_t max_gap_ms = kPipelineDefaultMaxGapMs) noexcept;

    void reset() noexcept;

    // Push a single 20 Hz sample into the fixed-size ring buffer.
    // Triggers FP32 classification on the 40th contiguous sample and every 20 samples thereafter.
    PipelineStepResult push_sample(const MotionSample& sample) noexcept;

    // Extract the current 40x6 window in chronological order (oldest -> newest).
    bool export_window(nasj::wellness::MotionWindow& out) const noexcept;

    int32_t buffered_count() const noexcept { return count_; }
    uint64_t total_samples() const noexcept { return total_samples_; }
    uint64_t windows_evaluated() const noexcept { return windows_evaluated_; }
    uint64_t discontinuity_resets() const noexcept { return discontinuity_resets_; }

private:
    std::array<MotionSample, kPipelineWindowSamples> ring_{};
    int32_t head_ = 0;
    int32_t count_ = 0;
    int32_t since_last_inference_ = 0;
    bool has_last_sample_ = false;
    int64_t last_monotonic_ms_ = 0;
    int64_t max_gap_ms_ = kPipelineDefaultMaxGapMs;
    uint64_t total_samples_ = 0;
    uint64_t windows_evaluated_ = 0;
    uint64_t discontinuity_resets_ = 0;
};

}  // namespace nasj::firmware
