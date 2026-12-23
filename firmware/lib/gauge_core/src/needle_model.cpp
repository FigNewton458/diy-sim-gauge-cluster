#include <gauge_core/needle_model.h>

#include <math.h>

#include "gauge_config.h"

namespace gauge_core {

float value_to_angle(float value, float min_value, float max_value, float sweep_deg) {
    float frac = (value - min_value) / (max_value - min_value);
    if (frac < 0.0f) frac = 0.0f;
    if (frac > 1.0f) frac = 1.0f;
    return frac * sweep_deg;
}

float peg_wiggle_deg(float value, float max_value, double t_s, float amplitude_deg, float hz) {
    if (!(value > max_value)) return 0.0f;
    const double kTwoPi = 6.283185307179586;
    return static_cast<float>(amplitude_deg * 0.5 * (1.0 - cos(kTwoPi * hz * t_s)));
}

float speedo_target(float mph, double t_s) {
    using namespace gauge_config;
    return speedo_angle(mph) - peg_wiggle_deg(mph, SPEEDO_MAX, t_s, PEG_WIGGLE_AMPLITUDE_DEG, PEG_WIGGLE_HZ);
}

float tach_target(float display_rpm, double t_s) {
    using namespace gauge_config;
    return tach_angle(display_rpm) - peg_wiggle_deg(display_rpm, TACH_MAX, t_s, PEG_WIGGLE_AMPLITUDE_DEG, PEG_WIGGLE_HZ);
}

float speedo_angle(float mph) {
    using namespace gauge_config;
    return value_to_angle(mph, SPEEDO_MIN, SPEEDO_MAX, SPEEDO_SWEEP_DEG);
}

float tach_angle(float rpm) {
    using namespace gauge_config;
    return value_to_angle(rpm, TACH_MIN, TACH_MAX, TACH_SWEEP_DEG);
}

float tach_scale_factor(double max_rpm) {
    using namespace gauge_config;
    return max_rpm > TACH_SCALE_THRESHOLD_RPM ? static_cast<float>(TACH_HIGH_RPM_FACTOR) : 1.0f;
}

float display_tach_rpm(float rpm, double max_rpm) {
    return rpm * tach_scale_factor(max_rpm);
}

NeedleParams NeedleParams::from_config() {
    using namespace gauge_config;
    NeedleParams p;
    p.lag_tau_s = NEEDLE_LAG_TAU_S;
    p.max_slew_deg_per_s = NEEDLE_MAX_SLEW_DEG_PER_S;
    p.max_step_rate_hz = NEEDLE_MAX_STEP_RATE_HZ;
    p.total_travel_deg = MOTOR_TOTAL_TRAVEL_DEG;
    p.total_steps = MOTOR_TOTAL_STEPS;
    return p;
}

float NeedleParams::max_rate_deg_per_s() const {
    const float step_limited = max_step_rate_hz * total_travel_deg / static_cast<float>(total_steps);
    return max_slew_deg_per_s < step_limited ? max_slew_deg_per_s : step_limited;
}

NeedleModel::NeedleModel(const NeedleParams& params) : params_(params), angle_(0.0f) {}

float NeedleModel::step(float target_deg, float dt_s) {
    const float alpha = params_.lag_tau_s <= 0.0f ? 1.0f : 1.0f - expf(-dt_s / params_.lag_tau_s);
    const float desired = angle_ + (target_deg - angle_) * alpha;
    const float max_move = params_.max_rate_deg_per_s() * dt_s;
    float delta = desired - angle_;
    if (delta > max_move) delta = max_move;
    if (delta < -max_move) delta = -max_move;
    angle_ = angle_ + delta;
    return angle_;
}

void NeedleModel::reset(float angle_deg) { angle_ = angle_deg; }

int32_t NeedleModel::target_steps() const {
    return static_cast<int32_t>(
        lroundf(angle_ * static_cast<float>(params_.total_steps) / params_.total_travel_deg));
}

}  // namespace gauge_core
