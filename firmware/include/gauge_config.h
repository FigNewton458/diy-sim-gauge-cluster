// GENERATED, do not edit.
// Edit config/gauge.json and run: .venv/Scripts/python.exe tools/gen_firmware_config.py
// Behavior is specified in docs/gauge_model.md.
#ifndef GAUGE_CONFIG_H
#define GAUGE_CONFIG_H

#include <stdint.h>

namespace gauge_config {

// speedo
constexpr float SPEEDO_MIN = 0.0f;
constexpr float SPEEDO_MAX = 250.0f;
constexpr float SPEEDO_SWEEP_DEG = 270.0f;

// tach
constexpr float TACH_MIN = 0.0f;
constexpr float TACH_MAX = 12000.0f;
constexpr float TACH_SWEEP_DEG = 270.0f;

// tach_scaling
constexpr double TACH_SCALE_THRESHOLD_RPM = 12500.0;
constexpr double TACH_HIGH_RPM_FACTOR = 0.5;

// shift_light
constexpr double SHIFT_FALLBACK_FRAC = 0.85;

// peg_wiggle
constexpr float PEG_WIGGLE_AMPLITUDE_DEG = 4.0f;
constexpr float PEG_WIGGLE_HZ = 3.0f;

// needle
constexpr float NEEDLE_LAG_TAU_S = 0.08f;
constexpr float NEEDLE_MAX_SLEW_DEG_PER_S = 600.0f;
constexpr float NEEDLE_MAX_STEP_RATE_HZ = 1200.0f;

// motor
constexpr int32_t MOTOR_TOTAL_STEPS = 945;
constexpr float MOTOR_TOTAL_TRAVEL_DEG = 315.0f;
constexpr int32_t MOTOR_HOME_OVERSHOOT_STEPS = 30;

// redline
constexpr double REDLINE_ZONE_START_OFFSET_RPM = 0.0;
constexpr double REDLINE_SHIFT_FLASH_PCT = 0.97;
constexpr double REDLINE_SHIFT_FLASH_HZ = 8.0;

// led_ring
constexpr uint8_t LED_COUNT = 24u;
constexpr uint8_t LED_FIRST_INDEX = 9u;
constexpr uint8_t LED_ARC_COUNT = 18u;
constexpr uint8_t LED_BASE_BRIGHTNESS = 2u;
constexpr uint8_t LED_LIT_BRIGHTNESS = 12u;
constexpr uint8_t LED_YELLOW_COUNT = 3u;

// boot
constexpr uint32_t BOOT_ANIM_MS = 2400u;

// oled
constexpr uint32_t OLED_UPSHIFT_FLASH_MS = 250u;
constexpr uint32_t OLED_DOWNSHIFT_FLASH_MS = 100u;
constexpr double OLED_SHIFT_NEUTRAL_MIN_MPH = 5.0;
constexpr uint32_t OLED_SHIFT_NEUTRAL_MAX_MS = 1000u;

// serial
constexpr uint32_t SERIAL_BAUD = 115200u;
constexpr float SERIAL_NO_SIGNAL_TIMEOUT_S = 1.0f;

}  // namespace gauge_config

#endif  // GAUGE_CONFIG_H
