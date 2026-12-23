// OLED gear-box invert: docs/gauge_model.md section 5.
// Must match pc/gauge_model.py (GearFlash) exactly; verified against
// tests/vectors/gear_flash.json by tools/run_native_tests.py.
//
// active() is the OR of two sources:
//  - Timed flash (5a): up_ms on an upshift (forward gear -> higher forward gear),
//    down_ms on a downshift (-> lower forward gear). Changes to or from R (-1) or
//    N (0), and the first gear after construction or reset(), don't flash. A new
//    change during a flash restarts it with the new duration.
//  - Shift-N invert (5b): while the gear is N and that N run began straight from a
//    forward gear, as long as speed_mph >= n_min_mph at every update of the run
//    (once below, off for the rest of the run) and for at most n_max_ms.
// Ends are exclusive: active for now_ms in [start, start + duration).
//
// Speed is mph as a double, so the threshold comparison is bit-identical to the
// Python/JS reference. The firmware passes Frame::speed_mph_x10 / 10.0 (a correctly
// rounded division, equal to parsing the same decimal in Python or JS).
//
// Times are millis() values. Elapsed time is computed as uint32_t(now - start), so
// the 49.7-day millis() wraparound is harmless.
#ifndef GAUGE_CORE_GEAR_FLASH_H
#define GAUGE_CORE_GEAR_FLASH_H

#include <stdint.h>

namespace gauge_core {

class GearFlash {
 public:
    GearFlash(uint32_t up_ms, uint32_t down_ms, double n_min_mph, uint32_t n_max_ms);

    // Reads OLED_UPSHIFT_FLASH_MS, OLED_DOWNSHIFT_FLASH_MS, OLED_SHIFT_NEUTRAL_MIN_MPH and
    // OLED_SHIFT_NEUTRAL_MAX_MS from gauge_config.h.
    static GearFlash from_config();

    // Feed the current gear (normalized: -1 R, 0 N, 1..10) and speed (mph). Repeats are
    // no-ops for the timed flash, so calling this every loop or only on new frames gives
    // the same result.
    void update(int8_t gear, double speed_mph, uint32_t now_ms);

    // True while the gear box should be drawn inverted.
    bool active(uint32_t now_ms) const;

    // Signal lost: end any flash or shift-N invert and forget the gear.
    void reset();

 private:
    uint32_t up_ms_;
    uint32_t down_ms_;
    double n_min_mph_;
    uint32_t n_max_ms_;
    bool has_gear_ = false;
    int8_t last_gear_ = 0;
    bool flashing_ = false;
    uint32_t start_ms_ = 0;
    uint32_t dur_ms_ = 0;
    bool n_inverting_ = false;
    uint32_t n_start_ms_ = 0;
};

}  // namespace gauge_core

#endif  // GAUGE_CORE_GEAR_FLASH_H
