// LineParser and SignalWatchdog (docs/protocol.md).
#include <gauge_core/serial_protocol.h>
#include <string.h>

#include "tiny_test.h"

using namespace gauge_core;

// Feeds s; returns how many complete valid T frames were reported. Last one in out.
static int feed_str(LineParser& p, const char* s, Frame& out) {
    int n = 0;
    for (const char* c = s; *c; ++c) n += p.feed(*c, out) ? 1 : 0;
    return n;
}

static Frame sentinel() { return Frame{-7, -7, -7, 99, -7, 99, true, 99, 99, 99, true, -7, -7}; }

TEST(valid_line) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,1234,6850,8500,4\n", f), 1);
    CHECK_EQ(f.speed_mph_x10, 1234);
    CHECK_EQ(f.rpm, 6850);
    CHECK_EQ(f.max_rpm, 8500);
    CHECK_EQ(f.gear, 4);
    CHECK_EQ(f.shift_rpm, 0);  // no 5th field
    CHECK_EQ(p.frames_ok(), 1);
}

TEST(valid_line_with_shift_rpm) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,1234,6850,8500,4,7350\n", f), 1);
    CHECK_EQ(f.gear, 4);
    CHECK_EQ(f.shift_rpm, 7350);
    CHECK(!f.has_hint);
    CHECK_EQ(feed_str(p, "T,0,0,0,-1,0\r\n", f), 1);
    CHECK_EQ(f.gear, -1);
    CHECK_EQ(f.shift_rpm, 0);
}

TEST(valid_line_with_shift_hint) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,1234,8100,8500,4,8300,1\n", f), 1);
    CHECK(f.has_hint);
    CHECK_EQ(f.shift_hint, 1);
    CHECK_EQ(f.shift_rpm, 8300);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,-1\n", f), 1);
    CHECK_EQ(f.shift_hint, -1);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0\n", f), 1);
    CHECK_EQ(f.shift_hint, 0);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,7\n", f), 1);  // clamped
    CHECK_EQ(f.shift_hint, 1);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,-7\n", f), 1);
    CHECK_EQ(f.shift_hint, -1);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5\n", f), 1);  // back to 4 fields: no hint
    CHECK(!f.has_hint);
}

TEST(valid_line_with_shift_gear) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,-1,3\n", f), 1);
    CHECK(f.has_hint);
    CHECK_EQ(f.shift_hint, -1);
    CHECK_EQ(f.shift_gear, 3);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0,0\n", f), 1);
    CHECK_EQ(f.shift_gear, 0);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,-1,42\n", f), 1);  // clamped
    CHECK_EQ(f.shift_gear, 10);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,-1\n", f), 1);  // 6 fields: no target
    CHECK_EQ(f.shift_gear, 0);
}

TEST(valid_line_with_steady_hint) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0,0,-1,3\n", f), 1);  // LEDs timed out, OLED keeps it
    CHECK_EQ(f.shift_hint, 0);
    CHECK_EQ(f.shift_gear, 0);
    CHECK(f.has_steady);
    CHECK_EQ(f.steady_hint, -1);
    CHECK_EQ(f.steady_gear, 3);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0,0,7,42\n", f), 1);  // clamped
    CHECK_EQ(f.steady_hint, 1);
    CHECK_EQ(f.steady_gear, 10);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0,0,-7,0\n", f), 1);
    CHECK_EQ(f.steady_hint, -1);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,-1,3\n", f), 1);  // back to 7 fields
    CHECK(!f.has_steady);
    CHECK_EQ(f.steady_hint, 0);
    CHECK_EQ(f.steady_gear, 0);
}

TEST(valid_line_with_oled_shift_numbers) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0,0,-1,3,8250,4700\n", f), 1);
    CHECK(f.has_steady);
    CHECK_EQ(f.steady_gear, 3);
    CHECK_EQ(f.up_rpm, 8250);
    CHECK_EQ(f.down_rpm, 4700);
    CHECK_EQ(feed_str(p, "T,600,3000,8500,5,8300,0,0,-1,3\n", f), 1);  // back to 9 fields
    CHECK(f.has_steady);
    CHECK_EQ(f.up_rpm, 0);
    CHECK_EQ(f.down_rpm, 0);
}

TEST(reverse_neutral_and_zeros) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,0,0,0,-1\n", f), 1);
    CHECK_EQ(f.gear, -1);
    CHECK_EQ(f.max_rpm, 0);
    CHECK_EQ(feed_str(p, "T,0,800,7000,0\n", f), 1);
    CHECK_EQ(f.gear, 0);
    CHECK_EQ(f.rpm, 800);
}

TEST(crlf_tolerated) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,10,20,30,2\r\n", f), 1);
    CHECK_EQ(f.speed_mph_x10, 10);
    CHECK_EQ(f.gear, 2);
}

