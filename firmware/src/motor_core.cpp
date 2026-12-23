#include "motor_core.h"

#include <Arduino.h>
#include <hardware/gpio.h>

#include <gauge_config.h>
#include <gauge_core/needle_model.h>
#include <gauge_core/x27_stepper.h>

#include "pins.h"

namespace motor_core {
namespace {

using namespace gauge_config;

// Needle model update period on core 1. The model is frame-rate independent
// (it uses the measured dt), so this only sets how finely targets are refreshed.
// 1 ms is finer than the fastest step interval (~556 us at 1800 Hz is the only
// thing finer, and the stepper handles that itself).
constexpr uint32_t MODEL_PERIOD_US = 1000;

// ---- shared state (32-bit words, one writer each) ----
volatile float g_target_deg[NEEDLE_COUNT] = {0, 0};  // writer: core 0
volatile float g_angle_deg[NEEDLE_COUNT] = {0, 0};   // writer: core 1
volatile float g_needle_deg[NEEDLE_COUNT] = {0, 0};  // writer: core 1 (stepper position)
volatile uint32_t g_home_req = 0;                     // writer: core 0
volatile uint32_t g_home_done = 0;                    // writer: core 1

// ---- core 1 private state ----
struct Channel {
  const uint8_t* pins;
  uint32_t mask;  // GPIO mask of the 4 pins
  NeedleModel model;
  X27Stepper stepper;
  uint8_t last_bits;
};

Channel make_channel(const uint8_t* p) {
  uint32_t mask = 0;
  for (int i = 0; i < 4; ++i) mask |= 1u << p[i];
  return Channel{p, mask, NeedleModel(NeedleParams::from_config()),
                 X27Stepper(MOTOR_TOTAL_STEPS, NEEDLE_MAX_STEP_RATE_HZ), 0xFF};
}

Channel g_ch[NEEDLE_COUNT] = {make_channel(pins::SPEEDO), make_channel(pins::TACH)};
uint32_t g_home_handled = 0;
bool g_homing = false;
uint32_t g_last_model_us = 0;

// All four inputs change in one register write, so the driver never sees a
// half-updated pattern.
void write_coils(Channel& c) {
  const uint8_t bits = c.stepper.coil_bits();
  if (bits == c.last_bits) return;
  uint32_t value = 0;
  for (int i = 0; i < 4; ++i)
    if (bits & (1u << i)) value |= 1u << c.pins[i];
  gpio_put_masked(c.mask, value);
  c.last_bits = bits;
}

}  // namespace

void set_target_deg(Needle n, float deg) { g_target_deg[n] = deg; }
float angle_deg(Needle n) { return g_angle_deg[n]; }
float needle_deg(Needle n) { return g_needle_deg[n]; }

void request_home() {
  __sync_synchronize();
  g_home_req = g_home_req + 1;
}

bool home_done() {
  const bool done = g_home_done == g_home_req;
  __sync_synchronize();
  return done;
}

void core1_setup() {
  for (Channel& c : g_ch) {
    for (int i = 0; i < 4; ++i) {
      gpio_init(c.pins[i]);
      gpio_set_dir(c.pins[i], GPIO_OUT);
    }
    write_coils(c);  // energize the initial state so the rotor holds
  }
  g_last_model_us = micros();
}

void core1_loop() {
  const uint32_t now = micros();

  // New homing request from core 0?
  const uint32_t req = g_home_req;
  if (req != g_home_handled) {
    __sync_synchronize();
    g_home_handled = req;
    for (Channel& c : g_ch) {
      c.stepper.begin_home(MOTOR_HOME_OVERSHOOT_STEPS);
      c.model.reset(0);
    }
    g_homing = true;
  }

  if (g_homing) {
    bool any = false;
    for (Channel& c : g_ch) any |= c.stepper.homing();
    if (!any) {
      for (int n = 0; n < NEEDLE_COUNT; ++n) {
        g_ch[n].model.reset(0);
        g_angle_deg[n] = 0;
      }
      g_homing = false;
      g_last_model_us = now;
      __sync_synchronize();
      g_home_done = g_home_handled;
    }
  } else if (now - g_last_model_us >= MODEL_PERIOD_US) {
    const float dt = (now - g_last_model_us) * 1e-6f;
    g_last_model_us = now;
    for (int n = 0; n < NEEDLE_COUNT; ++n) {
      Channel& c = g_ch[n];
      g_angle_deg[n] = c.model.step(g_target_deg[n], dt);
      c.stepper.set_target(c.model.target_steps());
    }
  }

  for (int n = 0; n < NEEDLE_COUNT; ++n) {
    Channel& c = g_ch[n];
    if (c.stepper.update(now)) {
      write_coils(c);
      g_needle_deg[n] = c.stepper.position() * (MOTOR_TOTAL_TRAVEL_DEG / MOTOR_TOTAL_STEPS);
    }
  }
}

}  // namespace motor_core
