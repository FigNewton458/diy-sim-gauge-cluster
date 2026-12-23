// Sim gauge cluster firmware (Raspberry Pi Pico, Arduino-Pico core).
//
// Core 0 (setup/loop): USB serial protocol, state machine, LED ring, OLED.
// Core 1 (setup1/loop1): needle models + X27 steppers (src/motor_core.*), so the
//                        slow I2C OLED transfers can never stall the needles.
//
// States:
//   BOOT_HOME   needles driven into the zero stop   } LED ring and OLED play the boot
//   BOOT_SWEEP  needles sweep to full scale and back } animation over BOOT_ANIM_MS
//               (docs/gauge_model.md 3i, 5d); the boot ends when both are done
//   IDLE        no telemetry for > 1 s: needles to 0, LEDs off, "NO SIGNAL"
//   LIVE        needles track telemetry; LED zones + shift flash; gear + mph,
//               gear box flashes briefly on gear changes, and stays inverted
//               through a mid-shift N while moving, capped (GearFlash)
// Nothing in loop() calls delay().
#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>
#include <string.h>

#include <Adafruit_NeoPixel.h>
#include <U8g2lib.h>

#include <gauge_config.h>
#include <gauge_core/game_info.h>
#include <gauge_core/gear_flash.h>
#include <gauge_core/led_model.h>
#include <gauge_core/needle_model.h>
#include <gauge_core/serial_protocol.h>
#include <gauge_ui.h>

#include "motor_core.h"
#include "pins.h"
#include "version.h"

using namespace gauge_config;

// ---------------------------------------------------------------- OLED driver
// Pick the controller with a build flag in platformio.ini. Both are 128x64,
// full-buffer, hardware I2C on Wire (I2C0). Default address 0x3C; if a module
// is strapped to 0x3D, call oled.setI2CAddress(0x3D * 2) before begin().
#if defined(OLED_SH1106) && defined(OLED_SSD1306)
#error "Define only one of OLED_SH1106 / OLED_SSD1306"
#elif defined(OLED_SH1106)
static U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
#elif defined(OLED_SSD1306)
static U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
#else
#error "Define OLED_SH1106 or OLED_SSD1306 in platformio.ini build_flags"
#endif

