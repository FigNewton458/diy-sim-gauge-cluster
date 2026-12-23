#include <gauge_core/x27_stepper.h>

namespace gauge_core {

// See the header for the source (SwitecX25 stateMap) and what is UNVERIFIED.
static const uint8_t kStateMap[6] = {0x9, 0x1, 0x7, 0x6, 0xE, 0x8};

// {vel upper bound, delay us}. Starts at ~333 Hz from rest and reaches the configured
// max step rate after 12 steps (~4 degrees at 945 steps / 315 deg). Shape borrowed from
// SwitecX25's defaultAccelTable ({20,3000},{50,1500},{100,1000},{150,800},{300,600}),
// shortened so the needle tracks the needle model's target closely. UNVERIFIED: tune
// in M2 if the motor misses steps when starting or reversing.
const uint16_t X27Stepper::kRamp[X27Stepper::kRampRows][2] = {
    {1, 3000}, {2, 2000}, {3, 1500}, {4, 1200}, {6, 1000}, {8, 800}, {10, 650}, {12, 0},
};

static uint32_t ceil_period_us(float rate_hz) {
    if (rate_hz <= 0.0f) return 1000000u;
    const float us = 1000000.0f / rate_hz;
    uint32_t whole = static_cast<uint32_t>(us);
    if (static_cast<float>(whole) < us) ++whole;
    return whole == 0 ? 1u : whole;
}

X27Stepper::X27Stepper(int32_t total_steps, float max_step_rate_hz)
    : total_steps_(total_steps > 0 ? total_steps : 1), min_delay_us_(ceil_period_us(max_step_rate_hz)) {
    home_delay_us_ = kHomeStepDelayUs > min_delay_us_ ? kHomeStepDelayUs : min_delay_us_;
}

void X27Stepper::set_max_step_rate(float max_step_rate_hz) {
    min_delay_us_ = ceil_period_us(max_step_rate_hz);
    home_delay_us_ = kHomeStepDelayUs > min_delay_us_ ? kHomeStepDelayUs : min_delay_us_;
}

void X27Stepper::set_target(int32_t step) {
    if (step < 0) step = 0;
    if (step > total_steps_) step = total_steps_;
    target_ = step;
}

uint8_t X27Stepper::coil_bits() const { return kStateMap[state_]; }

void X27Stepper::step_state(int dir) {
    state_ = static_cast<uint8_t>(dir > 0 ? (state_ + 1) % 6 : (state_ + 5) % 6);
}

uint32_t X27Stepper::delay_for_vel(int32_t vel) const {
    for (int i = 0; i < kRampRows; ++i) {
        if (vel <= kRamp[i][0]) {
            const uint32_t d = kRamp[i][1];
            return d > min_delay_us_ ? d : min_delay_us_;
        }
    }
    return min_delay_us_;
}

void X27Stepper::begin_home(int32_t overshoot_steps) {
    if (overshoot_steps < 0) overshoot_steps = 0;
    home_steps_left_ = total_steps_ + overshoot_steps;
    target_ = 0;
    vel_ = 0;
    dir_ = 0;
    // Wait at least one homing interval after any previous step.
    if (delay_us_ < home_delay_us_) delay_us_ = home_delay_us_;
}

void X27Stepper::set_position(int32_t step) {
    if (step < 0) step = 0;
    if (step > total_steps_) step = total_steps_;
    position_ = step;
    home_steps_left_ = 0;
    vel_ = 0;
    dir_ = 0;
}

bool X27Stepper::update(uint32_t now_us) {
    const bool due = !stepped_once_ || static_cast<uint32_t>(now_us - last_step_us_) >= delay_us_;

    if (home_steps_left_ > 0) {
        if (!due) return false;
        step_state(-1);
        stepped_once_ = true;
        last_step_us_ = now_us;
        delay_us_ = home_delay_us_;
        if (--home_steps_left_ == 0) {
            position_ = 0;
            vel_ = 0;
            dir_ = 0;
            // Restart from rest: a ramp-start delay before the first normal step.
            delay_us_ = delay_for_vel(0) > home_delay_us_ ? delay_for_vel(0) : home_delay_us_;
        }
        return true;
    }

    if (position_ == target_ && vel_ == 0) {
        dir_ = 0;
        return false;
    }
    if (!due) return false;

    if (vel_ == 0) {
        dir_ = position_ < target_ ? 1 : -1;
        vel_ = 1;
    }
    // Never run past either end of the travel (only possible while braking after a
    // reversal right next to an end). Stop there; the next update turns around.
    if ((dir_ > 0 && position_ >= total_steps_) || (dir_ < 0 && position_ <= 0)) {
        vel_ = 0;
        dir_ = 0;
        return false;
    }

    position_ += dir_;
    step_state(dir_);

    const int32_t delta = dir_ > 0 ? target_ - position_ : position_ - target_;
    const int32_t max_vel = kRamp[kRampRows - 1][0];
    if (delta > 0) {
        if (delta < vel_) {
            --vel_;  // decelerate into the target
        } else if (vel_ < max_vel) {
            ++vel_;  // accelerate
        }
    } else if (delta == 0 && vel_ <= kMaxStopVel) {
        vel_ = 0;  // arrived slowly enough to stop
    } else {
        --vel_;  // overshot, or arrived too fast: brake past the target, then turn back
    }
    if (vel_ == 0) dir_ = 0;

    stepped_once_ = true;
    last_step_us_ = now_us;
    delay_us_ = delay_for_vel(vel_);
    return true;
}

}  // namespace gauge_core
