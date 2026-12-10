#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace nasj::firmware {

enum class AccelRange : uint8_t {
    G2 = 0,
    G4 = 1,
    G8 = 2,
    G16 = 3,
};

enum class GyroRange : uint8_t {
    Dps250 = 0,
    Dps500 = 1,
    Dps1000 = 2,
    Dps2000 = 3,
};

enum class SensorHealth : uint8_t {
    Uninitialized = 0,
    Healthy = 1,
    Degraded = 2,
    Faulted = 3,
};

struct Mpu6050Config {
    int i2c_port = 0;
    int sda_gpio = 8;
    int scl_gpio = 9;
    uint32_t i2c_freq_hz = 400000;
    uint8_t i2c_addr = 0x68;
    AccelRange accel_range = AccelRange::G4;
    GyroRange gyro_range = GyroRange::Dps500;
    uint8_t max_consecutive_errors = 3;
    uint32_t recovery_backoff_ms = 250;
};

struct Mpu6050RawSample {
    int16_t accel_x = 0;
    int16_t accel_y = 0;
    int16_t accel_z = 0;
    int16_t temp_raw = 0;
    int16_t gyro_x = 0;
    int16_t gyro_y = 0;
    int16_t gyro_z = 0;
};

struct MotionSample {
    float accel_x_g = 0.0f;
    float accel_y_g = 0.0f;
    float accel_z_g = 0.0f;
    float gyro_x_dps = 0.0f;
    float gyro_y_dps = 0.0f;
    float gyro_z_dps = 0.0f;
    int64_t monotonic_ms = 0;
    bool valid = false;
};

class IMpu6050Transport {
public:
    virtual ~IMpu6050Transport() = default;
    virtual bool init(const Mpu6050Config& cfg) = 0;
    virtual bool write_reg(uint8_t reg, uint8_t value) = 0;
    virtual bool read_regs(uint8_t start_reg, uint8_t* out, size_t len) = 0;
    virtual bool reset_bus() = 0;
};

float accel_lsb_per_g(AccelRange range) noexcept;
float gyro_lsb_per_dps(GyroRange range) noexcept;

Mpu6050RawSample decode_mpu6050_burst(const std::array<uint8_t, 14>& bytes) noexcept;
MotionSample convert_mpu6050_raw(
    const Mpu6050RawSample& raw,
    const Mpu6050Config& cfg,
    int64_t monotonic_ms) noexcept;
bool validate_motion_sample(const MotionSample& sample) noexcept;

class Mpu6050Driver {
public:
    Mpu6050Driver(IMpu6050Transport& transport, const Mpu6050Config& cfg) noexcept;

    bool initialize() noexcept;
    bool read_sample(MotionSample& out, int64_t monotonic_ms) noexcept;
    bool try_recover(int64_t monotonic_ms) noexcept;

    SensorHealth health() const noexcept { return health_; }
    uint32_t consecutive_errors() const noexcept { return consecutive_errors_; }
    uint32_t total_errors() const noexcept { return total_errors_; }
    uint32_t recovery_attempts() const noexcept { return recovery_attempts_; }
    const Mpu6050Config& config() const noexcept { return cfg_; }

private:
    bool configure_registers() noexcept;

    IMpu6050Transport& transport_;
    Mpu6050Config cfg_;
    SensorHealth health_ = SensorHealth::Uninitialized;
    uint32_t consecutive_errors_ = 0;
    uint32_t total_errors_ = 0;
    uint32_t recovery_attempts_ = 0;
    int64_t last_recovery_ms_ = -1000000;
};

}  // namespace nasj::firmware
