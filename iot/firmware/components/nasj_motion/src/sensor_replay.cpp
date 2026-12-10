#include "nasj_motion/sensor_replay.hpp"

#include <cmath>

namespace nasj::firmware {

ReplayOutput run_deterministic_sample_replay(
    const std::vector<MotionSample>& samples,
    IReminderStateObserver* observer,
    int64_t max_gap_ms) {
    MotionPipeline pipeline(max_gap_ms);
    ReplayOutput out{};

    for (const MotionSample& s : samples) {
        ++out.total_samples_fed;
        const PipelineStepResult step = pipeline.push_sample(s);
        if (!step.window_ready) {
            continue;
        }
        ActivityWindowObservation obs{};
        obs.inference = step.inference;
        obs.sensor_health = s.valid ? SensorHealth::Healthy : SensorHealth::Faulted;
        obs.window_start_ms = step.window_start_ms;
        obs.window_end_ms = step.window_end_ms;
        obs.window_index = pipeline.windows_evaluated();
        if (observer != nullptr) {
            (void)observer->on_activity_window(obs);
        }
        out.observations.push_back(obs);
    }

    out.windows_evaluated = pipeline.windows_evaluated();
    out.discontinuity_resets = pipeline.discontinuity_resets();
    return out;
}

ReplayOutput run_deterministic_raw_replay(
    const std::vector<Mpu6050RawSample>& raw_samples,
    const Mpu6050Config& cfg,
    int64_t start_monotonic_ms,
    int64_t sample_period_ms,
    IReminderStateObserver* observer) {
    std::vector<MotionSample> samples;
    samples.reserve(raw_samples.size());
    for (size_t i = 0; i < raw_samples.size(); ++i) {
        const int64_t ts = start_monotonic_ms + static_cast<int64_t>(i) * sample_period_ms;
        samples.push_back(convert_mpu6050_raw(raw_samples[i], cfg, ts));
    }
    return run_deterministic_sample_replay(samples, observer);
}

std::vector<MotionSample> build_builtin_demo_replay_sequence() noexcept {
    std::vector<MotionSample> seq;
    seq.reserve(60);
    for (int i = 0; i < 60; ++i) {
        const float phase = static_cast<float>(i) * 0.35f;
        MotionSample s{};
        s.accel_x_g = 0.25f * std::sin(phase);
        s.accel_y_g = 0.18f * std::cos(phase * 0.7f);
        s.accel_z_g = 0.96f + 0.08f * std::sin(phase * 1.3f);
        s.gyro_x_dps = 24.0f * std::cos(phase);
        s.gyro_y_dps = -15.0f * std::sin(phase * 0.5f);
        s.gyro_z_dps = 12.0f * std::sin(phase * 0.9f);
        s.monotonic_ms = static_cast<int64_t>(i) * 50;
        s.valid = true;
        seq.push_back(s);
    }
    return seq;
}

}  // namespace nasj::firmware
