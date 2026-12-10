#include "activity_types.hpp"
#include "nasj_motion/motion_pipeline.hpp"
#include "nasj_motion/mpu6050.hpp"
#include "nasj_motion/reminder_interface.hpp"
#include "nasj_motion/sensor_replay.hpp"

#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace nasj::firmware {
IMpu6050Transport& get_esp_idf_mpu6050_transport() noexcept;
}

namespace {

const char* kTag = "nasj_p6a";

void motion_sampling_task(void* /*arg*/) {
    using namespace nasj::firmware;
    using namespace nasj::wellness;

    Phase6AReminderStub reminder_stub;

#ifdef CONFIG_NASJ_REPLAY_MODE
    ESP_LOGI(kTag, "Starting deterministic sensor replay (60 samples @ 20 Hz, 40/20 stride)");
    const auto seq = build_builtin_demo_replay_sequence();
    const ReplayOutput replay = run_deterministic_sample_replay(seq, &reminder_stub);
    ESP_LOGI(
        kTag,
        "Replay complete: samples=%llu windows=%llu resets=%llu",
        static_cast<unsigned long long>(replay.total_samples_fed),
        static_cast<unsigned long long>(replay.windows_evaluated),
        static_cast<unsigned long long>(replay.discontinuity_resets));
    for (const auto& obs : replay.observations) {
        ESP_LOGI(
            kTag,
            "Window #%llu [%lld..%lld ms] class=%s valid=%d",
            static_cast<unsigned long long>(obs.window_index),
            static_cast<long long>(obs.window_start_ms),
            static_cast<long long>(obs.window_end_ms),
            activity_class_name(obs.inference.predicted_class),
            obs.inference.valid ? 1 : 0);
    }
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
#else
    Mpu6050Config cfg{};
    cfg.i2c_port = CONFIG_NASJ_MPU6050_I2C_PORT;
    cfg.sda_gpio = CONFIG_NASJ_MPU6050_SDA_GPIO;
    cfg.scl_gpio = CONFIG_NASJ_MPU6050_SCL_GPIO;
    cfg.i2c_freq_hz = static_cast<uint32_t>(CONFIG_NASJ_MPU6050_I2C_FREQ_HZ);
    cfg.i2c_addr = static_cast<uint8_t>(CONFIG_NASJ_MPU6050_I2C_ADDR);

    Mpu6050Driver sensor(get_esp_idf_mpu6050_transport(), cfg);
    MotionPipeline pipeline;

    if (!sensor.initialize()) {
        ESP_LOGW(
            kTag,
            "MPU6050 init failed (SDA=%d, SCL=%d, addr=0x%02X); entering recovery loop",
            cfg.sda_gpio,
            cfg.scl_gpio,
            cfg.i2c_addr);
    } else {
        ESP_LOGI(
            kTag,
            "MPU6050 initialized (SDA=%d, SCL=%d, addr=0x%02X, 20 Hz, 40/20 stride)",
            cfg.sda_gpio,
            cfg.scl_gpio,
            cfg.i2c_addr);
    }

    TickType_t last_wake = xTaskGetTickCount();
    const TickType_t period_ticks = pdMS_TO_TICKS(50);  // 20 Hz = 50 ms

    while (true) {
        const int64_t now_ms = esp_timer_get_time() / 1000;
        if (sensor.health() == SensorHealth::Faulted ||
            sensor.health() == SensorHealth::Uninitialized) {
            (void)sensor.try_recover(now_ms);
            vTaskDelayUntil(&last_wake, period_ticks);
            continue;
        }

        MotionSample sample{};
        if (!sensor.read_sample(sample, now_ms)) {
            if (sensor.health() == SensorHealth::Faulted) {
                reminder_stub.on_sensor_fault(sensor.health(), now_ms);
                pipeline.reset();
            }
            vTaskDelayUntil(&last_wake, period_ticks);
            continue;
        }

        const PipelineStepResult step = pipeline.push_sample(sample);
        if (step.window_ready) {
            ActivityWindowObservation obs{};
            obs.inference = step.inference;
            obs.sensor_health = sensor.health();
            obs.window_start_ms = step.window_start_ms;
            obs.window_end_ms = step.window_end_ms;
            obs.window_index = pipeline.windows_evaluated();
            (void)reminder_stub.on_activity_window(obs);

            ESP_LOGI(
                kTag,
                "Window #%llu class=%s valid=%d",
                static_cast<unsigned long long>(obs.window_index),
                activity_class_name(obs.inference.predicted_class),
                obs.inference.valid ? 1 : 0);
        }

        vTaskDelayUntil(&last_wake, period_ticks);
    }
#endif
}

}  // namespace

extern "C" void app_main(void) {
    ESP_LOGI(
        kTag,
        "NASJ Phase 6A Firmware boot (model=activity-mlp-compact-l2-v1 v0.2.0, telemetry=disabled)");
    xTaskCreate(
        motion_sampling_task,
        "nasj_motion_20hz",
        CONFIG_NASJ_MOTION_TASK_STACK_SIZE,
        nullptr,
        5,
        nullptr);
}
