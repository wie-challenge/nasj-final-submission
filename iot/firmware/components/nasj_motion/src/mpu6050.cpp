#include "nasj_motion/mpu6050.hpp"
#include "activity_types.hpp"

#include <cmath>

namespace nasj::firmware {

namespace {
inline constexpr uint8_t kRegSmplrtDiv = 0x19;
inline constexpr uint8_t kRegConfig = 0x1A;
inline constexpr uint8_t kRegGyroConfig = 0x1B;
inline constexpr uint8_t kRegAccelConfig = 0x1C;
inline constexpr uint8_t kRegAccelXoutH = 0x3B;
inline constexpr uint8_t kRegPwrMgmt1 = 0x6B;
inline constexpr uint8_t kRegWhoAmI = 0x75;
inline constexpr uint8_t kExpectedWhoAmI = 0x68;
inline constexpr uint8_t kAltWhoAmI = 0x98;  // Some MPU6050/MPU6500 clones

inline int16_t be_i16(uint8_t hi, uint8_t lo) noexcept {
    return static_cast<int16_t>((static_cast<uint16_t>(hi) << 8) | static_cast<uint16_t>(lo));
}
}  // namespace

float accel_lsb_per_g(AccelRange range) noexcept {
    switch (range) {
        case AccelRange::G2:
            return 16384.0f;
        case AccelRange::G4:
            return 8192.0f;
        case AccelRange::G8:
            return 4096.0f;
        case AccelRange::G16:
        default:
            return 2048.0f;
    }
}

float gyro_lsb_per_dps(GyroRange range) noexcept {
    switch (range) {
        case GyroRange::Dps250:
            return 131.0f;
        case GyroRange::Dps500:
            return 65.5f;
        case GyroRange::Dps1000:
            return 32.8f;
        case GyroRange::Dps2000:
        default:
            return 16.4f;
    }
}

Mpu6050RawSample decode_mpu6050_burst(const std::array<uint8_t, 14>& bytes) noexcept {
    Mpu6050RawSample raw{};
    raw.accel_x = be_i16(bytes[0], bytes[1]);
    raw.accel_y = be_i16(bytes[2], bytes[3]);
    raw.accel_z = be_i16(bytes[4], bytes[5]);
    raw.temp_raw = be_i16(bytes[6], bytes[7]);
    raw.gyro_x = be_i16(bytes[8], bytes[9]);
    raw.gyro_y = be_i16(bytes[10], bytes[11]);
    raw.gyro_z = be_i16(bytes[12], bytes[13]);
    return raw;
}

MotionSample convert_mpu6050_raw(
    const Mpu6050RawSample& raw,
    const Mpu6050Config& cfg,
    int64_t monotonic_ms) noexcept {
    const float a_div = accel_lsb_per_g(cfg.accel_range);
    const float g_div = gyro_lsb_per_dps(cfg.gyro_range);

    MotionSample sample{};
    sample.accel_x_g = static_cast<float>(raw.accel_x) / a_div;
    sample.accel_y_g = static_cast<float>(raw.accel_y) / a_div;
    sample.accel_z_g = static_cast<float>(raw.accel_z) / a_div;
    sample.gyro_x_dps = static_cast<float>(raw.gyro_x) / g_div;
    sample.gyro_y_dps = static_cast<float>(raw.gyro_y) / g_div;
    sample.gyro_z_dps = static_cast<float>(raw.gyro_z) / g_div;
    sample.monotonic_ms = monotonic_ms;
    sample.valid = validate_motion_sample(sample);
    return sample;
}

bool validate_motion_sample(const MotionSample& sample) noexcept {
    const float vals[6] = {
        sample.accel_x_g,
        sample.accel_y_g,
        sample.accel_z_g,
        sample.gyro_x_dps,
        sample.gyro_y_dps,
        sample.gyro_z_dps,
    };
    for (float v : vals) {
        if (!std::isfinite(v)) {
            return false;
        }
    }
    for (int i = 0; i < 3; ++i) {
        if (std::fabs(vals[i]) > nasj::wellness::kMaxAbsAccelG) {
            return false;
        }
    }
    for (int i = 3; i < 6; ++i) {
        if (std::fabs(vals[i]) > nasj::wellness::kMaxAbsGyroDps) {
            return false;
        }
    }
    return true;
}

Mpu6050Driver::Mpu6050Driver(IMpu6050Transport& transport, const Mpu6050Config& cfg) noexcept
    : transport_(transport), cfg_(cfg) {}

bool Mpu6050Driver::configure_registers() noexcept {
    uint8_t who_am_i = 0;
    if (!transport_.read_regs(kRegWhoAmI, &who_am_i, 1)) {
        return false;
    }
    if (who_am_i != kExpectedWhoAmI && who_am_i != kAltWhoAmI) {
        return false;
    }
    // Wake up device (CLKSEL = 1, PLL with X axis gyroscope reference)
    if (!transport_.write_reg(kRegPwrMgmt1, 0x01)) {
        return false;
    }
    // DLPF_CFG = 3 (44 Hz accel / 42 Hz gyro bandwidth, 1 kHz internal rate)
    if (!transport_.write_reg(kRegConfig, 0x03)) {
        return false;
    }
    // SMPLRT_DIV = 49 -> 1000 / (1 + 49) = 20 Hz sample rate
    if (!transport_.write_reg(kRegSmplrtDiv, 49)) {
        return false;
    }
    // Gyro FSR bits [4:3]
    const uint8_t gyro_cfg = static_cast<uint8_t>(static_cast<uint8_t>(cfg_.gyro_range) << 3);
    if (!transport_.write_reg(kRegGyroConfig, gyro_cfg)) {
        return false;
    }
    // Accel FSR bits [4:3]
    const uint8_t accel_cfg = static_cast<uint8_t>(static_cast<uint8_t>(cfg_.accel_range) << 3);
    if (!transport_.write_reg(kRegAccelConfig, accel_cfg)) {
        return false;
    }
    return true;
}

bool Mpu6050Driver::initialize() noexcept {
    if (!transport_.init(cfg_)) {
        health_ = SensorHealth::Faulted;
        return false;
    }
    if (!configure_registers()) {
        health_ = SensorHealth::Faulted;
        return false;
    }
    consecutive_errors_ = 0;
    health_ = SensorHealth::Healthy;
    return true;
}

bool Mpu6050Driver::read_sample(MotionSample& out, int64_t monotonic_ms) noexcept {
    out = MotionSample{};
    out.monotonic_ms = monotonic_ms;
    out.valid = false;

    if (health_ == SensorHealth::Uninitialized || health_ == SensorHealth::Faulted) {
        return false;
    }

    std::array<uint8_t, 14> burst{};
    if (!transport_.read_regs(kRegAccelXoutH, burst.data(), burst.size())) {
        ++consecutive_errors_;
        ++total_errors_;
        health_ = (consecutive_errors_ >= cfg_.max_consecutive_errors)
                      ? SensorHealth::Faulted
                      : SensorHealth::Degraded;
        return false;
    }

    const Mpu6050RawSample raw = decode_mpu6050_burst(burst);
    const MotionSample converted = convert_mpu6050_raw(raw, cfg_, monotonic_ms);
    if (!converted.valid) {
        ++consecutive_errors_;
        ++total_errors_;
        health_ = (consecutive_errors_ >= cfg_.max_consecutive_errors)
                      ? SensorHealth::Faulted
                      : SensorHealth::Degraded;
        return false;
    }

    out = converted;
    consecutive_errors_ = 0;
    health_ = SensorHealth::Healthy;
    return true;
}

bool Mpu6050Driver::try_recover(int64_t monotonic_ms) noexcept {
    if (monotonic_ms - last_recovery_ms_ < static_cast<int64_t>(cfg_.recovery_backoff_ms)) {
        return false;
    }
    last_recovery_ms_ = monotonic_ms;
    ++recovery_attempts_;

    if (!transport_.reset_bus()) {
        health_ = SensorHealth::Faulted;
        return false;
    }
    if (!configure_registers()) {
        health_ = SensorHealth::Faulted;
        return false;
    }
    consecutive_errors_ = 0;
    health_ = SensorHealth::Healthy;
    return true;
}

}  // namespace nasj::firmware
