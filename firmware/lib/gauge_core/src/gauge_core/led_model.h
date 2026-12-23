// LED ring model: docs/gauge_model.md section 3.
// Must match pc/gauge_model.py exactly; verified against tests/vectors/leds_*.json
// by tools/run_native_tests.py. Thresholds are compared in double, in the spec's
// evaluation order, so exact-boundary vectors match (see tests/vectors/README.md).
#ifndef GAUGE_CORE_LED_MODEL_H
#define GAUGE_CORE_LED_MODEL_H

#include <stdint.h>

namespace gauge_core {

struct Rgb {
    uint8_t r, g, b;
};

// Zone colors at full scale (spec 3a).
constexpr Rgb LED_GREEN = {0, 255, 0};
constexpr Rgb LED_YELLOW = {255, 160, 0};
constexpr Rgb LED_RED = {255, 0, 0};
constexpr Rgb LED_BLUE = {0, 0, 255};
constexpr Rgb LED_OFF = {0, 0, 0};

// Shift hint for the shift LEDs below the dial (spec 3c).
constexpr int HINT_UP = 1;
constexpr int HINT_NONE = 0;
constexpr int HINT_DOWN = -1;

struct LedParams {
    // tach section
    double tach_min;
    double tach_max;
    // redline section
    double zone_start_offset_rpm;
    double shift_flash_pct;
    double shift_flash_hz;
    // led_ring section
    int count;            // physical LEDs on the ring; led_frame writes this many entries
    int first_led_index;  // physical index of arc LED 0 (tach zero)
    int arc_led_count;    // LEDs covering the tach arc, clockwise
    int base_brightness;  // 0..255, unlit LEDs in the arc
    int lit_brightness;   // 0..255, lit LEDs and the shift flash
    int yellow_led_count;  // yellow LEDs just below the first red one

    // Reads gauge_config.h (generated from config/gauge.json).
    static LedParams from_config();
};

// Integer brightness scaling, identical in every language: (c * b + 127) / 255.
Rgb led_scale(Rgb color, int brightness);

// Spec 3c: the shift hint when the PC didn't send one (4/5-field T lines): HINT_UP
// from shift_flash_pct * max_rpm (max_rpm = the shift rpm, spec 3g), never HINT_DOWN.
// The OLED doesn't react to rpm (it flashes on gear changes, docs/gauge_model.md 3f / 5).
int fallback_hint(double rpm, double max_rpm, const LedParams& p);

// Full ring frame: writes p.count entries to out, indexed by physical LED position.
// The arc shows zones and rpm; the shift LEDs (the count - arc_led_count after the arc)
// flash red for HINT_UP, blue for HINT_DOWN.
void led_frame(double rpm, double max_rpm, bool signal, double t_s, const LedParams& p, Rgb* out,
               int hint = HINT_NONE);

// Spec 3i: the boot self-test, t_ms into a boot of duration_ms (BOOT_ANIM_MS); writes p.count
// entries. Arc: green, yellow, red fills, clockwise. Shift LEDs: blue fill counterclockwise,
// one flash, red fill clockwise, one flash. Integer math; holds the last frame from duration_ms on.
void boot_led_frame(int32_t t_ms, int32_t duration_ms, const LedParams& p, Rgb* out);

}  // namespace gauge_core

#ifndef GAUGE_CORE_NO_GLOBAL_NAMES
using gauge_core::Rgb;
using gauge_core::LedParams;
using gauge_core::led_frame;
#endif

#endif  // GAUGE_CORE_LED_MODEL_H
