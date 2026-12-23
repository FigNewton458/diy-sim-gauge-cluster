// PC -> Pico serial protocol v1 (docs/protocol.md): line parser and no-signal watchdog.
// Portable C++17, no Arduino headers, no allocation.
#ifndef GAUGE_CORE_SERIAL_PROTOCOL_H
#define GAUGE_CORE_SERIAL_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#include <gauge_core/game_info.h>

namespace gauge_core {

// One "T,<speed_mph_x10>,<rpm>,<max_rpm>,<gear>[,<shift_rpm>[,<shift_hint>[,<shift_gear>[,<steady_hint>,<steady_gear>[,<up_rpm>,<down_rpm>]]]]]" line.
struct Frame {
    int32_t speed_mph_x10;  // >= 0; 1234 = 123.4 mph
    int32_t rpm;            // >= 0
    int32_t max_rpm;        // >= 0
    int8_t gear;            // -1 = R, 0 = N, 1..10 (clamped to -1..10)
    int32_t shift_rpm;      // >= 0; 0 when the line has no 5th field (LEDs then use the fallback)
    int8_t shift_hint;      // 1 up, -1 down, 0 none (clamped); valid only if has_hint
    bool has_hint;          // false: the line had no 6th field (use fallback_hint)
    int8_t shift_gear;      // gear to shift down to, 0..10; 0 = none or no 7th field
    int8_t steady_hint;     // shift_hint before the LEDs' timeout (OLED); valid only if has_steady
    int8_t steady_gear;     // shift_gear before the LEDs' timeout (OLED), 0..10
    bool has_steady;        // false: the line had no 8th and 9th fields (OLED follows the LED hint)
    int32_t up_rpm;         // >= 0; the OLED's upshift number, raw rpm; 0 = don't show one
    int32_t down_rpm;       // >= 0; the OLED's downshift number, raw rpm; 0 = don't show one
};

// The current car's logo, from a "B" line. MSB-left rows padded to whole bytes, as U8g2's
// drawBitmap wants them. w = h = 0 means no logo.
struct Logo {
    static constexpr int kMaxPx = 44;
    static constexpr size_t kMaxBytes = 264;  // 6 bytes per row * 44 rows
    uint8_t w = 0;
    uint8_t h = 0;
    uint8_t bytes[kMaxBytes] = {};
};

// Feed it bytes from the serial port one at a time.
//
// - Lines end with '\n'; a '\r' right before it is ignored ("\r\n" works).
// - Lines longer than kMaxLine - 1 characters are discarded whole.
// - Empty lines, '#' lines, unknown prefixes and malformed lines are ignored.
// - "T": four to seven, nine or eleven comma-separated decimal integers, no spaces. Speed, rpm,
//   max_rpm, shift_rpm, shift_gear, steady_gear, up_rpm and down_rpm must be non-negative (no sign); gear,
//   shift_hint and steady_hint may have a leading '-'. At most 9 digits per field, so values
//   always fit in int32. Gear is clamped to -1..10, the hints to -1..1, the target gears to
//   0..10. Without the fifth field shift_rpm is 0; without the sixth, has_hint is false;
//   without the seventh, shift_gear is 0; without the eighth and ninth, has_steady is false;
//   without the tenth and eleventh, up_rpm and down_rpm are 0.
// - "H,<version>": hello; recorded in hello_seen() / hello_version().
// - "G,<id>,<name>": the game the PC is reading (GameInfo rules); game() / game_count().
// - "B,<w>,<h>,<hex>": the car's logo; "B,0,0," for none. A bad line (size over 44, wrong
//   hex length, not hex) means no logo: w and h go to 0 and the bitmap bytes are not touched.
class LineParser {
public:
    static constexpr size_t kMaxLine = 640;  // a 44 x 44 logo is 536 characters

    // Returns true when c completed a valid T line; the frame is written to out.
    // out is left untouched otherwise.
    bool feed(char c, Frame& out);

    bool hello_seen() const { return hello_seen_; }
    int hello_version() const { return hello_version_; }
    // Increments once per valid hello line, so callers can answer each one exactly once.
    uint32_t hello_count() const { return hello_count_; }

    // The last valid G line. game_count() increments once per valid G line.
    const GameInfo& game() const { return game_; }
    uint32_t game_count() const { return game_count_; }

    const Logo& logo() const { return logo_; }
    // logo_count() increments per valid B line; logo_generation() whenever logo() may have changed.
    uint32_t logo_count() const { return logo_count_; }
    uint32_t logo_generation() const { return logo_generation_; }

    // Counters for debugging (e.g. a "#" status line).
    uint32_t frames_ok() const { return frames_ok_; }
    uint32_t lines_rejected() const { return lines_rejected_; }

private:
    bool parse_line(Frame& out);
    void parse_logo(const char* p, const char* end);

    char buf_[kMaxLine] = {};
    size_t len_ = 0;
    bool overflow_ = false;
    bool hello_seen_ = false;
    int hello_version_ = 0;
    uint32_t hello_count_ = 0;
    GameInfo game_;
    uint32_t game_count_ = 0;
    Logo logo_;
    uint32_t logo_count_ = 0;
    uint32_t logo_generation_ = 0;
    uint32_t frames_ok_ = 0;
    uint32_t lines_rejected_ = 0;
};

// "No signal" after more than timeout_ms without a valid T frame (docs/protocol.md).
// Times are millis() values; the subtraction is wrap-safe (millis() wraps after ~49.7
// days). Starts with no signal.
class SignalWatchdog {
public:
    explicit SignalWatchdog(uint32_t timeout_ms);
    // From serial.no_signal_timeout_s in gauge_config.h.
    static SignalWatchdog from_config();

    void frame_received(uint32_t now_ms);
    bool has_signal(uint32_t now_ms) const;
    void reset() { seen_ = false; }

private:
    uint32_t timeout_ms_;
    uint32_t last_ms_ = 0;
    bool seen_ = false;
};

}  // namespace gauge_core

#ifndef GAUGE_CORE_NO_GLOBAL_NAMES
using gauge_core::Frame;
using gauge_core::LineParser;
using gauge_core::Logo;
using gauge_core::SignalWatchdog;
#endif

#endif  // GAUGE_CORE_SERIAL_PROTOCOL_H
