// X27Stepper: 6-state sequence, moves, rate limit, homing, reversal.
#include <gauge_core/x27_stepper.h>

#include "tiny_test.h"

using namespace gauge_core;

static const uint8_t kExpectedMap[6] = {0x9, 0x1, 0x7, 0x6, 0xE, 0x8};

static int popcount4(uint8_t v) { return (v & 1) + ((v >> 1) & 1) + ((v >> 2) & 1) + ((v >> 3) & 1); }

// Coil A = bits 0/1, coil B = bits 2/3; a coil carries current when its two ends differ.
static bool some_coil_energized(uint8_t bits) {
    const bool a = ((bits >> 0) & 1) != ((bits >> 1) & 1);
    const bool b = ((bits >> 2) & 1) != ((bits >> 3) & 1);
    return a || b;
}

struct StepLog {
    static constexpr int kMax = 4000;
    uint32_t t[kMax];
    int32_t pos[kMax];
    uint8_t bits[kMax];
    int n = 0;
};

// Calls update() every `tick_us` from t0 for `duration_us`, logging each step.
// Returns the time after the last call.
static uint32_t run(X27Stepper& s, uint32_t t0, uint32_t duration_us, StepLog* log, uint32_t tick_us = 10) {
    uint32_t t = t0;
    for (uint32_t el = 0; el <= duration_us; el += tick_us, t += tick_us) {
        const uint8_t before = s.coil_bits();
        if (s.update(t)) {
            CHECK(s.coil_bits() != before);
            if (log && log->n < StepLog::kMax) {
                log->t[log->n] = t;
                log->pos[log->n] = s.position();
                log->bits[log->n] = s.coil_bits();
                ++log->n;
            }
        } else {
            CHECK(s.coil_bits() == before);
        }
    }
    return t;
}

static void check_min_interval(const StepLog& log, uint32_t min_us) {
    for (int i = 1; i < log.n; ++i) {
        if (!CHECK(static_cast<uint32_t>(log.t[i] - log.t[i - 1]) >= min_us)) {
            printf("         step %d interval %u us < %u us\n", i, (unsigned)(log.t[i] - log.t[i - 1]),
                   (unsigned)min_us);
            return;
        }
    }
}

TEST(six_state_sequence) {
    X27Stepper s(945, 1800.0f);
    CHECK_EQ(s.coil_bits(), kExpectedMap[0]);
    s.set_target(13);
    StepLog log;
    run(s, 0, 200000, &log);
    CHECK_EQ(log.n, 13);
    uint8_t prev = kExpectedMap[0];
    for (int i = 0; i < log.n; ++i) {
        CHECK_EQ(log.bits[i], kExpectedMap[(i + 1) % 6]);  // up = state + 1
        const int changed = popcount4(static_cast<uint8_t>(prev ^ log.bits[i]));
        CHECK(changed == 1 || changed == 2);
        CHECK(some_coil_energized(log.bits[i]));
        CHECK_EQ(log.pos[i], i + 1);
        prev = log.bits[i];
    }
    // Down walks the same states backwards.
    s.set_target(0);
    StepLog down;
    run(s, 300000, 200000, &down);
    CHECK_EQ(down.n, 13);
    int state = 13 % 6;
    for (int i = 0; i < down.n; ++i) {
        state = (state + 5) % 6;
        CHECK_EQ(down.bits[i], kExpectedMap[state]);
        const int changed = popcount4(static_cast<uint8_t>(prev ^ down.bits[i]));
        CHECK(changed == 1 || changed == 2);
        prev = down.bits[i];
    }
    CHECK_EQ(s.position(), 0);
    CHECK_EQ(s.coil_bits(), kExpectedMap[0]);
}

TEST(moves_to_target_and_stops) {
    X27Stepper s(945, 1800.0f);
    s.set_target(300);
    StepLog log;
    uint32_t t = run(s, 0, 1000000, &log);
    CHECK_EQ(s.position(), 300);
    CHECK_EQ(log.n, 300);
    CHECK(!s.moving());
    // Positions strictly increase by one: no overshoot.
    for (int i = 0; i < log.n; ++i) CHECK_EQ(log.pos[i], i + 1);
    // Stays put.
    StepLog after;
    run(s, t, 100000, &after);
    CHECK_EQ(after.n, 0);
    // A move of a single step works too.
    s.set_target(301);
    run(s, t + 200000, 100000, &after);
    CHECK_EQ(after.n, 1);
    CHECK_EQ(s.position(), 301);
}

