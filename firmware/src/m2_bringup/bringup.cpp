// Milestone 2 bring-up firmware: one X27 (tach pins by default, 'motor speedo' to switch), the LED ring, and
// the onboard LED. Driven by typed commands over USB serial (tools/serial_monitor.py).
// Build/flash: pio run -e m2_bringup -t upload. Wiring and the test steps: docs/wiring.md.
//
// It answers the M2 questions:
//   - does the motor turn, and which way (goto / step)
//   - total travel in steps (home, then goto past 945 until the needle stops)
//   - fastest reliable step rate and missed steps (rate + sweep + the mark test)
//   - does the ring work on 3.3 V data, which LED is number 0, which way they count
//     (ring, led N, chase)
//   - does the OLED answer on I2C, and at which address (i2c)
//
// Single core, no OLED drawing. Nothing blocks the stepper, except the i2c scan
// (a few ms; run it with the needle still).
#include <Arduino.h>
#include <hardware/gpio.h>
#include <stdlib.h>
#include <string.h>

#include <Adafruit_NeoPixel.h>
#include <Wire.h>

#include <gauge_config.h>
#include <gauge_core/x27_stepper.h>

#include "../pins.h"

using gauge_config::LED_COUNT;
using gauge_config::MOTOR_HOME_OVERSHOOT_STEPS;
using gauge_config::MOTOR_TOTAL_STEPS;
using gauge_config::NEEDLE_MAX_STEP_RATE_HZ;

namespace {

// Lets goto/step go past the configured travel, to find where the real stop is.
constexpr int32_t kMeasureLimit = 1200;
// Ring test brightness. 24 LEDs at full white would pull ~1.4 A from USB; this is ~10%.
constexpr uint8_t kRingLevel = 24;

X27Stepper stepper(kMeasureLimit, NEEDLE_MAX_STEP_RATE_HZ);
Adafruit_NeoPixel ring(LED_COUNT, pins::LED_DATA, NEO_GRB + NEO_KHZ800);

// Which driver's four inputs the stepper drives ('motor speedo|tach'). The other set is held low.
const uint8_t* motor_pins = pins::TACH;
uint32_t coil_mask = 0;
uint8_t last_bits = 0xFF;
bool coils_on = true;
float rate_hz = NEEDLE_MAX_STEP_RATE_HZ;

int sweeps_left = 0;      // sweep: remaining 0 -> top -> 0 cycles
int32_t sweep_top = MOTOR_TOTAL_STEPS;
bool was_moving = false;

bool chasing = false;     // chase: one LED walking up the index order
int chase_led = 0;
uint32_t chase_next_ms = 0;

char line[64];
size_t line_len = 0;

void write_coils() {
    const uint8_t bits = coils_on ? stepper.coil_bits() : 0;
    if (bits == last_bits) return;
    uint32_t value = 0;
    for (int i = 0; i < 4; ++i)
        if (bits & (1u << i)) value |= 1u << motor_pins[i];
    gpio_put_masked(coil_mask, value);  // all four inputs change together
    last_bits = bits;
}

void select_motor(const uint8_t* p) {
    gpio_put_masked(coil_mask, 0);  // old driver's inputs low before switching
    motor_pins = p;
    coil_mask = 0;
    for (int i = 0; i < 4; ++i) coil_mask |= 1u << motor_pins[i];
    last_bits = 0xFF;
}

void ring_fill(uint8_t r, uint8_t g, uint8_t b) {
    chasing = false;
    for (int i = 0; i < LED_COUNT; ++i) ring.setPixelColor(i, r, g, b);
    ring.show();
}

void ring_one(int n) {
    ring.clear();
    ring.setPixelColor(n, kRingLevel, kRingLevel, kRingLevel);
    ring.show();
}

// Reads SDA/SCL with the Pico's pull-ups off first: an idle I2C line is held high by the
// module's own pull-ups, so a low line means the module is unpowered, unwired, or shorted.
void i2c_scan() {
    pinMode(pins::OLED_SDA, INPUT);
    pinMode(pins::OLED_SCL, INPUT);
    delay(2);
    const int sda = digitalRead(pins::OLED_SDA), scl = digitalRead(pins::OLED_SCL);
    Serial.printf("idle lines: SDA (GP%d) %s, SCL (GP%d) %s\n", pins::OLED_SDA,
                  sda ? "high (ok)" : "LOW", pins::OLED_SCL, scl ? "high (ok)" : "LOW");
    if (!sda || !scl)
        Serial.println("  a LOW line: check the module's VCC (3V3) and GND, then that wire");

    Wire.setSDA(pins::OLED_SDA);
    Wire.setSCL(pins::OLED_SCL);
    Wire.begin();
    Wire.setClock(100000);
    int found = 0;
    for (uint8_t addr = 0x08; addr < 0x78; ++addr) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() == 0) {
            Serial.printf("  device at 0x%02X%s\n", addr,
                          addr == 0x3C || addr == 0x3D ? " (an OLED address)" : "");
            ++found;
        }
    }
    Wire.end();
    if (!found) Serial.println("  no devices: SDA/SCL swapped, a loose wire, or no power to the module");
}

