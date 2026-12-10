#include "nasj_motion/motion_pipeline.hpp"
#include "activity_classifier.hpp"

namespace nasj::firmware {

MotionPipeline::MotionPipeline(int64_t max_gap_ms) noexcept
    : max_gap_ms_(max_gap_ms > 0 ? max_gap_ms : kPipelineDefaultMaxGapMs) {}

void MotionPipeline::reset() noexcept {
    head_ = 0;
    count_ = 0;
    since_last_inference_ = 0;
    has_last_sample_ = false;
    last_monotonic_ms_ = 0;
}

PipelineStepResult MotionPipeline::push_sample(const MotionSample& sample) noexcept {
    PipelineStepResult result{};

    if (!sample.valid || !validate_motion_sample(sample)) {
        if (count_ > 0 || has_last_sample_) {
            ++discontinuity_resets_;
            result.discontinuity_reset = true;
        }
        reset();
        return result;
    }

    if (has_last_sample_) {
        const int64_t dt = sample.monotonic_ms - last_monotonic_ms_;
        if (dt <= 0 || dt > max_gap_ms_) {
            ++discontinuity_resets_;
            result.discontinuity_reset = true;
            reset();
        }
    }

    ring_[static_cast<size_t>(head_)] = sample;
    head_ = (head_ + 1) % kPipelineWindowSamples;
    if (count_ < kPipelineWindowSamples) {
        ++count_;
    }
    ++since_last_inference_;
    ++total_samples_;
    last_monotonic_ms_ = sample.monotonic_ms;
    has_last_sample_ = true;

    const bool ready =
        (count_ == kPipelineWindowSamples) &&
        ((windows_evaluated_ == 0 && since_last_inference_ >= kPipelineWindowSamples) ||
         (windows_evaluated_ > 0 && since_last_inference_ >= kPipelineStrideSamples));

    if (!ready) {
        return result;
    }

    nasj::wellness::MotionWindow window{};
    if (!export_window(window)) {
        return result;
    }

    result.window_ready = true;
    const int32_t oldest_idx = (head_ - count_ + kPipelineWindowSamples) % kPipelineWindowSamples;
    result.window_start_ms = ring_[static_cast<size_t>(oldest_idx)].monotonic_ms;
    result.window_end_ms = sample.monotonic_ms;
    result.inference =
        nasj::wellness::classify_window(window, nasj::wellness::RepresentationMode::Fp32);

    since_last_inference_ = 0;
    ++windows_evaluated_;
    return result;
}

bool MotionPipeline::export_window(nasj::wellness::MotionWindow& out) const noexcept {
    if (count_ < kPipelineWindowSamples) {
        return false;
    }

    out.sampling_frequency_hz = kPipelineSampleHz;
    out.sensor_valid = true;

    const int32_t oldest_idx = (head_ - count_ + kPipelineWindowSamples) % kPipelineWindowSamples;
    for (int32_t i = 0; i < kPipelineWindowSamples; ++i) {
        const int32_t ring_idx = (oldest_idx + i) % kPipelineWindowSamples;
        const MotionSample& s = ring_[static_cast<size_t>(ring_idx)];
        if (!s.valid) {
            out.sensor_valid = false;
            return false;
        }
        const int32_t base = i * nasj::wellness::kNumChannels;
        out.samples[static_cast<size_t>(base + 0)] = s.accel_x_g;
        out.samples[static_cast<size_t>(base + 1)] = s.accel_y_g;
        out.samples[static_cast<size_t>(base + 2)] = s.accel_z_g;
        out.samples[static_cast<size_t>(base + 3)] = s.gyro_x_dps;
        out.samples[static_cast<size_t>(base + 4)] = s.gyro_y_dps;
        out.samples[static_cast<size_t>(base + 5)] = s.gyro_z_dps;
    }
    return true;
}

}  // namespace nasj::firmware