TEST(target_clamped_to_travel) {
    X27Stepper s(945, 1800.0f);
    s.set_target(5000);
    CHECK_EQ(s.target(), 945);
    s.set_target(-3);
    CHECK_EQ(s.target(), 0);
    s.set_position(2000);
    CHECK_EQ(s.position(), 945);
}

TEST(never_exceeds_max_step_rate) {
    const float rates[] = {1800.0f, 600.0f, 333.0f};
    for (float rate : rates) {
        X27Stepper s(945, rate);
        const uint32_t min_us = s.min_step_interval_us();
        CHECK(1000000.0 / min_us <= rate);
        // Long move with fine-grained updates.
        s.set_target(900);
        StepLog log;
        uint32_t t = run(s, 0, 4000000, &log, 1);
        CHECK_EQ(s.position(), 900);
        check_min_interval(log, min_us);
        // Reaches full speed in the middle of a long move.
        uint32_t fastest = 0xFFFFFFFFu;
        for (int i = 1; i < log.n; ++i) {
            const uint32_t d = log.t[i] - log.t[i - 1];
            if (d < fastest) fastest = d;
        }
        CHECK(fastest <= min_us + 1);
        // Back and forth with target changes every 7 ms (like a live needle).
        StepLog wiggle;
        int32_t target = 500;
        for (int k = 0; k < 200; ++k) {
            target = (target * 37 + 101) % 946;
            s.set_target(target);
            t = run(s, t, 7000, &wiggle, 3);
        }
        check_min_interval(wiggle, min_us);
    }
}

TEST(late_updates_do_not_burst) {
    X27Stepper s(945, 1800.0f);
    s.set_target(900);
    StepLog log;
    // Called only every 5 ms: one step per call at most, never a catch-up burst.
    run(s, 0, 500000, &log, 5000);
    CHECK_EQ(log.n, 101);  // one per call (calls at 0, 5000, ..., 500000)
    check_min_interval(log, 5000);
}

TEST(homing_drives_total_plus_overshoot_ccw_then_zero) {
    X27Stepper s(945, 1800.0f);
    s.set_position(400);
    s.set_target(400);
    s.begin_home(30);
    CHECK(s.homing());
    CHECK_EQ(s.target(), 0);
    s.set_target(120);  // queued for after homing
    StepLog log;
    uint32_t t = run(s, 0, 2000000, &log);
    CHECK(!s.homing());
    CHECK_EQ(log.n, 945 + 30 + 120);
    // The first 975 steps all go down the state sequence (CCW), regardless of position.
    int state = 0;
    for (int i = 0; i < 975 && i < log.n; ++i) {
        state = (state + 5) % 6;
        CHECK_EQ(log.bits[i], kExpectedMap[state]);
    }
    CHECK_EQ(log.pos[974], 0);  // zeroed when homing ends
    // Homing runs at the constant homing rate.
    for (int i = 1; i < 975; ++i) CHECK(static_cast<uint32_t>(log.t[i] - log.t[i - 1]) >= s.home_step_interval_us());
    CHECK_EQ(s.position(), 120);
    check_min_interval(log, s.min_step_interval_us());

    // Homing from a fresh stepper with no overshoot.
    X27Stepper z(100, 1800.0f);
    z.begin_home(0);
    StepLog zl;
    run(z, t, 500000, &zl);
    CHECK_EQ(zl.n, 100);
    CHECK_EQ(z.position(), 0);
    CHECK(!z.moving());
}

