CXX ?= g++
CXXFLAGS ?= -std=c++17 -O2 -Wall -Wextra -Werror -Iinclude -Imodels
SANFLAGS = -std=c++17 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer -Wall -Wextra -Werror -Iinclude -Imodels
BUILD_DIR = build

.PHONY: all test sanitize clean

all: $(BUILD_DIR)/libnasj_activity.a $(BUILD_DIR)/test_embedded $(BUILD_DIR)/parity_bench_cli

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/activity_features.o: src/activity_features.cpp include/*.hpp | $(BUILD_DIR)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD_DIR)/activity_classifier.o: src/activity_classifier.cpp include/*.hpp models/*.hpp | $(BUILD_DIR)
	$(CXX) $(CXXFLAGS) -c $< -o $@

$(BUILD_DIR)/libnasj_activity.a: $(BUILD_DIR)/activity_features.o $(BUILD_DIR)/activity_classifier.o
	ar rcs $@ $^

$(BUILD_DIR)/test_embedded: tests/test_embedded.cpp $(BUILD_DIR)/libnasj_activity.a
	$(CXX) $(CXXFLAGS) $< $(BUILD_DIR)/libnasj_activity.a -lm -o $@

$(BUILD_DIR)/parity_bench_cli: tests/parity_bench_cli.cpp $(BUILD_DIR)/libnasj_activity.a
	$(CXX) $(CXXFLAGS) $< $(BUILD_DIR)/libnasj_activity.a -lm -o $@

test: $(BUILD_DIR)/test_embedded
	./$(BUILD_DIR)/test_embedded

sanitize: | $(BUILD_DIR)
	$(CXX) $(SANFLAGS) src/activity_features.cpp src/activity_classifier.cpp tests/test_embedded.cpp -lm -o $(BUILD_DIR)/test_embedded_san
	./$(BUILD_DIR)/test_embedded_san

clean:
	rm -rf $(BUILD_DIR)
