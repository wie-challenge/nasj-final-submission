#pragma once

#include "activity_types.hpp"
#include "nasj_motion/mpu6050.hpp"

#include <cstdint>

namespace nasj::firmware {

// Phase 6B boundary: consumes TinyML activity windows + sensor health without
// exposing raw physiology, anomaly scores, or network telemetry.
struct ActivityWindowObservation {
    nasj::wellness::InferenceResult inference{};
    SensorHealth sensor_health = SensorHealth::Uninitialized;
    int64_t window_start_ms = 0;
    int64_t window_end_ms = 0;
    uint64_t window_index = 0;
};

struct ReminderHookDecision {
    bool phase6b_active = false;
    bool trigger_haptic_cue = false;
    uint32_t cue_duration_ms = 0;
    const char* status_note = "phase6a_stub_no_reminders";
};

class IReminderStateObserver {
public:
    virtual ~IReminderStateObserver() = default;
    virtual ReminderHookDecision on_activity_window(
        const ActivityWindowObservation& obs) noexcept = 0;
    virtual void on_sensor_fault(SensorHealth health, int64_t monotonic_ms) noexcept = 0;
};

// Default Phase 6A stub: records observations deterministically without triggering alerts.
class Phase6AReminderStub final : public IReminderStateObserver {
public:
    ReminderHookDecision on_activity_window(
        const ActivityWindowObservation& obs) noexcept override;
    void on_sensor_fault(SensorHealth health, int64_t monotonic_ms) noexcept override;

    uint64_t observations_count() const noexcept { return observations_count_; }
    uint64_t fault_notifications_count() const noexcept { return fault_notifications_count_; }
    ActivityWindowObservation last_observation() const noexcept { return last_observation_; }

private:
    uint64_t observations_count_ = 0;
    uint64_t fault_notifications_count_ = 0;
    ActivityWindowObservation last_observation_{};
};

}  // namespace nasj::firmware
