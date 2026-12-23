// OLED screen layouts for the 128x64 gear/speed display.
//
// Portable on purpose: this code uses only U8g2's C++ `U8G2` class (no Arduino
// calls), so the exact same code runs on the Pico and in the PC preview tool
// (tools/oled_preview/), which renders it into samples/oled_screens.html.
//
// Every draw_* function clears the buffer and draws one complete frame. It does
// NOT send it: the caller calls sendBuffer() (firmware) or reads the buffer
// (preview).
#ifndef GAUGE_UI_H
#define GAUGE_UI_H

#include <stdint.h>

#include <U8g2lib.h>

namespace gauge_ui {

// Boot splash: project name, a small gauge icon, and the firmware version.
void draw_splash(U8G2& d, const char* fw_version);

// Boot bar sweep (docs/gauge_model.md 5d): a 5 px bar crossing the screen from the
// bottom-left corner to the top-right, t_ms into a sweep of bar_ms. Redraw when
// boot_bar_pos() changes (1000 = finished).
void draw_boot_bar(U8G2& d, uint32_t t_ms, uint32_t bar_ms);
int boot_bar_pos(uint32_t t_ms, uint32_t bar_ms);

// The game the PC last announced (5d), as large as fits, on one or two lines.
void draw_game(U8G2& d, const char* name);

// "NO SIGNAL" screen. `now_ms` drives a slow 1-2 px drift (one position per
// minute) so a static screen doesn't burn into the OLED over hours of idling.
// Redraw only when no_signal_key(now_ms) changes.
void draw_no_signal(U8G2& d, uint32_t now_ms);
uint8_t no_signal_key(uint32_t now_ms);

// Live screen: huge gear (R / N / 1-10) with integer mph underneath.
// `flash` inverts the gear box (white box, black digit). The firmware sets it
// from gauge_core::GearFlash (docs/gauge_model.md section 5): briefly when the
// gear changes (250 ms on upshifts, 100 ms on downshifts by default), and for the
// length of a mid-shift N while moving (capped). It has nothing to do with rpm;
// the shift-range warning is the LED ring's job only.
// Gears outside -1..10 show "-".
// `hint` draws a shift arrow right of the gear: 1 = up, -1 = down, 0 = none. It is
// the same value that drives the shift LEDs (red up / blue down). With a down hint,
// `target` (1..9; 0 = none) is drawn at the right edge: the gear to shift down to.
// docs/gauge_model.md section 5c. `up_tenths` / `down_tenths` are the shift numbers
// above and below the arrow, in tenths of krpm (95 draws "9.5k"; 0 = none; section 5e).
// `logo` is the car's logo, drawn left of the gear in the gear's colour, MSB-left rows
// padded to whole bytes; null or a zero size draws nothing, and so does gear 10, which
// is wide enough to need that space (section 5f).
void draw_live(U8G2& d, int8_t gear, int32_t speed_mph_x10, bool flash, int8_t hint = 0,
               int8_t target = 0, int16_t up_tenths = 0, int16_t down_tenths = 0,
               const uint8_t* logo = nullptr, uint8_t logo_w = 0, uint8_t logo_h = 0);

// rpm rounded to tenths of krpm, clamped to 0..999.
int16_t krpm_tenths(double rpm);

// Gear text for `gear` ("R", "N", "1".."10", or "-"). Exposed for tests.
const char* gear_text(int8_t gear);

// Rounded integer mph from mph*10, clamped to 0..999.
int32_t display_mph(int32_t speed_mph_x10);

}  // namespace gauge_ui

#endif  // GAUGE_UI_H
