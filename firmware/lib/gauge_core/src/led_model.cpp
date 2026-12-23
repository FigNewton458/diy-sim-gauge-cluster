#include <gauge_core/led_model.h>

#include <math.h>

#include "gauge_config.h"

namespace gauge_core {

LedParams LedParams::from_config() {
    using namespace gauge_config;
    LedParams p;
    p.tach_min = static_cast<double>(TACH_MIN);
    p.tach_max = static_cast<double>(TACH_MAX);
    p.zone_start_offset_rpm = REDLINE_ZONE_START_OFFSET_RPM;
    p.shift_flash_pct = REDLINE_SHIFT_FLASH_PCT;
    p.shift_flash_hz = REDLINE_SHIFT_FLASH_HZ;
    p.count = LED_COUNT;
    p.first_led_index = LED_FIRST_INDEX;
    p.arc_led_count = LED_ARC_COUNT;
    p.base_brightness = LED_BASE_BRIGHTNESS;
    p.lit_brightness = LED_LIT_BRIGHTNESS;
    p.yellow_led_count = LED_YELLOW_COUNT;
    return p;
}

Rgb led_scale(Rgb color, int brightness) {
    const unsigned b = static_cast<unsigned>(brightness);
    Rgb out;
    out.r = static_cast<uint8_t>((color.r * b + 127u) / 255u);
    out.g = static_cast<uint8_t>((color.g * b + 127u) / 255u);
    out.b = static_cast<uint8_t>((color.b * b + 127u) / 255u);
    return out;
}

static int physical_index(int i, const LedParams& p) { return (p.first_led_index + i) % p.count; }

// RPM at the center of arc LED i's slice; same evaluation order as the spec.
static double center_rpm(int i, const LedParams& p) {
    return p.tach_min + (i + 0.5) / p.arc_led_count * (p.tach_max - p.tach_min);
}

int fallback_hint(double rpm, double max_rpm, const LedParams& p) {
    return max_rpm > 0 && rpm >= p.shift_flash_pct * max_rpm ? HINT_UP : HINT_NONE;
}

void led_frame(double rpm, double max_rpm, bool signal, double t_s, const LedParams& p, Rgb* out, int hint) {
    for (int k = 0; k < p.count; ++k) out[k] = LED_OFF;
    if (!signal || max_rpm <= 0) return;  // spec 3d

    // spec 3a: red from the first LED whose center is >= red_start, never past the last LED
    // (at least one red); yellow for the yellow_led_count LEDs just below it.
    const double red_start = max_rpm + p.zone_start_offset_rpm;
    int red_first = p.arc_led_count - 1;
    for (int i = 0; i < p.arc_led_count; ++i) {
        if (center_rpm(i, p) >= red_start) {
            red_first = i;
            break;
        }
    }
    for (int i = 0; i < p.arc_led_count; ++i) {
        const double c = center_rpm(i, p);
        const Rgb zone = i >= red_first ? LED_RED : (i >= red_first - p.yellow_led_count ? LED_YELLOW : LED_GREEN);
        const int b = rpm >= c ? p.lit_brightness : p.base_brightness;  // spec 3b
        out[physical_index(i, p)] = led_scale(zone, b);
    }

    if (hint != HINT_NONE) {  // spec 3c: shift LEDs only
        const long long phase = static_cast<long long>(floor(t_s * p.shift_flash_hz * 2));
        if ((phase & 1) == 0) {  // even phase; also correct for negative t
            const Rgb color = led_scale(hint > 0 ? LED_RED : LED_BLUE, p.lit_brightness);
            for (int j = p.arc_led_count; j < p.count; ++j) out[physical_index(j, p)] = color;
        }
    }
}

void boot_led_frame(int32_t t_ms, int32_t duration_ms, const LedParams& p, Rgb* out) {
    for (int k = 0; k < p.count; ++k) out[k] = LED_OFF;
    if (duration_ms <= 0) return;
    const int64_t d = duration_ms;
    const int64_t t = t_ms < 0 ? 0 : (t_ms >= duration_ms ? d - 1 : t_ms);
    const int a = p.arc_led_count, s = p.count - p.arc_led_count;
    const int lit = p.lit_brightness;

    static const Rgb kPass[3] = {LED_GREEN, LED_YELLOW, LED_RED};
    const int pass = static_cast<int>(t * 3 / d);
    int64_t n = (t * 3 - pass * d) * a / d + 1;
    if (n > a) n = a;
    for (int i = 0; i < a; ++i) {
        if (i < n) out[physical_index(i, p)] = led_scale(kPass[pass], lit);
        else if (pass > 0) out[physical_index(i, p)] = led_scale(kPass[pass - 1], lit);
    }

    if (s <= 0) return;
    const int seg = static_cast<int>(t * 16 / d);
    if (seg < 6) {  // blue fill, counterclockwise from the last shift LED
        n = t * 16 * s / (6 * d) + 1;
        if (n > s) n = s;
        for (int m = 0; m < n; ++m) out[physical_index(a + s - 1 - m, p)] = led_scale(LED_BLUE, lit);
    } else if (seg == 7 || seg == 15) {  // the one flash (seg 6 and 14 are its off half)
        const Rgb c = led_scale(seg == 7 ? LED_BLUE : LED_RED, lit);
        for (int j = a; j < a + s; ++j) out[physical_index(j, p)] = c;
    } else if (seg >= 8 && seg < 14) {  // red fill, clockwise from the first shift LED
        n = (t * 16 - 8 * d) * s / (6 * d) + 1;
        if (n > s) n = s;
        for (int m = 0; m < n; ++m) out[physical_index(a + m, p)] = led_scale(LED_RED, lit);
    }
}

}  // namespace gauge_core
