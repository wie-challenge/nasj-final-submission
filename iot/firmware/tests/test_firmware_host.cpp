#include "activity_classifier.hpp"
#include "activity_features.hpp"
#include "activity_types.hpp"
#include "nasj_motion/motion_pipeline.hpp"
#include "nasj_motion/mpu6050.hpp"
#include "nasj_motion/reminder_interface.hpp"
#include "nasj_motion/sensor_replay.hpp"

#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <vector>

using namespace nasj::firmware;
using namespace nasj::wellness;

namespace {

class MockMpu6050Transport final : public IMpu6050Transport {
public:
    bool init_ok = true;
    uint8_t who_am_i = 0x68;
    bool fail_next_read = false;
    int fail_reads_remaining = 0;
    bool reset_ok = true;
    int reset_calls = 0;
    std::array<uint8_t, 14> next_burst{};

    void set_raw_burst(const Mpu6050RawSample& raw) {
        auto put_be16 = [&](int idx, int16_t v) {
            const uint16_t u = static_cast<uint16_t>(v);
            next_burst[static_cast<size_t>(idx)] = static_cast<uint8_t>((u >> 8) & 0xFF);
            next_burst[static_cast<size_t>(idx + 1)] = static_cast<uint8_t>(u & 0xFF);
        };
        put_be16(0, raw.accel_x);
        put_be16(2, raw.accel_y);
        put_be16(4, raw.accel_z);
        put_be16(6, raw.temp_raw);
        put_be16(8, raw.gyro_x);
        put_be16(10, raw.gyro_y);
        put_be16(12, raw.gyro_z);
    }

    bool init(const Mpu6050Config& /*cfg*/) override { return init_ok; }
    bool write_reg(uint8_t /*reg*/, uint8_t /*value*/) override { return true; }

    bool read_regs(uint8_t start_reg, uint8_t* out, size_t len) override {
        if (start_reg == 0x75 && len == 1) {
            *out = who_am_i;
            return true;
        }
        if (fail_next_read || fail_reads_remaining > 0) {
            fail_next_read = false;
            if (fail_reads_remaining > 0) --fail_reads_remaining;
            return false;
        }
        if (start_reg == 0x3B && len == 14) {
            std::memcpy(out, next_burst.data(), 14);
            return true;
        }
        return false;
    }