void print_status() {
    Serial.printf("%s  pos %ld  target %ld  rate %ld Hz  coils %s%s%s\n",
                  motor_pins == pins::TACH ? "tach" : "speedo", (long)stepper.position(),
                  (long)stepper.target(), (long)rate_hz, coils_on ? "on" : "OFF",
                  stepper.homing() ? "  (homing)" : "", sweeps_left ? "  (sweeping)" : "");
}

void print_help() {
    Serial.println(
        "M2 bring-up commands:\n"
        "  motor tach|speedo  which driver to drive (default tach, GP14-17; speedo GP10-13)\n"
        "  home         drive into the zero stop, then position = 0\n"
        "  goto N        move to step N (0..1200; the real stop is near 945)\n"
        "  step N        move N steps (negative = back toward zero)\n"
        "  sweep [n]     n full sweeps 0 -> top -> 0 (default 1); 'sweep 0' stops\n"
        "  top N         top of the sweep (default 945)\n"
        "  rate HZ       max step rate (default 1800 = 600 deg/s)\n"
        "  zero          call the current position 0 (no motion)\n"
        "  off / on      coils off (all inputs low) / back on\n"
        "  status        position, target, rate\n"
        "  ring red|green|blue|white|off\n"
        "  led N         light only LED N (0..23)\n"
        "  chase         one LED walks 0, 1, 2, ... (shows where 0 is and the direction)\n"
        "  i2c           scan the OLED bus (GP4/GP5) and list what answers\n"
        "  help");
}

