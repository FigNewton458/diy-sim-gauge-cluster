#include <gauge_core/serial_protocol.h>

#include "gauge_config.h"

namespace gauge_core {

namespace {

// Parses [p, end) as a decimal integer of 1..9 digits, optionally with a leading '-'.
bool parse_int(const char* p, const char* end, bool allow_negative, int32_t& out) {
    bool neg = false;
    if (p < end && *p == '-') {
        if (!allow_negative) return false;
        neg = true;
        ++p;
    }
    const long digits = static_cast<long>(end - p);
    if (digits < 1 || digits > 9) return false;
    int32_t v = 0;
    for (; p < end; ++p) {
        if (*p < '0' || *p > '9') return false;
        v = v * 10 + (*p - '0');
    }
    out = neg ? -v : v;
    return true;
}

// Splits "a,b,c" (after the prefix and its comma) into exactly n fields.
bool split_fields(const char* p, const char* end, int n, const char** starts, const char** ends) {
    int k = 0;
    starts[0] = p;
    for (const char* q = p; q < end; ++q) {
        if (*q == ',') {
            if (k + 1 >= n) return false;  // too many fields
            ends[k] = q;
            starts[++k] = q + 1;
        }
    }
    ends[k] = end;
    return k + 1 == n;
}

int hex_digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

}  // namespace

bool LineParser::feed(char c, Frame& out) {
    if (c == '\n') {
        bool ok = false;
        if (overflow_) {
            ++lines_rejected_;
        } else {
            ok = parse_line(out);
        }
        len_ = 0;
        overflow_ = false;
        return ok;
    }
    if (overflow_) return false;
    if (len_ >= kMaxLine - 1) {
        overflow_ = true;
        return false;
    }
    buf_[len_++] = c;
    return false;
}

bool LineParser::parse_line(Frame& out) {
    size_t n = len_;
    if (n > 0 && buf_[n - 1] == '\r') --n;
    if (n == 0 || buf_[0] == '#') return false;  // blank or log line: ignore quietly
    const char* line = buf_;
    const char* end = buf_ + n;

    if (n >= 2 && line[0] == 'H' && line[1] == ',') {
        const char* s[1];
        const char* e[1];
        int32_t v;
        if (split_fields(line + 2, end, 1, s, e) && parse_int(s[0], e[0], false, v)) {
            hello_seen_ = true;
            hello_version_ = static_cast<int>(v);
            ++hello_count_;
        } else {
            ++lines_rejected_;
        }
        return false;
    }

    if (n >= 2 && line[0] == 'G' && line[1] == ',') {
        const char* s[2];
        const char* e[2];
        GameInfo g;
        if (split_fields(line + 2, end, 2, s, e) && g.set(s[0], e[0], s[1], e[1])) {
            game_ = g;
            ++game_count_;
        } else {
            ++lines_rejected_;
        }
        return false;
    }

    if (n >= 2 && line[0] == 'B' && line[1] == ',') {
        parse_logo(line + 2, end);
        return false;
    }

    if (n >= 2 && line[0] == 'T' && line[1] == ',') {
        const char* s[11];
        const char* e[11];
        int32_t speed, rpm, max_rpm, gear, shift_rpm = 0, hint = 0, target = 0, steady = 0, steady_target = 0;
        int32_t up_rpm = 0, down_rpm = 0;
        int nfields = 0;
        for (int k = 11; k >= 4 && nfields == 0; --k)
            if (k != 10 && k != 8 && split_fields(line + 2, end, k, s, e)) nfields = k;  // the last two pairs come together
        if (nfields == 0 || !parse_int(s[0], e[0], false, speed) || !parse_int(s[1], e[1], false, rpm) ||
            !parse_int(s[2], e[2], false, max_rpm) || !parse_int(s[3], e[3], true, gear) ||
            (nfields >= 5 && !parse_int(s[4], e[4], false, shift_rpm)) || (nfields >= 6 && !parse_int(s[5], e[5], true, hint)) ||
            (nfields >= 7 && !parse_int(s[6], e[6], false, target)) ||
            (nfields >= 9 && (!parse_int(s[7], e[7], true, steady) || !parse_int(s[8], e[8], false, steady_target))) ||
            (nfields == 11 && (!parse_int(s[9], e[9], false, up_rpm) || !parse_int(s[10], e[10], false, down_rpm)))) {
            ++lines_rejected_;
            return false;
        }
        if (hint < -1) hint = -1;
        if (hint > 1) hint = 1;
        if (steady < -1) steady = -1;
        if (steady > 1) steady = 1;
        if (gear < -1) gear = -1;
        if (gear > 10) gear = 10;
        if (target > 10) target = 10;
        if (steady_target > 10) steady_target = 10;
        out.speed_mph_x10 = speed;
        out.rpm = rpm;
        out.max_rpm = max_rpm;
        out.gear = static_cast<int8_t>(gear);
        out.shift_rpm = shift_rpm;
        out.shift_hint = static_cast<int8_t>(hint);
        out.has_hint = nfields >= 6;
        out.shift_gear = static_cast<int8_t>(target);
        out.steady_hint = static_cast<int8_t>(steady);
        out.steady_gear = static_cast<int8_t>(steady_target);
        out.has_steady = nfields >= 9;
        out.up_rpm = up_rpm;
        out.down_rpm = down_rpm;
        ++frames_ok_;
        return true;
    }

    ++lines_rejected_;  // unknown prefix (future line types land here too)
    return false;
}

void LineParser::parse_logo(const char* p, const char* end) {
    const char* s[3];
    const char* e[3];
    int32_t w = 0, h = 0;
    const auto reject = [this] {
        ++lines_rejected_;
        logo_.w = logo_.h = 0;
        ++logo_generation_;
    };
    if (!split_fields(p, end, 3, s, e) || !parse_int(s[0], e[0], false, w) || !parse_int(s[1], e[1], false, h) ||
        w > Logo::kMaxPx || h > Logo::kMaxPx || (w == 0) != (h == 0)) {
        reject();
        return;
    }
    const size_t nbytes = static_cast<size_t>((w + 7) / 8 * h);
    if (static_cast<size_t>(e[2] - s[2]) != nbytes * 2) {
        reject();
        return;
    }
    for (const char* q = s[2]; q < e[2]; ++q) {
        if (hex_digit(*q) < 0) {
            reject();
            return;
        }
    }
    for (size_t i = 0; i < nbytes; ++i)
        logo_.bytes[i] = static_cast<uint8_t>(hex_digit(s[2][2 * i]) << 4 | hex_digit(s[2][2 * i + 1]));
    logo_.w = static_cast<uint8_t>(w);
    logo_.h = static_cast<uint8_t>(h);
    ++logo_count_;
    ++logo_generation_;
}

SignalWatchdog::SignalWatchdog(uint32_t timeout_ms) : timeout_ms_(timeout_ms) {}

SignalWatchdog SignalWatchdog::from_config() {
    return SignalWatchdog(static_cast<uint32_t>(gauge_config::SERIAL_NO_SIGNAL_TIMEOUT_S * 1000.0f + 0.5f));
}

void SignalWatchdog::frame_received(uint32_t now_ms) {
    last_ms_ = now_ms;
    seen_ = true;
}

bool SignalWatchdog::has_signal(uint32_t now_ms) const {
    return seen_ && static_cast<uint32_t>(now_ms - last_ms_) <= timeout_ms_;
}

}  // namespace gauge_core