TEST(only_complete_lines) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,1,2,3,4", f), 0);  // no newline yet
    CHECK_EQ(f.rpm, -7);
    CHECK_EQ(feed_str(p, "\n", f), 1);
    CHECK_EQ(f.rpm, 2);
}

TEST(malformed_rejected) {
    const char* bad[] = {
        "T\n",
        "T,\n",
        "T,1,2,3\n",            // too few fields
        "T,1,2,3,4,5,6,7,8,9,1,2,3\n",  // too many
        "T,1,2,3,4,5,6,7,8,9,1\n",  // up_rpm without down_rpm
        "T,1,2,3,4,5,6,7,8,9,1,\n",  // empty down_rpm
        "T,1,2,3,4,5,6,7,8,9,-1,2\n",  // negative up_rpm
        "T,1,2,3,4,5,6,7,8,9,1,x\n",  // junk down_rpm
        "T,1,2,3,4,5,6,7,8\n",  // steady hint without its gear
        "T,1,2,3,4,5,6,7,8,\n", // empty steady_gear
        "T,1,2,3,4,5,6,7,8,-1\n",  // negative steady_gear
        "T,1,2,3,4,5,6,7,x,1\n",   // junk steady_hint
        "T,1,2,3,4,5,6,\n",     // empty shift_gear
        "T,1,2,3,4,5,6,-2\n",   // negative shift_gear
        "T,1,2,3,4,5,\n",       // empty hint
        "T,1,2,3,4,5,x\n",      // junk hint
        "T,1,2,3,4,\n",         // empty shift_rpm
        "T,1,2,3,4,-5\n",       // negative shift_rpm
        "T,1,2,3,4,5x\n",       // junk shift_rpm
        "T,1,2,,4\n",           // empty field
        "T,1a,2,3,4\n",         // junk
        "T, 1,2,3,4\n",         // space
        "T,1,2,3,4 \n",         // trailing space
        "T,-5,2,3,4\n",         // negative speed
        "T,1,-2,3,4\n",         // negative rpm
        "T,1,2,-3,4\n",         // negative max_rpm
        "T,1,2,3,-\n",          // sign only
        "T,1,2,3,--1\n",
        "T,1234567890,2,3,4\n", // 10 digits: could overflow int32
        "T,1,2,3,4\r\r\n",      // only one \r is stripped
        "t,1,2,3,4\n",          // lowercase prefix is unknown
        "TT,1,2,3,4\n",
        "T;1;2;3;4\n",
    };
    LineParser p;
    for (const char* s : bad) {
        Frame f = sentinel();
        const int n = feed_str(p, s, f);
        if (!CHECK(n == 0)) printf("         accepted: %s", s);
        CHECK_EQ(f.rpm, -7);  // untouched
    }
    CHECK_EQ(p.frames_ok(), 0);
    CHECK_EQ(p.lines_rejected(), sizeof(bad) / sizeof(bad[0]));
    // Parser still works afterwards.
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,999999999,1,2,3\n", f), 1);
    CHECK_EQ(f.speed_mph_x10, 999999999);
}

TEST(overlong_line_discarded_whole) {
    LineParser p;
    Frame f = sentinel();
    char line[LineParser::kMaxLine + 32];
    // A valid prefix followed by padding past the buffer: must not parse as a frame.
    strcpy(line, "T,1,2,3,4");
    const int padded = static_cast<int>(LineParser::kMaxLine) + 16;
    for (int i = 9; i < padded; ++i) line[i] = '0';
    line[padded] = '\n';
    line[padded + 1] = 0;
    CHECK_EQ(feed_str(p, line, f), 0);
    CHECK_EQ(feed_str(p, "T,5,6,7,8\n", f), 1);  // the next line parses
    CHECK_EQ(f.rpm, 6);

    // Boundary: use '#' lines. kMaxLine - 1 chars + '\n' is consumed normally (ignored, not
    // counted as rejected); kMaxLine chars overflows the buffer and is counted as rejected.
    // Parsing resumes after.
    char c63[LineParser::kMaxLine + 2];
    memset(c63, '#', LineParser::kMaxLine - 1);
    c63[LineParser::kMaxLine - 1] = '\n';
    c63[LineParser::kMaxLine] = 0;
    const uint32_t rejected_before = p.lines_rejected();
    CHECK_EQ(feed_str(p, c63, f), 0);
    CHECK_EQ(p.lines_rejected(), rejected_before);
    char c64[LineParser::kMaxLine + 2];
    memset(c64, '#', LineParser::kMaxLine);
    c64[LineParser::kMaxLine] = '\n';
    c64[LineParser::kMaxLine + 1] = 0;
    CHECK_EQ(feed_str(p, c64, f), 0);
    CHECK_EQ(p.lines_rejected(), rejected_before + 1);  // overflow counted as rejected
    CHECK_EQ(feed_str(p, "T,9,9,9,9\n", f), 1);
}

