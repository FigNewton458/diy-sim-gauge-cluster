// Non-blocking driver logic for one X27.168 gauge stepper.
//
// Hardware-agnostic: it never touches GPIO. After update() returns true, the caller
// writes coil_bits() to the four driver inputs:
//     bit0 -> AIN1, bit1 -> AIN2, bit2 -> BIN1, bit3 -> BIN2   (TB6612, the v1 driver)
//     bit0 -> IN1,  bit1 -> IN2,  bit2 -> IN3,  bit3 -> IN4    (L293D, the fallback)
// Either driver's outputs mirror its inputs at motor-supply level (with STBY/PWM or the
// enables held high), so
// this is the same pattern SwitecX25 writes straight to the motor's pins 1..4.
//
// 6-state ("partial step") sequence, from the SwitecX25 library by Guy Carpenter,
// Clearwater Software (BSD-2-Clause), SwitecX25.cpp `stateMap`:
//     https://github.com/clearwater/SwitecX25
//         state  bit3 bit2 bit1 bit0   value
//           0     1    0    0    1     0x9
//           1     0    0    0    1     0x1
//           2     0    1    1    1     0x7
//           3     0    1    1    0     0x6
//           4     1    1    1    0     0xE
//           5     1    0    0    0     0x8
// Stepping up (clockwise, increasing position) advances state + 1 mod 6; stepping
// down goes state + 5 mod 6, as in SwitecX25. Each step changes one or two bits.
// The pattern implies coil A = bits 0/1 (pins 1-2) and coil B = bits 2/3 (pins 3-4):
// with that pairing, coil A goes +,+,0,-,-,0 and coil B goes -,0,+,+,0,- over the six
// states (0 = both ends at the same level, no current), so at least one coil is
// always energized, as the X27/X25 datasheet's 6-state drive requires.
//
// UNVERIFIED until M2 (real hardware):
//   - pin-to-coil mapping: which X27 pins form each coil, and that IN1..IN4 wired to
//     motor pins 1..4 (through OUT1..OUT4) gives this sequence the right polarity.
//     If the needle buzzes or moves backwards, the wiring or bit order is wrong.
//   - that +1 state is clockwise on the X27.168 (if it is CCW, swap the coil pair).
//   - total_steps (945 in config) and the max step rate.
//   - the ramp table below (whether the motor needs it, and how gentle).
//
// Motion: like SwitecX25's advance(), a small velocity counter `vel` (steps travelled
// under acceleration) picks the delay until the next step from a ramp table. From
// rest it starts slow and speeds up over the first ~12 steps; when the remaining
// distance is smaller than vel it slows down again; on a target reversal it slows
// to a stop before turning around. The final row runs at max_step_rate_hz, and no
// delay is ever shorter than 1e6 / max_step_rate_hz (rounded up). The ramp is a
// firmware-only detail: the needle model (and the browser view) assume the needle
// follows target_steps() closely, which holds because the ramp is short.
//
// Timing uses uint32 microseconds with wrap-safe subtraction (micros() wraps after
// about 71 minutes). update() advances at most one step per call, and never bursts to
// catch up when it is called late.
#ifndef GAUGE_CORE_X27_STEPPER_H
#define GAUGE_CORE_X27_STEPPER_H

#include <stdint.h>

namespace gauge_core {

class X27Stepper {
public:
    // Positions run from 0 (zero stop) to total_steps.
    X27Stepper(int32_t total_steps, float max_step_rate_hz);

    // Clamped to 0..total_steps. During homing the target is stored and followed
    // once homing finishes.
    void set_target(int32_t step);
    int32_t position() const { return position_; }
    int32_t target() const { return target_; }

    // Call often (every loop). Takes at most one step, and only when it is due.
    // Returns true if a step was taken (coil_bits() changed).
    bool update(uint32_t now_us);
    uint8_t coil_bits() const;

    // Drive CCW total_steps + overshoot_steps, ignoring the tracked position, into
    // the hard stop at a constant gentle rate; then position = 0. Clears the target
    // to 0 (set_target afterwards to queue a move after homing).
    void begin_home(int32_t overshoot_steps);
    bool homing() const { return home_steps_left_ > 0; }

    // Declare the current position (no motion). Cancels homing and any ramp.
    void set_position(int32_t step);

    // Change the max step rate in place (keeps position and coil phase; M2 bring-up
    // uses it to find the fastest reliable rate). Also re-derives the homing interval.
    void set_max_step_rate(float max_step_rate_hz);

    // True if moving or not yet at the target.
    bool moving() const { return homing() || vel_ != 0 || position_ != target_; }
    int32_t total_steps() const { return total_steps_; }
    // Shortest allowed time between steps: ceil(1e6 / max_step_rate_hz).
    uint32_t min_step_interval_us() const { return min_delay_us_; }
    // Delay used while homing (constant, no ramp).
    uint32_t home_step_interval_us() const { return home_delay_us_; }

    // Ramp table: {vel at or below which this row applies, delay in us}. A delay of 0
    // means "min_step_interval_us()". Exposed for tests and docs.
    static constexpr int kRampRows = 8;
    static const uint16_t kRamp[kRampRows][2];
    static constexpr uint32_t kHomeStepDelayUs = 1000;  // SwitecX25's zero() uses a fixed slow rate too
    // Highest ramp velocity at which the needle may stop dead on reaching its target. If it
    // arrives faster (the target moved toward a needle already in motion), it brakes past
    // the target and comes back, rather than risking missed steps on a hard stop.
    static constexpr int32_t kMaxStopVel = 2;
    int32_t velocity() const { return vel_; }

private:
    void step_state(int dir);
    uint32_t delay_for_vel(int32_t vel) const;

    int32_t total_steps_;
    uint32_t min_delay_us_;
    uint32_t home_delay_us_;

    int32_t position_ = 0;
    int32_t target_ = 0;
    uint8_t state_ = 0;      // index into the 6-state map
    int32_t vel_ = 0;        // steps under acceleration (0 = at rest)
    int8_t dir_ = 0;         // +1 up, -1 down, 0 at rest
    int32_t home_steps_left_ = 0;

    bool stepped_once_ = false;
    uint32_t last_step_us_ = 0;
    uint32_t delay_us_ = 0;  // required time from last_step_us_ to the next step
};

}  // namespace gauge_core

#ifndef GAUGE_CORE_NO_GLOBAL_NAMES
using gauge_core::X27Stepper;
#endif

#endif  // GAUGE_CORE_X27_STEPPER_H
