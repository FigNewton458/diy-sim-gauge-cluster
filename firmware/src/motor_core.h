// Needles on core 1.
//
// Why a second core: a full OLED frame over I2C at 400 kHz blocks core 0 for
// ~25 ms. At up to 1800 steps/s that would freeze the needles for ~45 steps
// every redraw. So core 1 owns both needle models (lag/slew) and both steppers
// and does nothing else, while core 0 handles serial, LEDs, OLED and states.
//
// Shared state (see motor_core.cpp): plain 32-bit volatile words, each written by
// exactly one core. Aligned 32-bit loads/stores are single-copy atomic on the
// RP2040's Cortex-M0+ and the RP2350's Cortex-M33, and each value is meaningful on its own (no multi-word
// invariants), so no lock is needed. A barrier (__sync_synchronize = DMB) orders
// the "home done" handshake.
#ifndef MOTOR_CORE_H
#define MOTOR_CORE_H

#include <stdint.h>

namespace motor_core {

enum Needle : uint8_t { SPEEDO = 0, TACH = 1, NEEDLE_COUNT = 2 };

// ---- called from core 0 ----

// Needle target in degrees from the zero stop (0..sweep). Ignored while homing.
void set_target_deg(Needle n, float deg);
// Current model angle in degrees (where the needle is heading, before step limits).
float angle_deg(Needle n);
// Where the physical needle actually is: the stepper position in degrees. It can trail
// angle_deg() while the stepper ramps. Use this to decide a move has finished.
float needle_deg(Needle n);
// Start homing both needles (drive CCW into the stop, then position = 0).
void request_home();
// True once the most recent request_home() has finished.
bool home_done();

// ---- called from core 1 (setup1/loop1 in main.cpp) ----
void core1_setup();
void core1_loop();

}  // namespace motor_core

#endif  // MOTOR_CORE_H
