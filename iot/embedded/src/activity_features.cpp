#include "activity_features.hpp"

#include <algorithm>
#include <array>
#include <cmath>

namespace nasj::wellness {

namespace {

double linear_percentile_40(const std::array<double, kWindowLength>& sorted, double q) noexcept {
    // Matches numpy.percentile(..., method="linear") on N=40: idx = q/100 * 39.
    const double pos = (q / 100.0) * static_cast<double>(kWindowLength - 1);
    const int lo = static_cast<int>(pos);
    const int hi = (lo + 1 < kWindowLength) ? (lo + 1) : lo;
    const double frac = pos - static_cast<double>(lo);
    return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
}

}  // namespace

ErrorCode validate_motion_window(const MotionWindow& window) noexcept {
    if (!window.sensor_valid) {
        return ErrorCode::SensorInvalidFlag;
    }
    if (!std::isfinite(window.sampling_frequency_hz) || window.sampling_frequency_hz <= 0.0f) {
        return ErrorCode::InvalidSamplingRate;
    }
    for (int i = 0; i < kWindowLength; ++i) {
        const int base = i * kNumChannels;
        for (int c = 0; c < 3; ++c) {
            const float ax = window.samples[base + c];
            if (!std::isfinite(ax)) {
                return ErrorCode::NonFiniteInput;
            }
            if (std::fabs(ax) > kMaxAbsAccelG) {
                return ErrorCode::OutOfBoundsAccel;
            }
        }
        for (int c = 3; c < 6; ++c) {
            const float gx = window.samples[base + c];
            if (!std::isfinite(gx)) {
                return ErrorCode::NonFiniteInput;
            }
            if (std::fabs(gx) > kMaxAbsGyroDps) {
                return ErrorCode::OutOfBoundsGyro;
            }
        }
    }
    return ErrorCode::Ok;
}

FeatureVector extract_features(const MotionWindow& window) noexcept {
    FeatureVector out;
    const ErrorCode err = validate_motion_window(window);
    if (err != ErrorCode::Ok) {
        out.valid = false;
        out.error = err;
        return out;
    }

    int feat_idx = 0;
    std::array<double, kNumChannels> channel_means{};
    std::array<double, kWindowLength> buf{};

    // 1. Per-axis statistical features (6 channels * 9 stats = 54)
    for (int c = 0; c < kNumChannels; ++c) {
        double sum = 0.0;
        double sum_sq = 0.0;
        double min_v = static_cast<double>(window.samples[c]);
        double max_v = min_v;
        for (int t = 0; t < kWindowLength; ++t) {
            const double v = static_cast<double>(window.samples[t * kNumChannels + c]);
            buf[t] = v;
            sum += v;
            sum_sq += v * v;
            if (v < min_v) min_v = v;
            if (v > max_v) max_v = v;
        }
        const double inv_n = 1.0 / static_cast<double>(kWindowLength);
        const double mean = sum * inv_n;
        channel_means[c] = mean;

        double var_sum = 0.0;
        double mad_sum = 0.0;
        for (int t = 0; t < kWindowLength; ++t) {
            const double d = buf[t] - mean;
            var_sum += d * d;
            mad_sum += std::fabs(d);
        }
        // Population std (ddof=0) and mean absolute deviation from mean (matches features.py)
        const double std_v = std::sqrt(var_sum * inv_n);
        const double rms_v = std::sqrt(sum_sq * inv_n);
        const double range_v = max_v - min_v;
        const double mad_v = mad_sum * inv_n;

        std::sort(buf.begin(), buf.end());
        const double median_v = 0.5 * (buf[19] + buf[20]);
        const double q75 = linear_percentile_40(buf, 75.0);
        const double q25 = linear_percentile_40(buf, 25.0);
        const double iqr_v = q75 - q25;

        out.values[feat_idx++] = static_cast<float>(mean);
        out.values[feat_idx++] = static_cast<float>(std_v);
        out.values[feat_idx++] = static_cast<float>(rms_v);
        out.values[feat_idx++] = static_cast<float>(min_v);
        out.values[feat_idx++] = static_cast<float>(max_v);
        out.values[feat_idx++] = static_cast<float>(range_v);
        out.values[feat_idx++] = static_cast<float>(median_v);
        out.values[feat_idx++] = static_cast<float>(iqr_v);
        out.values[feat_idx++] = static_cast<float>(mad_v);
    }

    // 2. Motion magnitude features (14)
    std::array<double, kWindowLength> accel_mag{};
    std::array<double, kWindowLength> gyro_mag{};
    double am_sum = 0.0, am_sq = 0.0;
    double am_min = 0.0, am_max = 0.0;
    double adev_sum = 0.0, adev_sq = 0.0, adev_max = 0.0;
    double gm_sum = 0.0, gm_sq = 0.0, gm_max = 0.0;
    int active_count = 0;

    for (int t = 0; t < kWindowLength; ++t) {
        const int base = t * kNumChannels;
        const double ax = static_cast<double>(window.samples[base + 0]);
        const double ay = static_cast<double>(window.samples[base + 1]);
        const double az = static_cast<double>(window.samples[base + 2]);
        const double gx = static_cast<double>(window.samples[base + 3]);
        const double gy = static_cast<double>(window.samples[base + 4]);
        const double gz = static_cast<double>(window.samples[base + 5]);

        const double am = std::sqrt(ax * ax + ay * ay + az * az);
        const double gm = std::sqrt(gx * gx + gy * gy + gz * gz);
        const double dev_signed = am - 1.0;
        const double dev = std::fabs(dev_signed);

        accel_mag[t] = am;
        gyro_mag[t] = gm;

        if (t == 0) {
            am_min = am;
            am_max = am;
            gm_max = gm;
            adev_max = dev;
        } else {
            if (am < am_min) am_min = am;
            if (am > am_max) am_max = am;
            if (gm > gm_max) gm_max = gm;
            if (dev > adev_max) adev_max = dev;
        }
        am_sum += am;
        am_sq += am * am;
        adev_sum += dev;
        adev_sq += dev_signed * dev_signed;
        gm_sum += gm;
        gm_sq += gm * gm;
        if (dev >= static_cast<double>(kMotionDeviationG)) {
            ++active_count;
        }
    }

    const double inv_n = 1.0 / static_cast<double>(kWindowLength);
    const double am_mean = am_sum * inv_n;
    const double gm_mean = gm_sum * inv_n;
    double am_var = 0.0, gm_var = 0.0;
    for (int t = 0; t < kWindowLength; ++t) {
        const double da = accel_mag[t] - am_mean;
        const double dg = gyro_mag[t] - gm_mean;
        am_var += da * da;
        gm_var += dg * dg;
    }

    std::array<double, kWindowLength> gm_sorted = gyro_mag;
    std::sort(gm_sorted.begin(), gm_sorted.end());
    const double gm_iqr = linear_percentile_40(gm_sorted, 75.0) - linear_percentile_40(gm_sorted, 25.0);

    out.values[feat_idx++] = static_cast<float>(am_mean);
    out.values[feat_idx++] = static_cast<float>(std::sqrt(am_var * inv_n));
    out.values[feat_idx++] = static_cast<float>(std::sqrt(am_sq * inv_n));
    out.values[feat_idx++] = static_cast<float>(am_min);
    out.values[feat_idx++] = static_cast<float>(am_max);
    out.values[feat_idx++] = static_cast<float>(adev_sum * inv_n);
    out.values[feat_idx++] = static_cast<float>(std::sqrt(adev_sq * inv_n));
    out.values[feat_idx++] = static_cast<float>(adev_max);
    out.values[feat_idx++] = static_cast<float>(adev_sq * inv_n);  // motion_energy
    out.values[feat_idx++] = static_cast<float>(gm_mean);
    out.values[feat_idx++] = static_cast<float>(std::sqrt(gm_var * inv_n));
    out.values[feat_idx++] = static_cast<float>(std::sqrt(gm_sq * inv_n));
    out.values[feat_idx++] = static_cast<float>(gm_max);
    out.values[feat_idx++] = static_cast<float>(gm_iqr);

    // 3. Temporal features (9)
    const double dt_s = 1.0 / static_cast<double>(window.sampling_frequency_hz);
    const double inv_dt = 1.0 / dt_s;
    double a_diff_abs = 0.0, g_diff_abs = 0.0;
    double a_jerk_sq = 0.0, g_jerk_sq = 0.0;
    int a_zc_count = 0, g_zc_count = 0;

    for (int t = 0; t < kWindowLength - 1; ++t) {
        const int b0 = t * kNumChannels;
        const int b1 = (t + 1) * kNumChannels;
        for (int c = 0; c < 3; ++c) {
            const double d = static_cast<double>(window.samples[b1 + c]) -
                             static_cast<double>(window.samples[b0 + c]);
            a_diff_abs += std::fabs(d);
            const double j = d * inv_dt;
            a_jerk_sq += j * j;

            const double c0 = static_cast<double>(window.samples[b0 + c]) - channel_means[c];
            const double c1 = static_cast<double>(window.samples[b1 + c]) - channel_means[c];
            if ((c0 * c1) < 0.0) {
                ++a_zc_count;
            }
        }
        for (int c = 3; c < 6; ++c) {
            const double d = static_cast<double>(window.samples[b1 + c]) -
                             static_cast<double>(window.samples[b0 + c]);
            g_diff_abs += std::fabs(d);
            const double j = d * inv_dt;
            g_jerk_sq += j * j;

            const double c0 = static_cast<double>(window.samples[b0 + c]) - channel_means[c];
            const double c1 = static_cast<double>(window.samples[b1 + c]) - channel_means[c];
            if ((c0 * c1) < 0.0) {
                ++g_zc_count;
            }
        }
    }

    double a_sma_sum = 0.0, g_sma_sum = 0.0;
    for (int t = 0; t < kWindowLength; ++t) {
        const int base = t * kNumChannels;
        a_sma_sum += std::fabs(static_cast<double>(window.samples[base + 0])) +
                     std::fabs(static_cast<double>(window.samples[base + 1])) +
                     std::fabs(static_cast<double>(window.samples[base + 2]));
        g_sma_sum += std::fabs(static_cast<double>(window.samples[base + 3])) +
                     std::fabs(static_cast<double>(window.samples[base + 4])) +
                     std::fabs(static_cast<double>(window.samples[base + 5]));
    }

    const double diff_denom = static_cast<double>((kWindowLength - 1) * 3);
    out.values[feat_idx++] = static_cast<float>(a_diff_abs / diff_denom);
    out.values[feat_idx++] = static_cast<float>(g_diff_abs / diff_denom);
    out.values[feat_idx++] = static_cast<float>(std::sqrt(a_jerk_sq / diff_denom));
    out.values[feat_idx++] = static_cast<float>(std::sqrt(g_jerk_sq / diff_denom));
    out.values[feat_idx++] = static_cast<float>(a_sma_sum * inv_n);
    out.values[feat_idx++] = static_cast<float>(g_sma_sum * inv_n);
    out.values[feat_idx++] = static_cast<float>(static_cast<double>(a_zc_count) / diff_denom);
    out.values[feat_idx++] = static_cast<float>(static_cast<double>(g_zc_count) / diff_denom);
    out.values[feat_idx++] = static_cast<float>(static_cast<double>(active_count) * inv_n);

    out.valid = true;
    out.error = ErrorCode::Ok;
    return out;
}

}  // namespace nasj::wellness