void handle(char* cmd) {
    char* arg = strchr(cmd, ' ');
    if (arg) *arg++ = '\0';
    const long n = arg ? strtol(arg, nullptr, 10) : 0;

    if (!strcmp(cmd, "help")) {
        print_help();
    } else if (!strcmp(cmd, "status")) {
        print_status();
    } else if (!strcmp(cmd, "motor") && arg && (!strcmp(arg, "tach") || !strcmp(arg, "speedo"))) {
        sweeps_left = 0;
        stepper.set_target(stepper.position());
        select_motor(!strcmp(arg, "tach") ? pins::TACH : pins::SPEEDO);
        Serial.printf("motor %s (GP%d-GP%d); 'home' before trusting position\n", arg, motor_pins[0],
                      motor_pins[3]);
    } else if (!strcmp(cmd, "home")) {
        sweeps_left = 0;
        coils_on = true;
        stepper.begin_home(MOTOR_HOME_OVERSHOOT_STEPS);
        Serial.printf("homing: %ld steps toward zero\n", (long)(kMeasureLimit + MOTOR_HOME_OVERSHOOT_STEPS));
    } else if (!strcmp(cmd, "goto") && arg) {
        coils_on = true;
        stepper.set_target(n);
        Serial.printf("goto %ld\n", (long)stepper.target());
    } else if (!strcmp(cmd, "step") && arg) {
        coils_on = true;
        stepper.set_target(stepper.position() + n);
        Serial.printf("goto %ld\n", (long)stepper.target());
    } else if (!strcmp(cmd, "sweep")) {
        coils_on = true;
        sweeps_left = arg ? (int)n : 1;
        if (sweeps_left > 0) stepper.set_target(stepper.position() == sweep_top ? 0 : sweep_top);
        Serial.printf("sweeping %d time(s) 0 -> %ld -> 0\n", sweeps_left, (long)sweep_top);
    } else if (!strcmp(cmd, "top") && arg && n > 0 && n <= kMeasureLimit) {
        sweep_top = n;
        Serial.printf("sweep top %ld\n", (long)sweep_top);
    } else if (!strcmp(cmd, "rate") && arg && n >= 50 && n <= 5000) {
        rate_hz = (float)n;
        stepper.set_max_step_rate(rate_hz);
        Serial.printf("rate %ld Hz (%ld deg/s)\n", (long)rate_hz, (long)(rate_hz / 3.0f));
    } else if (!strcmp(cmd, "zero")) {
        stepper.set_position(0);
        stepper.set_target(0);
        Serial.println("position = 0");
    } else if (!strcmp(cmd, "off")) {
        sweeps_left = 0;
        stepper.set_target(stepper.position());
        coils_on = false;
        Serial.println("coils off (the needle can be turned by hand now; 'home' before trusting position)");
    } else if (!strcmp(cmd, "on")) {
        coils_on = true;
        Serial.println("coils on");
    } else if (!strcmp(cmd, "ring") && arg) {
        const uint8_t L = kRingLevel;
        if (!strcmp(arg, "red")) ring_fill(L, 0, 0);
        else if (!strcmp(arg, "green")) ring_fill(0, L, 0);
        else if (!strcmp(arg, "blue")) ring_fill(0, 0, L);
        else if (!strcmp(arg, "white")) ring_fill(L, L, L);
        else if (!strcmp(arg, "off")) ring_fill(0, 0, 0);
        else { Serial.println("ring red|green|blue|white|off"); return; }
        Serial.printf("ring %s\n", arg);
    } else if (!strcmp(cmd, "led") && arg && n >= 0 && n < LED_COUNT) {
        chasing = false;
        ring_one((int)n);
        Serial.printf("led %ld\n", n);
    } else if (!strcmp(cmd, "chase")) {
        chasing = true;
        chase_led = 0;
        chase_next_ms = millis();
        Serial.println("chase: 'ring off' stops it");
    } else if (!strcmp(cmd, "i2c")) {
        i2c_scan();
    } else {
        Serial.printf("? '%s' (type help)\n", cmd);
    }
}

void poll_serial() {
    while (Serial.available()) {
        const int c = Serial.read();
        if (c == '\r') continue;
        if (c == '\n') {
            line[line_len] = '\0';
            if (line_len) handle(line);
            line_len = 0;
        } else if (line_len < sizeof(line) - 1) {
            line[line_len++] = (char)c;
        }
    }
}

}  // namespace

void setup() {
    Serial.begin(115200);
    pinMode(LED_BUILTIN, OUTPUT);
    for (int i = 0; i < 4; ++i) {
        pinMode(pins::SPEEDO[i], OUTPUT);
        digitalWrite(pins::SPEEDO[i], LOW);
        pinMode(pins::TACH[i], OUTPUT);
        digitalWrite(pins::TACH[i], LOW);
    }
    select_motor(pins::TACH);
    ring.begin();
    ring.clear();
    ring.show();
    write_coils();
}

void loop() {
    const uint32_t now_ms = millis();
    digitalWrite(LED_BUILTIN, (now_ms / 500) % 2);  // 1 Hz heartbeat: the firmware is running

    // First-connect banner, once the serial monitor opens the port.
    static bool greeted = false;
    if (!greeted && Serial) {
        greeted = true;
        Serial.println("# sim-gauge m2_bringup. Type help.");
    }
    poll_serial();

    if (stepper.update(micros())) write_coils();

    const bool moving = stepper.moving();
    if (was_moving && !moving) {
        if (sweeps_left > 0 && stepper.position() == sweep_top) {
            stepper.set_target(0);
        } else if (sweeps_left > 0 && stepper.position() == 0) {
            if (--sweeps_left > 0) stepper.set_target(sweep_top);
            else Serial.println("sweep done");
        } else {
            print_status();
        }
    }
    was_moving = moving;

    if (chasing && (int32_t)(now_ms - chase_next_ms) >= 0) {
        ring_one(chase_led);
        chase_led = (chase_led + 1) % LED_COUNT;
        chase_next_ms = now_ms + 400;
    }
}
