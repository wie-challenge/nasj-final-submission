#include "nasj_motion/reminder_interface.hpp"

namespace nasj::firmware {

ReminderHookDecision Phase6AReminderStub::on_activity_window(
    const ActivityWindowObservation& obs) noexcept {
    ++observations_count_;
    last_observation_ = obs;
    ReminderHookDecision decision{};
    decision.phase6b_active = false;
    decision.trigger_haptic_cue = false;
    decision.cue_duration_ms = 0;
    decision.status_note = "phase6a_stub_no_reminders";
    return decision;
}

void Phase6AReminderStub::on_sensor_fault(SensorHealth /*health*/, int64_t /*monotonic_ms*/) noexcept {
    ++fault_notifications_count_;
}

}  // namespace nasj::firmware
