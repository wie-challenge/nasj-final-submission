CXX ?= g++
EMBEDDED_DIR = ../embedded
INCLUDES = -Icomponents/nasj_motion/include -I$(EMBEDDED_DIR)/include -I$(EMBEDDED_DIR)/models
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -Werror $(INCLUDES)
SANFLAGS = -std=c++17 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer $(INCLUDES)
BUILD_DIR = build_host

MOTION_SRCS = \
	components/nasj_motion/src/mpu6050.cpp \
	components/nasj_motion/src/motion_pipeline.cpp \
	components/nasj_motion/src/sensor_replay.cpp \
	components/nasj_motion/src/reminder_interface.cpp

EMBEDDED_SRCS = \
	$(EMBEDDED_DIR)/src/activity_features.cpp \
	$(EMBEDDED_DIR)/src/activity_classifier.cpp

.PHONY: all test sanitize clean

all: $(BUILD_DIR)/test_firmware_host $(BUILD_DIR)/firmware_parity_cli

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/test_firmware_host: tests/test_firmware_host.cpp $(MOTION_SRCS) $(EMBEDDED_SRCS) | $(BUILD_DIR)
	$(CXX) $(CXXFLAGS) $^ -lm -o $@

$(BUILD_DIR)/firmware_parity_cli: tests/firmware_parity_cli.cpp $(MOTION_SRCS) $(EMBEDDED_SRCS) | $(BUILD_DIR)
	$(CXX) $(CXXFLAGS) $^ -lm -o $@

test: $(BUILD_DIR)/test_firmware_host
	./$(BUILD_DIR)/test_firmware_host

sanitize: | $(BUILD_DIR)
	$(CXX) $(SANFLAGS) tests/test_firmware_host.cpp $(MOTION_SRCS) $(EMBEDDED_SRCS) -lm -o $(BUILD_DIR)/test_firmware_host_san
	./$(BUILD_DIR)/test_firmware_host_san

clean:
	rm -rf $(BUILD_DIR)
