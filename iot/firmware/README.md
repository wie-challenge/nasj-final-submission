# NASJ Wearable Firmware — Phase 6A (ESP32-S3 + TinyML)

Pinned ESP-IDF `v5.3.2` firmware for the NASJ wearable prototype integrating:

- **MPU6050 6-axis IMU driver** (`components/nasj_motion/src/mpu6050.cpp`, `mpu6050_esp_idf.cpp`) with configurable I2C pins (`CONFIG_NASJ_MPU6050_SDA_GPIO`, `CONFIG_NASJ_MPU6050_SCL_GPIO`, `CONFIG_NASJ_MPU6050_I2C_ADDR`), physical unit conversion (`g` and `dps`), bounds/finiteness validation, and fault/backoff recovery.
- **20 Hz motion sampling & fixed-size ring buffer** (`components/nasj_motion/src/motion_pipeline.cpp`): 40-sample window (2.0 s), 20-sample stride (1.0 s), monotonic clock and gap continuity guards, zero dynamic allocation on the inference path.
- **Frozen TinyML activity classifier** (`components/nasj_activity/CMakeLists.txt` wrapping `../embedded/`): `activity-mlp-compact-l2-v1` (`77 → 32 → 16 → 4` FP32, `3,092` parameters, `v0.2.0`).
- **Deterministic sensor replay** (`components/nasj_motion/src/sensor_replay.cpp`) for hardware-free verification and boot-time demo (`CONFIG_NASJ_REPLAY_MODE=y`).
- **Phase 6B reminder state machine boundary** (`components/nasj_motion/include/nasj_motion/reminder_interface.hpp`): stubbed in Phase 6A (`Phase6AReminderStub`); no physiological alerts, no Kumo, and no Wi-Fi/BLE telemetry upload (`CONFIG_ESP_WIFI_ENABLED=n`, `CONFIG_BT_ENABLED=n`).

## 1. Default ESP32-S3 Pinout (Configurable via `menuconfig` / `sdkconfig`)

| Signal | Default GPIO | Kconfig Symbol | Notes |
| --- | --- | --- | --- |
| I2C SDA | `GPIO 8` | `CONFIG_NASJ_MPU6050_SDA_GPIO` | Internal pull-up enabled; external 4.7 kOhm recommended |
| I2C SCL | `GPIO 9` | `CONFIG_NASJ_MPU6050_SCL_GPIO` | 400 kHz fast-mode I2C (`CONFIG_NASJ_MPU6050_I2C_FREQ_HZ`) |
| MPU6050 VCC / GND | `3.3V` / `GND` | — | Do not power MPU6050 from 5V on ESP32-S3 I2C pins |
| MPU6050 AD0 | `GND` (`0x68`) | `CONFIG_NASJ_MPU6050_I2C_ADDR` | Tie to `3.3V` if using `0x69` |

## 2. Host-Native Build, Unit Tests, and Sanitizers

```sh
cd iot/firmware
make all
make test
make sanitize
```

## 3. Reproducible ESP32-S3 Target Build (Pinned ESP-IDF `v5.3.2`)

Using the pinned Docker image `espressif/idf:v5.3.2` (mounting `iot/` so `../embedded` resolves inside the container):

```sh
docker run --rm -v "$(cd .. && pwd)":/project -w /project/firmware espressif/idf:v5.3.2 \
  bash -c "idf.py set-target esp32s3 && idf.py build && idf.py size"
```

To enable boot-time deterministic replay without a physical MPU6050:

```sh
docker run --rm -v "$(cd .. && pwd)":/project -w /project/firmware espressif/idf:v5.3.2 \
  bash -c "echo 'CONFIG_NASJ_REPLAY_MODE=y' >> sdkconfig && idf.py build"
```

## 4. Physical Hardware Bring-Up Procedure (When ESP32-S3 + MPU6050 Are Connected)

1. Wire ESP32-S3 `3.3V`, `GND`, `GPIO 8 (SDA)`, `GPIO 9 (SCL)` to the MPU6050 breakout (`AD0 -> GND` for `0x68`).
2. Connect the ESP32-S3 over USB-UART/USB-JTAG and verify `/dev/ttyACM0` or `/dev/ttyUSB0`.
3. Flash and monitor with pinned ESP-IDF `v5.3.2`:
   ```sh
   idf.py -p /dev/ttyACM0 flash monitor
   ```
4. Verify boot log shows `MPU6050 initialized (SDA=8, SCL=9, addr=0x68, 20 Hz, 40/20 stride)` and periodic `Window #N class=<label> valid=1` lines every 1.0 s (20 samples).
5. Disconnect `SDA` briefly to verify fault detection and automatic bus recovery once reconnected.
