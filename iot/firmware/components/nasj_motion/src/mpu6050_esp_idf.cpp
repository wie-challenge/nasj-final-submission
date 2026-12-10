#ifdef ESP_PLATFORM

#include "nasj_motion/mpu6050.hpp"

#include "driver/i2c_master.h"
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace nasj::firmware {

class EspIdfMpu6050Transport final : public IMpu6050Transport {
public:
    ~EspIdfMpu6050Transport() override { deinit(); }

    bool init(const Mpu6050Config& cfg) override {
        deinit();
        cfg_ = cfg;

        i2c_master_bus_config_t bus_cfg{};
        bus_cfg.i2c_port = static_cast<i2c_port_num_t>(cfg.i2c_port);
        bus_cfg.sda_io_num = static_cast<gpio_num_t>(cfg.sda_gpio);
        bus_cfg.scl_io_num = static_cast<gpio_num_t>(cfg.scl_gpio);
        bus_cfg.clk_source = I2C_CLK_SRC_DEFAULT;
        bus_cfg.glitch_ignore_cnt = 7;
        bus_cfg.flags.enable_internal_pullup = true;

        if (i2c_new_master_bus(&bus_cfg, &bus_handle_) != ESP_OK) {
            bus_handle_ = nullptr;
            return false;
        }

        i2c_device_config_t dev_cfg{};
        dev_cfg.dev_addr_length = I2C_ADDR_BIT_LEN_7;
        dev_cfg.device_address = cfg.i2c_addr;
        dev_cfg.scl_speed_hz = cfg.i2c_freq_hz;

        if (i2c_master_bus_add_device(bus_handle_, &dev_cfg, &dev_handle_) != ESP_OK) {
            deinit();
            return false;
        }
        return true;
    }

    bool write_reg(uint8_t reg, uint8_t value) override {
        if (dev_handle_ == nullptr) return false;
        const uint8_t payload[2] = {reg, value};
        return i2c_master_transmit(dev_handle_, payload, sizeof(payload), 50) == ESP_OK;
    }

    bool read_regs(uint8_t start_reg, uint8_t* out, size_t len) override {
        if (dev_handle_ == nullptr || out == nullptr || len == 0) return false;
        return i2c_master_transmit_receive(dev_handle_, &start_reg, 1, out, len, 50) == ESP_OK;
    }

    bool reset_bus() override {
        if (bus_handle_ != nullptr) {
            (void)i2c_master_bus_reset(bus_handle_);
            vTaskDelay(pdMS_TO_TICKS(10));
            return true;
        }
        return init(cfg_);
    }

private:
    void deinit() noexcept {
        if (dev_handle_ != nullptr) {
            (void)i2c_master_bus_rm_device(dev_handle_);
            dev_handle_ = nullptr;
        }
        if (bus_handle_ != nullptr) {
            (void)i2c_del_master_bus(bus_handle_);
            bus_handle_ = nullptr;
        }
    }

    Mpu6050Config cfg_{};
    i2c_master_bus_handle_t bus_handle_ = nullptr;
    i2c_master_dev_handle_t dev_handle_ = nullptr;
};

IMpu6050Transport& get_esp_idf_mpu6050_transport() noexcept {
    static EspIdfMpu6050Transport instance;
    return instance;
}

}  // namespace nasj::firmware

#endif  // ESP_PLATFORM