TEST(longest_valid_frame_fits) {
    // Max realistic line: 9-digit fields. "T," + 5*9 + 4 commas + "-" = 52 chars < 63.
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,999999999,999999999,999999999,-00000001\r\n", f), 1);
    CHECK_EQ(f.gear, -1);
    CHECK_EQ(feed_str(p, "T,999999999,999999999,999999999,-00000001,999999999\r\n", f), 1);
    CHECK_EQ(f.shift_rpm, 999999999);
}

TEST(comment_blank_and_unknown_lines_ignored) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "# boot ok\n\n\r\nX,1,2\nT,1,2,3,4\n", f), 1);
    CHECK_EQ(f.rpm, 2);
    CHECK_EQ(feed_str(p, "#T,1,2,3,4\n", f), 0);
}

TEST(hello) {
    LineParser p;
    Frame f = sentinel();
    CHECK(!p.hello_seen());
    CHECK_EQ(feed_str(p, "H,1\r\n", f), 0);
    CHECK(p.hello_seen());
    CHECK_EQ(p.hello_version(), 1);
    CHECK_EQ(feed_str(p, "H,2\n", f), 0);
    CHECK_EQ(p.hello_version(), 2);
    LineParser q;
    CHECK_EQ(feed_str(q, "H,abc\nH\nH,\nH,1,2\n", f), 0);
    CHECK(!q.hello_seen());
    CHECK_EQ(f.rpm, -7);
}

TEST(gear_clamped) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(feed_str(p, "T,0,0,0,11\n", f), 1);
    CHECK_EQ(f.gear, 10);
    CHECK_EQ(feed_str(p, "T,0,0,0,-2\n", f), 1);
    CHECK_EQ(f.gear, -1);
    CHECK_EQ(feed_str(p, "T,0,0,0,999999999\n", f), 1);
    CHECK_EQ(f.gear, 10);
    CHECK_EQ(feed_str(p, "T,0,0,0,-999999999\n", f), 1);
    CHECK_EQ(f.gear, -1);
    CHECK_EQ(feed_str(p, "T,0,0,0,10\n", f), 1);
    CHECK_EQ(f.gear, 10);
}

TEST(watchdog_basic) {
    SignalWatchdog w(1000);
    CHECK(!w.has_signal(0));
    CHECK(!w.has_signal(5000));
    w.frame_received(5000);
    CHECK(w.has_signal(5000));
    CHECK(w.has_signal(5999));
    CHECK(w.has_signal(6000));   // exactly 1 s: still OK (no signal is "> 1 s")
    CHECK(!w.has_signal(6001));
    w.frame_received(6500);
    CHECK(w.has_signal(7000));
    w.reset();
    CHECK(!w.has_signal(7000));
}

TEST(watchdog_wraparound) {
    SignalWatchdog w(1000);
    const uint32_t near_wrap = 0xFFFFFF00u;  // 256 ms before millis() wraps
    w.frame_received(near_wrap);
    CHECK(w.has_signal(near_wrap + 100));
    CHECK(w.has_signal(500));    // wrapped: 756 ms later
    CHECK(w.has_signal(743));    // 999 ms
    CHECK(w.has_signal(744));    // 1000 ms
    CHECK(!w.has_signal(745));   // 1001 ms
    CHECK(!w.has_signal(100000));
}

TEST(watchdog_from_config) {
    SignalWatchdog w = SignalWatchdog::from_config();  // 1.0 s in config/gauge.json
    w.frame_received(0);
    CHECK(w.has_signal(1000));
    CHECK(!w.has_signal(1001));
}

TEST(hello_count_counts_only_valid_hellos) {
    LineParser p;
    Frame f{};
    auto feed = [&](const char* s) { for (; *s; ++s) p.feed(*s, f); };
    CHECK_EQ(p.hello_count(), 0u);
    feed("H,1\n");
    CHECK_EQ(p.hello_count(), 1u);
    feed("H,abc\n");
    feed("Hxyz\n");
    CHECK_EQ(p.hello_count(), 1u);
    CHECK_EQ(p.hello_version(), 1);
    feed("H,2\r\n");
    CHECK_EQ(p.hello_count(), 2u);
    CHECK_EQ(p.hello_version(), 2);
}