TEST(direction_reversal_mid_move) {
    X27Stepper s(945, 1800.0f);
    s.set_target(800);
    StepLog log;
    uint32_t t = 0;
    // Run until well under way at full speed.
    while (s.position() < 200) {
        if (s.update(t) && log.n < StepLog::kMax) {
            log.t[log.n] = t;
            log.pos[log.n] = s.position();
            log.bits[log.n] = s.coil_bits();
            ++log.n;
        }
        t += 10;
    }
    const int32_t at_reverse = s.position();
    s.set_target(50);
    t = run(s, t, 2000000, &log);
    CHECK_EQ(s.position(), 50);
    CHECK(!s.moving());
    // Find the turnaround: it brakes (keeps going up a little), then comes back down.
    int32_t peak = 0;
    int peak_i = 0;
    for (int i = 0; i < log.n; ++i) {
        if (log.pos[i] > peak) {
            peak = log.pos[i];
            peak_i = i;
        }
    }
    CHECK(peak > at_reverse);                                    // braked rather than slamming into reverse
    CHECK(peak - at_reverse <= X27Stepper::kRamp[X27Stepper::kRampRows - 1][0]);  // bounded overrun
    // The first step in the new direction starts from rest (slow ramp-start delay).
    CHECK(peak_i + 1 < log.n);
    CHECK_EQ(log.pos[peak_i + 1], peak - 1);
    CHECK(static_cast<uint32_t>(log.t[peak_i + 1] - log.t[peak_i]) >= X27Stepper::kRamp[0][1]);
    // Monotonic up to the peak, monotonic down after it.
    for (int i = 1; i <= peak_i; ++i) CHECK_EQ(log.pos[i], log.pos[i - 1] + 1);
    for (int i = peak_i + 1; i < log.n; ++i) CHECK_EQ(log.pos[i], log.pos[i - 1] - 1);
    check_min_interval(log, s.min_step_interval_us());
    // The coil sequence stays a valid 6-state walk across the reversal.
    for (int i = 1; i < log.n; ++i) {
        const int changed = popcount4(static_cast<uint8_t>(log.bits[i] ^ log.bits[i - 1]));
        CHECK(changed == 1 || changed == 2);
    }
}

TEST(reversal_next_to_end_stays_in_range) {
    X27Stepper s(945, 1800.0f);
    s.set_position(930);
    s.set_target(945);
    uint32_t t = 0;
    for (int i = 0; i < 6; ++i) {  // a few steps toward the top
        while (!s.update(t)) t += 10;
    }
    s.set_target(0);
    StepLog log;
    run(s, t, 2000000, &log);
    for (int i = 0; i < log.n; ++i) CHECK(log.pos[i] >= 0 && log.pos[i] <= 945);
    CHECK_EQ(s.position(), 0);
}

TEST(micros_wraparound) {
    X27Stepper s(945, 1800.0f);
    s.set_target(400);
    StepLog log;
    run(s, 0xFFFF0000u, 1000000, &log);  // crosses 2^32 after ~65 ms
    CHECK_EQ(s.position(), 400);
    check_min_interval(log, s.min_step_interval_us());
}

// Regression: a target that moves toward a needle already in motion used to make the
// needle stop dead at mid-ramp speed (a missed-step risk). It must never stop from
// faster than kMaxStopVel.
TEST(no_hard_stop_when_target_approaches) {
    X27Stepper s(945, 1800.0f);
    s.set_target(600);
    uint32_t t = 0;
    int32_t prev_vel = 0;
    bool reached_speed = false;
    for (int i = 0; i < 200000; ++i, t += 10) {
        // Once at full speed, move the target to just 3 steps ahead of the needle.
        if (!reached_speed && s.velocity() >= 12) {
            reached_speed = true;
            s.set_target(s.position() + 3);
        }
        if (s.update(t)) {
            if (s.velocity() == 0) CHECK(prev_vel <= X27Stepper::kMaxStopVel);
            prev_vel = s.velocity();
        }
        if (reached_speed && !s.moving()) break;
    }
    CHECK(reached_speed);
    CHECK(!s.moving());
    CHECK_EQ(s.position(), s.target());
}

// M2 bring-up changes the rate on a live stepper: position and coil phase carry over,
// and the new limit holds from then on.
TEST(set_max_step_rate_keeps_position_and_phase) {
    X27Stepper s(945, 1800.0f);
    s.set_target(100);
    uint32_t t = run(s, 0, 1000000, nullptr);
    CHECK_EQ(s.position(), 100);
    const uint8_t bits = s.coil_bits();
    s.set_max_step_rate(300.0f);
    CHECK_EQ(s.position(), 100);
    CHECK_EQ(s.coil_bits(), bits);
    CHECK_EQ(s.min_step_interval_us(), 3334u);
    CHECK_EQ(s.home_step_interval_us(), 3334u);  // homing never faster than the max rate
    s.set_target(400);
    StepLog log;
    run(s, t, 3000000, &log);
    CHECK_EQ(s.position(), 400);
    check_min_interval(log, 3334);
    s.set_max_step_rate(1800.0f);
    CHECK_EQ(s.home_step_interval_us(), X27Stepper::kHomeStepDelayUs);
}
