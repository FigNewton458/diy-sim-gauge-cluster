#include <gauge_core/gear_flash.h>

#include "gauge_config.h"

namespace gauge_core {

GearFlash::GearFlash(uint32_t up_ms, uint32_t down_ms, double n_min_mph, uint32_t n_max_ms)
    : up_ms_(up_ms), down_ms_(down_ms), n_min_mph_(n_min_mph), n_max_ms_(n_max_ms) {}

GearFlash GearFlash::from_config() {
    return GearFlash(gauge_config::OLED_UPSHIFT_FLASH_MS, gauge_config::OLED_DOWNSHIFT_FLASH_MS,
                     gauge_config::OLED_SHIFT_NEUTRAL_MIN_MPH, gauge_config::OLED_SHIFT_NEUTRAL_MAX_MS);
}

void GearFlash::update(int8_t gear, double speed_mph, uint32_t now_ms) {
    // Timed flash (5a). Forget an expired flash, so a stale one can't reappear when
    // (now - start) wraps.
    if (flashing_ && static_cast<uint32_t>(now_ms - start_ms_) >= dur_ms_) flashing_ = false;
    if (has_gear_ && gear != last_gear_ && last_gear_ >= 1 && gear >= 1) {
        flashing_ = true;
        start_ms_ = now_ms;
        dur_ms_ = gear > last_gear_ ? up_ms_ : down_ms_;
    }
    // Shift-N invert (5b).
    if (gear == 0) {
        if (has_gear_ && last_gear_ != 0) {  // an N run begins
            n_inverting_ = last_gear_ >= 1;
            n_start_ms_ = now_ms;
        }
        if (n_inverting_ &&
            (static_cast<uint32_t>(now_ms - n_start_ms_) >= n_max_ms_ || speed_mph < n_min_mph_)) {
            n_inverting_ = false;  // latched off for the rest of this N run
        }
    } else {
        n_inverting_ = false;
    }
    has_gear_ = true;
    last_gear_ = gear;
}

bool GearFlash::active(uint32_t now_ms) const {
    const bool timed = flashing_ && static_cast<uint32_t>(now_ms - start_ms_) < dur_ms_;
    const bool shift_n = n_inverting_ && static_cast<uint32_t>(now_ms - n_start_ms_) < n_max_ms_;
    return timed || shift_n;
}

void GearFlash::reset() {
    has_gear_ = false;
    last_gear_ = 0;
    flashing_ = false;
    start_ms_ = 0;
    dur_ms_ = 0;
    n_inverting_ = false;
    n_start_ms_ = 0;
}

}  // namespace gauge_core
