// Needle model: docs/gauge_model.md sections 1 and 2.
// Must match pc/gauge_model.py; verified against tests/vectors/needle_*.json
// by tools/run_native_tests.py. Portable C++17, no Arduino headers.
#ifndef GAUGE_CORE_NEEDLE_MODEL_H
#define GAUGE_CORE_NEEDLE_MODEL_H

#include <stdint.h>

namespace gauge_core {

// Spec section 1: clamp to the dial range, map linearly onto 0..sweep_deg
// (degrees clockwise from the zero stop).
float value_to_angle(float value, float min_value, float max_value, float sweep_deg);

// Spec section 1b: degrees to subtract from the target when value > max_value,
// amplitude * (1 - cos(2 pi hz t)) / 2; otherwise 0. t_s in double so the phase
// stays exact on a long-running clock.
float peg_wiggle_deg(float value, float max_value, double t_s, float amplitude_deg, float hz);

// Convenience wrappers using firmware/include/gauge_config.h.
float speedo_angle(float mph);
float tach_angle(float rpm);
// value_to_angle minus the peg wiggle, with the configured dial and wiggle.
float speedo_target(float mph, double t_s);
float tach_target(float display_rpm, double t_s);
float tach_scale_factor(double max_rpm);
float display_tach_rpm(float rpm, double max_rpm);

struct NeedleParams {
    float lag_tau_s;
    float max_slew_deg_per_s;
    float max_step_rate_hz;
    float total_travel_deg;
    int32_t total_steps;

    // Reads gauge_config.h (generated from config/gauge.json).
    static NeedleParams from_config();

    // min(max_slew, max_step_rate * travel / steps), degrees per second.
    float max_rate_deg_per_s() const;
};

// Spec section 2: first-order lag toward the target, then a slew / step-rate clamp.
class NeedleModel {
public:
    explicit NeedleModel(const NeedleParams& params);

    // Advance by dt_s seconds toward target_deg; returns the new angle (degrees).
    float step(float target_deg, float dt_s);
    float angle() const { return angle_; }
    void reset(float angle_deg = 0);

    // Motor step target: round(angle * total_steps / total_travel_deg).
    int32_t target_steps() const;

    const NeedleParams& params() const { return params_; }

private:
    NeedleParams params_;
    float angle_;
};

}  // namespace gauge_core

#ifndef GAUGE_CORE_NO_GLOBAL_NAMES
using gauge_core::value_to_angle;
using gauge_core::NeedleParams;
using gauge_core::NeedleModel;
#endif

#endif  // GAUGE_CORE_NEEDLE_MODEL_H
