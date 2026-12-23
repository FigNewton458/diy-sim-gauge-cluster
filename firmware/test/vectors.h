// Golden vectors from tests/vectors/*.json, converted to C++ data at build time by
// tools/run_native_tests.py (vectors_data.inc lives in the build dir, not the repo).
#ifndef TEST_VECTORS_H
#define TEST_VECTORS_H

struct NeedleStepVec {
    double value;
    double dt;  // valid only if has_dt; otherwise use the case dt
    bool has_dt;
    double t;  // 0 when the step has no "t"
    double target;
    double angle;
};

struct NeedleCaseVec {
    const char* file;
    const char* name;
    double min_value, max_value, sweep_deg;
    double lag_tau_s, max_slew_deg_per_s, max_step_rate_hz;
    double total_travel_deg;
    int total_steps;
    double wiggle_amplitude_deg, wiggle_hz;  // 0 when the case has no peg_wiggle block
    double dt;
    double initial_angle;
    int first_step, step_count;
};

struct LedStepVec {
    double t, rpm, max_rpm;
    bool signal;
    int hint;        // 1 up, -1 down, 0 none
    int led_offset;  // into kLedBytes; count * 3 bytes (r, g, b)
    bool is_boot;    // a boot step (spec 3i): boot_led_frame(boot_ms, case boot_anim_ms)
    long boot_ms;
};

struct LedCaseVec {
    const char* file;
    const char* name;
    double tach_min, tach_max;
    double zone_start_offset_rpm, shift_flash_pct, shift_flash_hz;
    int count, first_led_index, arc_led_count, base_brightness, lit_brightness;
    int yellow_led_count;
    long boot_anim_ms;  // 0 when the case has no boot block
    int first_step, step_count;
};

struct GearFlashStepVec {
    unsigned long t_ms;
    int gear;          // valid only if has_gear
    double speed_mph;  // valid only if has_gear
    bool has_gear;
    bool reset;
    bool active;
};

struct GearFlashCaseVec {
    const char* file;
    const char* name;
    unsigned long upshift_flash_ms, downshift_flash_ms;
    double shift_neutral_min_mph;
    unsigned long shift_neutral_max_ms;
    int first_step, step_count;
};

#include "vectors_data.inc"

#endif  // TEST_VECTORS_H