namespace {

// ---------------------------------------------------------------- timing
constexpr uint32_t LED_PERIOD_MS = 16;        // ~60 Hz
// OLED redraw cap: 20 Hz, measured from the start of one redraw to the start of the
// next, and only when the screen key changes. A full frame is 1 KB over I2C, ~25 ms at
// 400 kHz, during which core 0 blocks; at 20 Hz that leaves >= 25 ms of every 50 ms for
// serial (USB CDC buffers incoming lines meanwhile) and the LED ring. The needles run
// on core 1 and are never affected. 20 Hz (not 15) so a 100 ms downshift flash spans
// about two redraw slots instead of one or two.
constexpr uint32_t OLED_MIN_PERIOD_MS = 50;
constexpr uint32_t I2C_CLOCK_HZ = 400000;     // full frame ~25 ms at 400 kHz
constexpr uint32_t SWEEP_HOLD_MS = 200;       // pause at full scale during the boot sweep
constexpr uint32_t SWEEP_TIMEOUT_MS = 3000;   // safety: never get stuck in a sweep phase
constexpr float SWEEP_DONE_DEG = 0.5f;        // "arrived" tolerance for the sweep
constexpr size_t SERIAL_BYTES_PER_LOOP = 256; // bounded so a flood can't starve the rest

// Boot OLED: the bar sweep takes the first 3/8 of the boot, then the game name (5d).
constexpr uint32_t BOOT_BAR_MS = BOOT_ANIM_MS * 3 / 8;
// The remembered game (5d) lives at the start of the EEPROM emulation (a flash sector).
constexpr size_t EEPROM_BYTES = 256;
constexpr int EEPROM_GAME_ADDR = 0;

// ---------------------------------------------------------------- objects
Adafruit_NeoPixel ring(LED_COUNT, pins::LED_DATA, NEO_GRB + NEO_KHZ800);
LineParser parser;
SignalWatchdog watchdog = SignalWatchdog::from_config();
const LedParams kLed = LedParams::from_config();
gauge_core::GearFlash gear_flash = gauge_core::GearFlash::from_config();

enum class State : uint8_t { BOOT_HOME, BOOT_SWEEP_UP, BOOT_SWEEP_HOLD, BOOT_SWEEP_DOWN, IDLE, LIVE };
State state = State::BOOT_HOME;
uint32_t state_since_ms = 0;

Frame latest = {0, 0, 0, 0, 0, 0, false, 0, 0, 0, false};
uint32_t hellos_answered = 0;
uint32_t games_answered = 0;
uint32_t logos_answered = 0;
uint32_t boot_start_ms = 0;
gauge_core::GameInfo saved_game;  // valid() false until a G line arrives on this Pico

Rgb led_buf[LED_COUNT];
Rgb led_shown[LED_COUNT];
bool led_valid = false;
uint32_t last_led_ms = 0;

struct ScreenKey {
  uint8_t screen;  // 0 splash, 1 no signal, 2 live, 3 boot bar, 4 game name
  int8_t gear;
  int16_t mph;
  uint8_t flash;  // gear-change flash on: part of the key, so its start AND end redraw
  uint8_t drift;
  int8_t hint;    // shift arrow (5c)
  int8_t target;  // downshift target gear, 0 = none
  int16_t bar;    // boot bar position (gauge_ui::boot_bar_pos)
  int16_t up;     // upshift number (5e), tenths of krpm, 0 = none
  int16_t down;   // downshift number (5e), tenths of krpm, 0 = none
  uint32_t logo;  // LineParser::logo_generation(), so a new logo redraws and a repeat frame doesn't
  bool operator==(const ScreenKey& o) const {
    return screen == o.screen && gear == o.gear && mph == o.mph && flash == o.flash &&
           drift == o.drift && hint == o.hint && target == o.target && bar == o.bar &&
           up == o.up && down == o.down && logo == o.logo;
  }
};
ScreenKey shown_screen = {0xFF, 0, 0, 0, 0, 0, 0, 0};
uint32_t last_oled_ms = 0;

void enter(State s, uint32_t now_ms) {
  state = s;
  state_since_ms = now_ms;
  if (s == State::IDLE) gear_flash.reset();  // no signal: forget the gear (next one won't flash)
}

void print_banner() {
  Serial.print("# sim-gauge fw ");
  Serial.println(FW_VERSION);
}

// ---------------------------------------------------------------- remembered game
void load_game() {
  uint8_t rec[gauge_core::kGameRecordBytes];
  for (size_t i = 0; i < sizeof rec; ++i) rec[i] = EEPROM.read(EEPROM_GAME_ADDR + static_cast<int>(i));
  if (!gauge_core::decode_game(rec, saved_game)) saved_game = gauge_core::GameInfo();
}

// Saves only when the game changed, so flash is written once per game switch, not per
// connect. The commit erases a flash sector (tens of ms) and pauses core 1 meanwhile; the
// PC sends G right after H, before telemetry, so the needles are normally at rest.
void save_game(const gauge_core::GameInfo& g) {
  if (saved_game.valid() && saved_game.same_as(g)) return;
  uint8_t rec[gauge_core::kGameRecordBytes];
  gauge_core::encode_game(g, rec);
  for (size_t i = 0; i < sizeof rec; ++i) EEPROM.write(EEPROM_GAME_ADDR + static_cast<int>(i), rec[i]);
  EEPROM.commit();
  saved_game = g;
}

// ---------------------------------------------------------------- serial
void poll_serial(uint32_t now_ms) {
  for (size_t n = 0; n < SERIAL_BYTES_PER_LOOP && Serial.available() > 0; ++n) {
    const char c = static_cast<char>(Serial.read());
    Frame f;
    if (parser.feed(c, f)) {
      latest = f;
      watchdog.frame_received(now_ms);
    }
    // Answer each valid hello exactly once; malformed "H..." lines get no reply.
    if (parser.hello_count() != hellos_answered) {
      hellos_answered = parser.hello_count();
      print_banner();  // the boot banner is usually lost: USB isn't open yet at boot
      Serial.print("# hello ");
      Serial.print(parser.hello_version());
      Serial.println(" ok");
    }
    if (parser.game_count() != games_answered) {
      games_answered = parser.game_count();
      save_game(parser.game());
      Serial.print("# game ");
      Serial.print(saved_game.id);
      Serial.println(" ok");
    }
    if (parser.logo_count() != logos_answered) {
      logos_answered = parser.logo_count();
      Serial.print("# logo ");
      Serial.print(parser.logo().w);
      Serial.print("x");
      Serial.print(parser.logo().h);
      Serial.println(" ok");
    }
  }
}

// ---------------------------------------------------------------- state machine
void update_state(uint32_t now_ms) {
  using motor_core::SPEEDO;
  using motor_core::TACH;
  const bool signal = watchdog.has_signal(now_ms);
  const uint32_t in_state = now_ms - state_since_ms;

  switch (state) {
    case State::BOOT_HOME:
      if (motor_core::home_done()) enter(State::BOOT_SWEEP_UP, now_ms);
      break;
    case State::BOOT_SWEEP_UP:
      motor_core::set_target_deg(SPEEDO, SPEEDO_SWEEP_DEG);
      motor_core::set_target_deg(TACH, TACH_SWEEP_DEG);
      // Judge by the physical needle (stepper position), which trails the model while ramping.
      if ((motor_core::needle_deg(SPEEDO) >= SPEEDO_SWEEP_DEG - SWEEP_DONE_DEG &&
           motor_core::needle_deg(TACH) >= TACH_SWEEP_DEG - SWEEP_DONE_DEG) ||
          in_state > SWEEP_TIMEOUT_MS)
        enter(State::BOOT_SWEEP_HOLD, now_ms);
      break;
    case State::BOOT_SWEEP_HOLD:
      if (in_state >= SWEEP_HOLD_MS) enter(State::BOOT_SWEEP_DOWN, now_ms);
      break;
    case State::BOOT_SWEEP_DOWN:
      motor_core::set_target_deg(SPEEDO, 0);
      motor_core::set_target_deg(TACH, 0);
      // The boot animation is sized to end with the needles (3i): wait for both.
      if (((motor_core::needle_deg(SPEEDO) <= SWEEP_DONE_DEG &&
            motor_core::needle_deg(TACH) <= SWEEP_DONE_DEG) ||
           in_state > SWEEP_TIMEOUT_MS) &&
          now_ms - boot_start_ms >= BOOT_ANIM_MS)
        enter(signal ? State::LIVE : State::IDLE, now_ms);
      break;
    case State::IDLE:
      motor_core::set_target_deg(SPEEDO, 0);
      motor_core::set_target_deg(TACH, 0);
      if (signal) enter(State::LIVE, now_ms);
      break;
    case State::LIVE:
      if (!signal) {
        enter(State::IDLE, now_ms);
        break;
      }
      {
        const double t_s = now_ms * 0.001;  // peg-wiggle phase (docs/gauge_model.md 1b)
        motor_core::set_target_deg(SPEEDO, gauge_core::speedo_target(latest.speed_mph_x10 * 0.1f, t_s));
        const float display_rpm = gauge_core::display_tach_rpm(static_cast<float>(latest.rpm), latest.max_rpm);
        motor_core::set_target_deg(TACH, gauge_core::tach_target(display_rpm, t_s));
      }
      // Every loop, with the latest frame's gear and speed: repeats are no-ops, so this
      // equals feeding each new frame, and it also retires an expired flash. Speed goes in
      // as double mph (x10 / 10.0, correctly rounded) so the shift-N threshold compares
      // exactly like the Python/JS reference (docs/gauge_model.md section 5b).
      gear_flash.update(latest.gear, latest.speed_mph_x10 / 10.0, now_ms);
      break;
  }
}

// ---------------------------------------------------------------- LED ring
// Displayed tach rpm, the ring's reference (shift) rpm, and the shift hint, from the latest
// frame. The arc's zones follow the car's shift rpm (docs/gauge_model.md 3g), half-scaled like
// the needle; max_rpm 0 (no car) keeps the ring off. The hint is the PC's, or the up-only
// fallback for 4/5-field lines. The shift LEDs use it; the OLED arrow does too unless the line
// carries the steady hint, which outlasts the LEDs' timeout (5c).
struct LiveTach {
  double rpm;
  double shift;
  int hint;
};

LiveTach live_tach() {
  const double scale = gauge_core::tach_scale_factor(latest.max_rpm);
  const double shift = latest.max_rpm <= 0 ? 0.0
                       : latest.shift_rpm > 0 ? static_cast<double>(latest.shift_rpm)
                                              : SHIFT_FALLBACK_FRAC * latest.max_rpm;
  const double rpm = gauge_core::display_tach_rpm(static_cast<float>(latest.rpm), latest.max_rpm);
  const int hint = latest.has_hint ? latest.shift_hint : gauge_core::fallback_hint(rpm, shift * scale, kLed);
  return {rpm, shift * scale, hint};
}

void update_leds(uint32_t now_ms) {
  if (now_ms - last_led_ms < LED_PERIOD_MS) return;
  last_led_ms = now_ms;
  const double t_s = now_ms * 0.001;

  switch (state) {
    case State::BOOT_HOME:
    case State::BOOT_SWEEP_UP:
    case State::BOOT_SWEEP_HOLD:
    case State::BOOT_SWEEP_DOWN:
      // Self-test (3i): arc fills green, yellow, red; shift LEDs blue then red, one flash each.
      // Holds its last frame if the needles take longer than BOOT_ANIM_MS.
      gauge_core::boot_led_frame(static_cast<int32_t>(now_ms - boot_start_ms),
                                 static_cast<int32_t>(BOOT_ANIM_MS), kLed, led_buf);
      break;
    case State::IDLE:
      led_frame(0, 0, false, t_s, kLed, led_buf);  // all off (docs/gauge_model.md 3d)
      break;
    case State::LIVE: {
      const LiveTach lt = live_tach();
      led_frame(lt.rpm, lt.shift, true, t_s, kLed, led_buf, lt.hint);
      break;
    }
  }

  if (led_valid && memcmp(led_buf, led_shown, sizeof led_buf) == 0) return;
  for (int i = 0; i < LED_COUNT; ++i) ring.setPixelColor(i, led_buf[i].r, led_buf[i].g, led_buf[i].b);
  ring.show();  // ~0.75 ms for 24 LEDs
  memcpy(led_shown, led_buf, sizeof led_buf);
  led_valid = true;
}

// ---------------------------------------------------------------- OLED
void update_oled(uint32_t now_ms) {
  ScreenKey k = {0, 0, 0, 0, 0, 0, 0, 0};
  const uint32_t boot_ms = now_ms - boot_start_ms;
  switch (state) {
    case State::IDLE:
      k.screen = 1;
      k.drift = gauge_ui::no_signal_key(now_ms);
      break;
    case State::LIVE:
      k.screen = 2;
      k.gear = latest.gear;
      k.mph = static_cast<int16_t>(gauge_ui::display_mph(latest.speed_mph_x10));
      k.flash = gear_flash.active(now_ms);
      k.hint = latest.has_steady ? latest.steady_hint : static_cast<int8_t>(live_tach().hint);
      k.target = k.hint >= 0 ? 0 : latest.has_steady ? latest.steady_gear : latest.shift_gear;
      // At the tach needle's scale, because they're read against the needle (5e).
      k.up = gauge_ui::krpm_tenths(latest.up_rpm * gauge_core::tach_scale_factor(latest.max_rpm));
      k.down = gauge_ui::krpm_tenths(latest.down_rpm * gauge_core::tach_scale_factor(latest.max_rpm));
      k.logo = parser.logo_generation();
      break;
    default:  // boot (5d): bar sweep, then the remembered game (the splash on a new Pico)
      if (boot_ms < BOOT_BAR_MS) {
        k.screen = 3;
        k.bar = static_cast<int16_t>(gauge_ui::boot_bar_pos(boot_ms, BOOT_BAR_MS));
      } else {
        k.screen = saved_game.valid() ? 4 : 0;
      }
      break;
  }
  // The bar redraws as fast as I2C allows (~25 ms a frame); everything else at most 20 Hz.
  if (k == shown_screen || (k.screen != 3 && now_ms - last_oled_ms < OLED_MIN_PERIOD_MS)) return;

  switch (k.screen) {
    case 0: gauge_ui::draw_splash(oled, FW_VERSION); break;
    case 1: gauge_ui::draw_no_signal(oled, now_ms); break;
    case 3: gauge_ui::draw_boot_bar(oled, boot_ms, BOOT_BAR_MS); break;
    case 4: gauge_ui::draw_game(oled, saved_game.name); break;
    default:
      gauge_ui::draw_live(oled, latest.gear, latest.speed_mph_x10, k.flash, k.hint, k.target, k.up, k.down,
                          parser.logo().bytes, parser.logo().w, parser.logo().h);
      break;
  }
  oled.sendBuffer();  // blocks core 0 ~25 ms; needles run on core 1
  shown_screen = k;
  last_oled_ms = now_ms;  // period measured start to start (see OLED_MIN_PERIOD_MS)
}

}  // namespace

// ================================================================ core 0
void setup() {
  Serial.begin(SERIAL_BAUD);

  Wire.setSDA(pins::OLED_SDA);
  Wire.setSCL(pins::OLED_SCL);
  oled.setBusClock(I2C_CLOCK_HZ);
  oled.begin();
  oled.clearBuffer();  // blank until the boot bar starts
  oled.sendBuffer();

  EEPROM.begin(EEPROM_BYTES);
  load_game();

  ring.begin();
  ring.clear();
  ring.show();

  print_banner();
  const uint32_t now = millis();
  last_oled_ms = now;
  boot_start_ms = now;
  motor_core::request_home();
  enter(State::BOOT_HOME, now);
}

void loop() {
  const uint32_t now_ms = millis();
  poll_serial(now_ms);
  update_state(now_ms);
  update_leds(now_ms);
  update_oled(now_ms);
}

// ================================================================ core 1
void setup1() { motor_core::core1_setup(); }
void loop1() { motor_core::core1_loop(); }