    bool reset_bus() override {
        ++reset_calls;
        return reset_ok;
    }
};

void test_mpu6050_unit_conversion_and_validation() {
    Mpu6050Config cfg{};
    cfg.accel_range = AccelRange::G4;    // 8192 LSB/g
    cfg.gyro_range = GyroRange::Dps500;  // 65.5 LSB/dps

    Mpu6050RawSample raw{};
    raw.accel_x = 4096;   // 0.5 g
    raw.accel_y = -2048;  // -0.25 g
    raw.accel_z = 8192;   // 1.0 g
    raw.gyro_x = 655;     // 10.0 dps
    raw.gyro_y = -1310;   // -20.0 dps
    raw.gyro_z = 0;

    const MotionSample s = convert_mpu6050_raw(raw, cfg, 1000);
    assert(s.valid);
    assert(std::fabs(s.accel_x_g - 0.5f) < 1e-5f);
    assert(std::fabs(s.accel_y_g - (-0.25f)) < 1e-5f);
    assert(std::fabs(s.accel_z_g - 1.0f) < 1e-5f);
    assert(std::fabs(s.gyro_x_dps - 10.0f) < 1e-4f);
    assert(std::fabs(s.gyro_y_dps - (-20.0f)) < 1e-4f);

    MotionSample bad = s;
    bad.accel_x_g = std::numeric_limits<float>::quiet_NaN();
    assert(!validate_motion_sample(bad));

    MotionSample oob = s;
    oob.gyro_z_dps = 2500.0f;
    assert(!validate_motion_sample(oob));
}

void test_mpu6050_failure_and_recovery() {
    MockMpu6050Transport transport;
    Mpu6050Config cfg{};
    cfg.max_consecutive_errors = 3;
    cfg.recovery_backoff_ms = 200;

    Mpu6050Driver driver(transport, cfg);
    assert(driver.initialize());
    assert(driver.health() == SensorHealth::Healthy);

    Mpu6050RawSample raw{};
    raw.accel_z = 8192;
    transport.set_raw_burst(raw);

    MotionSample sample{};
    assert(driver.read_sample(sample, 100));
    assert(sample.valid);

    // Inject 3 consecutive I2C read failures -> Faulted
    transport.fail_reads_remaining = 3;
    assert(!driver.read_sample(sample, 150));
    assert(driver.health() == SensorHealth::Degraded);
    assert(!driver.read_sample(sample, 200));
    assert(driver.health() == SensorHealth::Degraded);
    assert(!driver.read_sample(sample, 250));
    assert(driver.health() == SensorHealth::Faulted);
    assert(driver.consecutive_errors() == 3);

    // Backoff enforced
    assert(driver.try_recover(400));  // last_recovery_ms_ initially -1000000, so first recover succeeds
    assert(driver.health() == SensorHealth::Healthy);
    assert(driver.consecutive_errors() == 0);
    assert(transport.reset_calls == 1);

    // Immediate second recover within backoff returns false
    assert(!driver.try_recover(450));
    assert(driver.read_sample(sample, 500));
    assert(sample.valid);
}

void test_ring_buffer_40_20_stride_and_continuity_guards() {
    MotionPipeline pipeline(250);

    // 80 contiguous samples @ 20 Hz (50 ms period) -> windows at sample 40, 60, 80 (total 3 windows)
    std::vector<int> ready_indices;
    for (int i = 0; i < 80; ++i) {
        MotionSample s{};
        s.accel_x_g = 0.1f * static_cast<float>(i % 4);
        s.accel_y_g = -0.05f;
        s.accel_z_g = 1.0f;
        s.gyro_x_dps = 2.0f;
        s.gyro_y_dps = -1.5f;
        s.gyro_z_dps = 0.5f;
        s.monotonic_ms = static_cast<int64_t>(i) * 50;
        s.valid = true;

        const PipelineStepResult step = pipeline.push_sample(s);
        if (step.window_ready) {
            ready_indices.push_back(i + 1);
            assert(step.inference.valid);
            assert(step.inference.mode == RepresentationMode::Fp32);
            assert(step.inference.predicted_class != ActivityClass::Invalid);
            assert(step.window_end_ms - step.window_start_ms == 39 * 50);
        }
    }

    assert(ready_indices.size() == 3);
    assert(ready_indices[0] == 40);
    assert(ready_indices[1] == 60);
    assert(ready_indices[2] == 80);

    // Inject gap > 250 ms -> resets ring buffer without mixing pre/post gap samples
    MotionSample post_gap{};
    post_gap.accel_z_g = 1.0f;
    post_gap.monotonic_ms = 5000;
    post_gap.valid = true;
    const PipelineStepResult gap_step = pipeline.push_sample(post_gap);
    assert(gap_step.discontinuity_reset);
    assert(!gap_step.window_ready);
    assert(pipeline.buffered_count() == 1);
    assert(pipeline.discontinuity_resets() == 1);
}

void test_deterministic_replay_and_phase6b_stub() {
    const auto seq = build_builtin_demo_replay_sequence();
    assert(seq.size() == 60);

    Phase6AReminderStub stub1;
    Phase6AReminderStub stub2;
    const ReplayOutput r1 = run_deterministic_sample_replay(seq, &stub1);
    const ReplayOutput r2 = run_deterministic_sample_replay(seq, &stub2);

    assert(r1.total_samples_fed == 60);
    assert(r1.windows_evaluated == 2);  // at 40 and 60
    assert(r1.discontinuity_resets == 0);
    assert(stub1.observations_count() == 2);
    assert(r1.observations[0].inference.predicted_class == r2.observations[0].inference.predicted_class);
    assert(r1.observations[1].inference.predicted_class == r2.observations[1].inference.predicted_class);

    // Phase 6A stub never triggers haptic cues
    const ReminderHookDecision d = stub1.on_activity_window(r1.observations[0]);
    assert(!d.phase6b_active);
    assert(!d.trigger_haptic_cue);
}

}  // namespace

int main() {
    test_mpu6050_unit_conversion_and_validation();
    test_mpu6050_failure_and_recovery();
    test_ring_buffer_40_20_stride_and_continuity_guards();
    test_deterministic_replay_and_phase6b_stub();
    std::cout << "All Phase 6A host firmware tests passed." << std::endl;
    return 0;
}
