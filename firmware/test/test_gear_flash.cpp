// GearFlash beyond the golden vectors: millis() wraparound and long idle gaps.
// The rule itself is replayed from tests/vectors/gear_flash.json in test_vectors.cpp.
#include <gauge_core/gear_flash.h>

#include "tiny_test.h"

using namespace gauge_core;

static const double V = 60.0;  // moving, well above the shift-N speed threshold

TEST(flash_spanning_millis_wraparound) {
    GearFlash gf(250, 100, 5.0, 1000);
    const uint32_t t0 = 0xFFFFFFFFu - 99u;  // 100 ms before millis() wraps
    gf.update(2, V, t0 - 1000u);
    gf.update(3, V, t0);  // upshift: on for [t0, t0 + 250), which wraps to [.., 150)
    CHECK(gf.active(t0));
    CHECK(gf.active(0xFFFFFFFFu));
    CHECK(gf.active(0u));
    CHECK(gf.active(149u));
    CHECK(!gf.active(150u));
    CHECK(!gf.active(1000u));
}

TEST(downshift_spanning_wraparound) {
    GearFlash gf(250, 100, 5.0, 1000);
    const uint32_t t0 = 0xFFFFFFFFu - 9u;  // wraps 10 ms in
    gf.update(4, V, t0 - 500u);
    gf.update(3, V, t0);
    CHECK(gf.active(t0 + 9u));
    CHECK(gf.active(0u));
    CHECK(gf.active(89u));
    CHECK(!gf.active(90u));
}

TEST(start_exactly_at_wrap) {
    GearFlash gf(250, 100, 5.0, 1000);
    gf.update(1, V, 0xFFFFFF00u);
    gf.update(2, V, 0u);
    CHECK(gf.active(0u));
    CHECK(gf.active(249u));
    CHECK(!gf.active(250u));
}

TEST(stale_flash_does_not_reappear_after_full_wrap) {
    // Fed every loop (as main.cpp does), an expired flash is forgotten, so it can't
    // come back when (now - start) wraps 49.7 days later.
    GearFlash gf(250, 100, 5.0, 1000);
    gf.update(2, V, 1000u);
    gf.update(3, V, 2000u);
    CHECK(gf.active(2000u));
    gf.update(3, V, 3000u);  // same gear, after expiry: clears the flash
    CHECK(!gf.active(3000u));
    CHECK(!gf.active(2000u + 0u));        // same instant modulo 2^32 as the old start
    CHECK(!gf.active(2000u + 100u));
}

TEST(shift_n_spanning_millis_wraparound) {
    // An N run that starts 300 ms before millis() wraps: on for [t0, t0 + 1000), which
    // wraps to [.., 700). Updates on both sides of the wrap keep it on, then the cap ends it.
    GearFlash gf(250, 100, 5.0, 1000);
    const uint32_t t0 = 0xFFFFFFFFu - 299u;
    gf.update(3, V, t0 - 2000u);
    gf.update(0, V, t0);
    CHECK(gf.active(t0));
    gf.update(0, V, 0xFFFFFFFFu);
    CHECK(gf.active(0xFFFFFFFFu));
    gf.update(0, V, 0u);
    CHECK(gf.active(0u));
    gf.update(0, V, 699u);
    CHECK(gf.active(699u));
    CHECK(!gf.active(700u));
    gf.update(0, V, 700u);  // cap reached: latched off for the rest of this N run
    CHECK(!gf.active(700u));
    CHECK(!gf.active(t0));  // same instant modulo 2^32 as the run's start: still off
    gf.update(4, V, 800u);  // landing after N: no timed flash
    CHECK(!gf.active(800u));
}

TEST(shift_n_speed_latch_across_wrap) {
    GearFlash gf(250, 100, 5.0, 1000);
    const uint32_t t0 = 0xFFFFFFFFu - 49u;
    gf.update(2, V, t0 - 100u);
    gf.update(0, V, t0);
    CHECK(gf.active(t0 + 10u));
    gf.update(0, 4.9, 10u);  // after the wrap, speed drops below 5 mph
    CHECK(!gf.active(10u));
    gf.update(0, V, 20u);  // latched off even though speed rose again
    CHECK(!gf.active(20u));
}

TEST(stale_shift_n_does_not_reappear_after_full_wrap) {
    // N held for 49.7 days while being fed every loop: the cap latch keeps it off when
    // (now - start) wraps back into the window.
    GearFlash gf(250, 100, 5.0, 1000);
    gf.update(3, V, 1000u);
    gf.update(0, V, 2000u);
    CHECK(gf.active(2000u));
    gf.update(0, V, 3000u);  // cap reached
    CHECK(!gf.active(3000u));
    CHECK(!gf.active(2000u));
    CHECK(!gf.active(2500u));
}

TEST(from_config_reads_header) {
    GearFlash gf = GearFlash::from_config();
    gf.update(1, V, 0);
    gf.update(2, V, 10);
    CHECK(gf.active(10));
    gf.reset();
    CHECK(!gf.active(10));
    gf.update(2, V, 20);
    CHECK(!gf.active(20));  // first gear after reset
    gf.update(0, V, 30);
    CHECK(gf.active(30));  // shift-N from the header's defaults
    gf.update(0, 0.0, 40);
    CHECK(!gf.active(40));  // below OLED_SHIFT_NEUTRAL_MIN_MPH
}
