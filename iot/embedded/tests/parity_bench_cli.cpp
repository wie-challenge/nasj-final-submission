#include "activity_classifier.hpp"
#include "activity_features.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

using namespace nasj::wellness;

namespace {

void print_float_array(const char* key, const float* data, int len) {
    std::cout << "\"" << key << "\":[";
    for (int i = 0; i < len; ++i) {
        if (i > 0) std::cout << ",";
        std::cout << std::setprecision(8) << data[i];
    }
    std::cout << "]";
}

int run_benchmark(int warmup, int iters) {
    MotionWindow w;
    for (int t = 0; t < kWindowLength; ++t) {
        const int b = t * kNumChannels;
        w.samples[b + 0] = 0.1f * static_cast<float>(t % 5);
        w.samples[b + 1] = -0.05f * static_cast<float>(t % 3);
        w.samples[b + 2] = 1.0f;
        w.samples[b + 3] = 5.0f;
        w.samples[b + 4] = -3.0f;
        w.samples[b + 5] = 2.0f;
    }

    for (int i = 0; i < warmup; ++i) {
        volatile auto r = classify_window(w, RepresentationMode::Fp32);
        (void)r;
    }

    auto bench_fn = [&](auto fn) {
        std::vector<double> us;
        us.reserve(iters);
        for (int i = 0; i < iters; ++i) {
            const auto t0 = std::chrono::steady_clock::now();
            volatile auto r = fn();
            const auto t1 = std::chrono::steady_clock::now();
            (void)r;
            us.push_back(std::chrono::duration<double, std::micro>(t1 - t0).count());
        }
        std::sort(us.begin(), us.end());
        const double med = us[iters / 2];
        const double p95 = us[static_cast<size_t>(0.95 * iters)];
        return std::pair<double, double>{med, p95};
    };

    const auto feat_t = bench_fn([&]() { return extract_features(w); });
    const FeatureVector fv = extract_features(w);
    const auto fp32_inf = bench_fn([&]() { return classify_features_fp32(fv); });
    const auto wo_inf = bench_fn([&]() { return classify_features_int8_weight_only(fv); });
    const auto full_inf = bench_fn([&]() { return classify_features_int8_full(fv); });
    const auto e2e_fp32 = bench_fn([&]() { return classify_window(w, RepresentationMode::Fp32); });
    const auto e2e_wo =
        bench_fn([&]() { return classify_window(w, RepresentationMode::Int8WeightOnly); });
    const auto e2e_full =
        bench_fn([&]() { return classify_window(w, RepresentationMode::Int8FullInteger); });

    std::cout << std::fixed << std::setprecision(4) << "{"
              << "\"features_us\":{\"median\":" << feat_t.first << ",\"p95\":" << feat_t.second << "},"
              << "\"fp32_infer_us\":{\"median\":" << fp32_inf.first << ",\"p95\":" << fp32_inf.second << "},"
              << "\"int8_wo_infer_us\":{\"median\":" << wo_inf.first << ",\"p95\":" << wo_inf.second << "},"
              << "\"int8_full_infer_us\":{\"median\":" << full_inf.first << ",\"p95\":" << full_inf.second << "},"
              << "\"e2e_fp32_us\":{\"median\":" << e2e_fp32.first << ",\"p95\":" << e2e_fp32.second << "},"
              << "\"e2e_int8_wo_us\":{\"median\":" << e2e_wo.first << ",\"p95\":" << e2e_wo.second << "},"
              << "\"e2e_int8_full_us\":{\"median\":" << e2e_full.first << ",\"p95\":" << e2e_full.second << "}"
              << "}\n";
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc >= 2 && std::strcmp(argv[1], "--bench") == 0) {
        return run_benchmark(500, 5000);
    }

    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream iss(line);
        MotionWindow w;
        for (int i = 0; i < kWindowLength * kNumChannels; ++i) {
            iss >> w.samples[i];
        }
        const FeatureVector fv = extract_features(w);
        InferenceStages stages;
        const InferenceResult r_fp32 = classify_features_fp32(fv, &stages);
        const InferenceResult r_wo = classify_features_int8_weight_only(fv);
        const InferenceResult r_full = classify_features_int8_full(fv);

        std::cout << "{";
        print_float_array("features", stages.features.data(), kNumFeatures);
        std::cout << ",";
        print_float_array("standardized", stages.standardized.data(), kNumFeatures);
        std::cout << ",";
        print_float_array("hidden1", stages.hidden1.data(), 32);
        std::cout << ",";
        print_float_array("hidden2", stages.hidden2.data(), 16);
        std::cout << ",";
        print_float_array("logits", stages.logits.data(), kNumClasses);
        std::cout << ",";
        print_float_array("fp32_probs", r_fp32.probabilities.data(), kNumClasses);
        std::cout << ",\"fp32_class\":\"" << activity_class_name(r_fp32.predicted_class) << "\",";
        print_float_array("int8_wo_probs", r_wo.probabilities.data(), kNumClasses);
        std::cout << ",\"int8_wo_class\":\"" << activity_class_name(r_wo.predicted_class) << "\",";
        print_float_array("int8_full_probs", r_full.probabilities.data(), kNumClasses);
        std::cout << ",\"int8_full_class\":\"" << activity_class_name(r_full.predicted_class) << "\""
                  << "}\n";
    }
    return 0;
}
