// Replays every case in tests/vectors/*.json against gauge_core.
// Needles: within 0.01 degrees. LEDs and gear flash: exact.
#include <gauge_core/gear_flash.h>
#include <gauge_core/led_model.h>
#include <gauge_core/needle_model.h>
#include <stdio.h>

#include "tiny_test.h"
#include "vectors.h"

using namespace gauge_core;

TEST(needle_vectors) {
    CHECK(kNeedleCaseCount > 0);
    int replayed = 0;
    for (int c = 0; c < kNeedleCaseCount; ++c) {
        const NeedleCaseVec& cv = kNeedleCases[c];
        NeedleParams p;
        p.lag_tau_s = static_cast<float>(cv.lag_tau_s);
        p.max_slew_deg_per_s = static_cast<float>(cv.max_slew_deg_per_s);
        p.max_step_rate_hz = static_cast<float>(cv.max_step_rate_hz);
        p.total_travel_deg = static_cast<float>(cv.total_travel_deg);
        p.total_steps = cv.total_steps;
        NeedleModel needle(p);
        needle.reset(static_cast<float>(cv.initial_angle));
        int bad = 0;
        for (int i = 0; i < cv.step_count; ++i) {
            const NeedleStepVec& s = kNeedleSteps[cv.first_step + i];
            const float dt = static_cast<float>(s.has_dt ? s.dt : cv.dt);
            const float target =
                value_to_angle(static_cast<float>(s.value), static_cast<float>(cv.min_value),
                               static_cast<float>(cv.max_value), static_cast<float>(cv.sweep_deg)) -
                peg_wiggle_deg(static_cast<float>(s.value), static_cast<float>(cv.max_value), s.t,
                               static_cast<float>(cv.wiggle_amplitude_deg), static_cast<float>(cv.wiggle_hz));
            const float angle = needle.step(target, dt);
            const bool ok = fabs(target - s.target) <= 0.01 && fabs(angle - s.angle) <= 0.01;
            if (!CHECK(ok) && ++bad <= 3) {
                printf("         %s/%s step %d: target %.6f vs %.6f, angle %.6f vs %.6f\n", cv.file, cv.name, i,
                       target, s.target, angle, s.angle);
            }
            ++replayed;
        }
    }
    CHECK_EQ(replayed, kNeedleStepCount);
    printf("    replayed %d needle steps in %d cases\n", replayed, kNeedleCaseCount);
}

TEST(led_vectors) {
    CHECK(kLedCaseCount > 0);
    int replayed = 0;
    Rgb out[256];
    for (int c = 0; c < kLedCaseCount; ++c) {
        const LedCaseVec& cv = kLedCases[c];
        LedParams p;
        p.tach_min = cv.tach_min;
        p.tach_max = cv.tach_max;
        p.zone_start_offset_rpm = cv.zone_start_offset_rpm;
        p.shift_flash_pct = cv.shift_flash_pct;
        p.shift_flash_hz = cv.shift_flash_hz;
        p.count = cv.count;
        p.first_led_index = cv.first_led_index;
        p.arc_led_count = cv.arc_led_count;
        p.base_brightness = cv.base_brightness;
        p.lit_brightness = cv.lit_brightness;
        p.yellow_led_count = cv.yellow_led_count;
        if (!CHECK(cv.count > 0 && cv.count <= 256)) continue;
        int bad = 0;
        for (int i = 0; i < cv.step_count; ++i) {
            const LedStepVec& s = kLedSteps[cv.first_step + i];
            if (s.is_boot)
                gauge_core::boot_led_frame(static_cast<int32_t>(s.boot_ms), static_cast<int32_t>(cv.boot_anim_ms), p, out);
            else
                led_frame(s.rpm, s.max_rpm, s.signal, s.t, p, out, s.hint);
            const unsigned char* exp = kLedBytes + s.led_offset;
            bool ok = true;
            int first_bad = -1;
            for (int k = 0; k < cv.count; ++k) {
                if (out[k].r != exp[3 * k] || out[k].g != exp[3 * k + 1] || out[k].b != exp[3 * k + 2]) {
                    ok = false;
                    if (first_bad < 0) first_bad = k;
                }
            }
            if (!CHECK(ok) && ++bad <= 3) {
                const int k = first_bad;
                printf("         %s/%s step %d (rpm %.17g max %.17g t %.17g): led %d = (%d,%d,%d), expected (%d,%d,%d)\n",
                       cv.file, cv.name, i, s.rpm, s.max_rpm, s.t, k, out[k].r, out[k].g, out[k].b, exp[3 * k],
                       exp[3 * k + 1], exp[3 * k + 2]);
            }
            ++replayed;
        }
    }
    CHECK_EQ(replayed, kLedStepCount);
    printf("    replayed %d LED frames in %d cases\n", replayed, kLedCaseCount);
}