TEST(game_line) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(p.game_count(), 0u);
    CHECK(!p.game().valid());
    CHECK_EQ(feed_str(p, "G,fh6,Forza Horizon 6\r\n", f), 0);
    CHECK_EQ(p.game_count(), 1u);
    CHECK(strcmp(p.game().id, "fh6") == 0);
    CHECK(strcmp(p.game().name, "Forza Horizon 6") == 0);
    // Rejected, and the last good game kept: uppercase id, empty fields, too long, extra field.
    CHECK_EQ(feed_str(p, "G,FH6,x\nG,,x\nG,ac,\nG,abcdefghi,x\nG,ac,123456789012345678901\nG,ac,a,b\nG,ac\n", f), 0);
    CHECK_EQ(p.game_count(), 1u);
    CHECK(strcmp(p.game().id, "fh6") == 0);
    CHECK_EQ(feed_str(p, "G,ac_evo,Assetto Corsa EVO\nT,1,2,3,4\n", f), 1);
    CHECK_EQ(p.game_count(), 2u);
    CHECK(strcmp(p.game().name, "Assetto Corsa EVO") == 0);
    CHECK_EQ(feed_str(p, "G,abcdefgh,12345678901234567890\n", f), 0);  // both at their limits
    CHECK_EQ(p.game_count(), 3u);
}

TEST(logo_line_good) {
    LineParser p;
    Frame f = sentinel();
    CHECK_EQ(p.logo().w, 0);
    CHECK_EQ(feed_str(p, "B,3,2,a0Ff\r\nT,1,2,3,4\n", f), 1);  // upper and lower case hex, a T line after
    CHECK_EQ(p.logo_count(), 1u);
    CHECK_EQ(p.logo().w, 3);
    CHECK_EQ(p.logo().h, 2);
    CHECK_EQ(p.logo().bytes[0], 0xA0);
    CHECK_EQ(p.logo().bytes[1], 0xFF);
    CHECK_EQ(feed_str(p, "B,9,1,8040\n", f), 0);  // 9 wide: rows pad to two bytes
    CHECK_EQ(p.logo().w, 9);
    CHECK_EQ(p.logo().bytes[1], 0x40);
    CHECK_EQ(feed_str(p, "B,0,0,\n", f), 0);  // no logo
    CHECK_EQ(p.logo_count(), 3u);
    CHECK_EQ(p.logo().w, 0);
    CHECK_EQ(p.logo().h, 0);
    CHECK_EQ(f.rpm, 2);
}

TEST(logo_line_largest_fits) {
    char line[LineParser::kMaxLine];
    strcpy(line, "B,44,44,");
    const size_t start = strlen(line), digits = Logo::kMaxBytes * 2;
    memset(line + start, 'f', digits);
    line[start + digits] = '\n';
    line[start + digits + 1] = 0;
    CHECK(start + digits + 1 < LineParser::kMaxLine);
    LineParser p;
    Frame f = sentinel();
    feed_str(p, line, f);
    CHECK_EQ(p.logo_count(), 1u);
    CHECK_EQ(p.logo().w, 44);
    CHECK_EQ(p.logo().h, 44);
    CHECK_EQ(p.logo().bytes[Logo::kMaxBytes - 1], 0xFF);
}

TEST(logo_line_bad_means_no_logo_and_keeps_the_bytes) {
    const char* bad[] = {
        "B,8,1,\n",       // short
        "B,8,1,abcd\n",   // too long
        "B,8,1,zz\n",     // not hex
        "B,45,1,000000000000\n",  // too wide
        "B,1,45,00\n",    // too tall
        "B,0,1,\n",       // one zero size only
        "B,1,0,\n",
        "B,8,1\n",        // missing field
        "B,8,1,ab,cd\n",  // extra field
        "B,-8,1,ab\n",    // negative
        "B,x,1,ab\n",
    };
    for (const char* s : bad) {
        LineParser p;
        Frame f = sentinel();
        feed_str(p, "B,8,1,5a\n", f);
        const uint32_t generation = p.logo_generation();
        CHECK_EQ(p.logo().w, 8);
        feed_str(p, s, f);
        if (!CHECK(p.logo().w == 0)) printf("         accepted: %s", s);
        CHECK_EQ(p.logo().h, 0);
        CHECK_EQ(p.logo().bytes[0], 0x5A);  // left alone
        CHECK_EQ(p.logo_count(), 1u);
        CHECK(p.logo_generation() != generation);  // the screen drops the old logo
    }
}

TEST(game_record_round_trip) {
    GameInfo g, back;
    const char id[] = "fh6", name[] = "Forza Horizon 6";
    CHECK(g.set(id, id + 3, name, name + 15));
    uint8_t rec[kGameRecordBytes];
    encode_game(g, rec);
    CHECK(decode_game(rec, back));
    CHECK(back.same_as(g));
    rec[5] ^= 1;  // corrupt one byte: checksum fails
    CHECK(!decode_game(rec, back));
    uint8_t blank[kGameRecordBytes];
    memset(blank, 0xFF, sizeof blank);  // erased flash
    CHECK(!decode_game(blank, back));
    memset(blank, 0, sizeof blank);
    CHECK(!decode_game(blank, back));
}
