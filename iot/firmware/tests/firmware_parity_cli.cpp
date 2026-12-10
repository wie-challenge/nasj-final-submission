#include "activity_classifier.hpp"
#include "activity_features.hpp"
#include "activity_types.hpp"
#include "nasj_motion/motion_pipeline.hpp"
#include "nasj_motion/mpu6050.hpp"
#include "nasj_motion/sensor_replay.hpp"

#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace nasj::firmware;
using namespace nasj::wellness;

int main() {
    // Reads lines of: ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps[,monotonic_ms]
    // Runs them through MotionPipeline (40-sample window, 20-sample stride)
    // and emits JSON for each evaluated window (including 77 features + FP32 probs + class).
    std::vector<MotionSample> samples;
    std::string line;
    int64_t idx = 0;

    while (std::getline(std::cin, line)) {
        if (line.empty() || line[0] == '#') continue;
        std::stringstream ss(line);
        std::string item;
        std::vector<double> vals;
        while (std::getline(ss, item, ',')) {
            if (!item.empty()) vals.push_back(std::stod(item));
        }
        if (vals.size() < 6) continue;
        MotionSample s{};
        s.accel_x_g = static_cast<float>(vals[0]);
        s.accel_y_g = static_cast<float>(vals[1]);
        s.accel_z_g = static_cast<float>(vals[2]);
        s.gyro_x_dps = static_cast<float>(vals[3]);
        s.gyro_y_dps = static_cast<float>(vals[4]);
        s.gyro_z_dps = static_cast<float>(vals[5]);
        s.monotonic_ms = vals.size() >= 7 ? static_cast<int64_t>(vals[6]) : idx * 50;
        s.valid = true;
        samples.push_back(s);
        ++idx;
    }

    MotionPipeline pipeline;
    std::cout << "{\"windows\":[";
    bool first_win = true;

    for (const MotionSample& s : samples) {
        const PipelineStepResult step = pipeline.push_sample(s);
        if (!step.window_ready) continue;

        MotionWindow win{};
        (void)pipeline.export_window(win);
        const FeatureVector feats = extract_features(win);
        InferenceStages stages{};
        const InferenceResult res = classify_features_fp32(feats, &stages);

        if (!first_win) std::cout << ",";
        first_win = false;

        std::cout << "{\"window_start_ms\":" << step.window_start_ms
                  << ",\"window_end_ms\":" << step.window_end_ms
                  << ",\"predicted_class\":\"" << activity_class_name(res.predicted_class) << "\""
                  << ",\"valid\":" << (res.valid ? "true" : "false")
                  << ",\"features\":[";
        for (int i = 0; i < kNumFeatures; ++i) {
            if (i > 0) std::cout << ",";
            std::cout << std::setprecision(8) << feats.values[static_cast<size_t>(i)];
        }
        std::cout << "],\"probabilities\":[";
        for (int i = 0; i < kNumClasses; ++i) {
            if (i > 0) std::cout << ",";
            std::cout << std::setprecision(8) << res.probabilities[static_cast<size_t>(i)];
        }
        std::cout << "]}";
    }
    std::cout << "]}\n";
    return 0;
}