TEST(gear_flash_vectors) {
    CHECK(kGearFlashCaseCount > 0);
    int replayed = 0;
    for (int c = 0; c < kGearFlashCaseCount; ++c) {
        const GearFlashCaseVec& cv = kGearFlashCases[c];
        GearFlash gf(static_cast<uint32_t>(cv.upshift_flash_ms), static_cast<uint32_t>(cv.downshift_flash_ms),
                     cv.shift_neutral_min_mph, static_cast<uint32_t>(cv.shift_neutral_max_ms));
        int bad = 0;
        for (int i = 0; i < cv.step_count; ++i) {
            const GearFlashStepVec& s = kGearFlashSteps[cv.first_step + i];
            const uint32_t t = static_cast<uint32_t>(s.t_ms);
            if (s.reset) gf.reset();
            if (s.has_gear) gf.update(static_cast<int8_t>(s.gear), s.speed_mph, t);
            const bool got = gf.active(t);
            if (!CHECK(got == s.active) && ++bad <= 3) {
                printf("         %s/%s step %d (t_ms %lu gear %d speed %g%s): active %d, expected %d\n", cv.file,
                       cv.name, i, s.t_ms, s.has_gear ? s.gear : 99, s.speed_mph, s.reset ? " reset" : "", got,
                       s.active);
            }
            ++replayed;
        }
    }
    CHECK_EQ(replayed, kGearFlashStepCount);
    printf("    replayed %d gear-flash steps in %d cases\n", replayed, kGearFlashCaseCount);
}

TEST(from_config_matches_generated_header) {
    const NeedleParams n = NeedleParams::from_config();
    CHECK(n.total_steps > 0 && n.total_travel_deg > 0);
    CHECK(n.max_rate_deg_per_s() > 0);
    const LedParams l = LedParams::from_config();
    CHECK(l.arc_led_count <= l.count);
    CHECK_NEAR(speedo_angle(125.0f), 135.0, 1e-4);  // 0-250 mph over 270 deg
    CHECK_NEAR(tach_angle(-50.0f), 0.0, 0.0);
    CHECK_NEAR(tach_scale_factor(12500.0), 1.0, 0.0);
    CHECK_NEAR(tach_scale_factor(15000.0), 0.5, 0.0);
    CHECK_NEAR(display_tach_rpm(15000.0f, 15000.0), 7500.0, 0.0);
}

TEST(high_rpm_leds_use_display_scale) {
    LedParams p = LedParams::from_config();
    p.first_led_index = 0;  // index arc positions directly
    Rgb out[256];
    // The ring's reference is the shift rpm (14,000 here), half-scaled like the needle.
    const double shift = 14000.0 * tach_scale_factor(15000.0);
    led_frame(display_tach_rpm(12000.0f, 15000.0), shift, true, 0.0, p, out);
    const Rgb red_dim = led_scale(LED_RED, p.base_brightness);
    CHECK_EQ(out[11].r, red_dim.r);
    CHECK_EQ(out[11].g, red_dim.g);
    CHECK_EQ(out[11].b, red_dim.b);

    // 13,700 rpm -> 6,850 >= 0.97 * 7,000: the fallback hint is up; the shift LEDs flash red.
    const double rpm = display_tach_rpm(13700.0f, 15000.0);
    CHECK_EQ(fallback_hint(rpm, shift, p), HINT_UP);
    CHECK_EQ(fallback_hint(display_tach_rpm(13000.0f, 15000.0), shift, p), HINT_NONE);
    led_frame(rpm, shift, true, 0.0, p, out, fallback_hint(rpm, shift, p));
    const Rgb red_lit = led_scale(LED_RED, p.lit_brightness);
    CHECK_EQ(out[p.arc_led_count].r, red_lit.r);
    CHECK_EQ(out[p.arc_led_count].g, red_lit.g);
    CHECK_EQ(out[p.arc_led_count].b, red_lit.b);
}

TEST(target_steps_rounds) {
    NeedleParams p = NeedleParams::from_config();
    p.total_steps = 945;
    p.total_travel_deg = 315.0f;
    NeedleModel m(p);
    m.reset(270.0f);
    CHECK_EQ(m.target_steps(), 810);
    m.reset(0.1667f);  // 0.5001 steps
    CHECK_EQ(m.target_steps(), 1);
    m.reset(0.1666f);
    CHECK_EQ(m.target_steps(), 0);
    m.reset();
    CHECK_EQ(m.target_steps(), 0);
}
