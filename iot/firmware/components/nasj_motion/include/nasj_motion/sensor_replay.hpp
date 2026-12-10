#pragma once

#include "nasj_motion/motion_pipeline.hpp"
#include "nasj_motion/mpu6050.hpp"
#include "nasj_motion/reminder_interface.hpp"

#include <cstddef>
#include <cstdint>
#include <vector>

namespace nasj::firmware {

struct ReplayOutput {
    uint64_t total_samples_fed = 0;
    uint64_t windows_evaluated = 0;
    uint64_t discontinuity_resets = 0;
    std::vector<ActivityWindowObservation> observations;
};

ReplayOutput run_deterministic_sample_replay(
    const std::vector<MotionSample>& samples,
    IReminderStateObserver* observer = nullptr,
    int64_t max_gap_ms = kPipelineDefaultMaxGapMs);

ReplayOutput run_deterministic_raw_replay(
    const std::vector<Mpu6050RawSample>& raw_samples,
    const Mpu6050Config& cfg,
    int64_t start_monotonic_ms = 0,
    int64_t sample_period_ms = 50,
    IReminderStateObserver* observer = nullptr);

// Built-in deterministic 3-second (60 samples @ 20 Hz) synthetic weaving-like sequence for target bring-up.
std::vector<MotionSample> build_builtin_demo_replay_sequence() noexcept;

}  // namespace nasj::firmware
