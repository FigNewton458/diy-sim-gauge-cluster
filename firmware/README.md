# Firmware (Raspberry Pi Pico)

PlatformIO project for the gauge cluster's Pico. It reads the serial protocol from the PC app (`docs/protocol.md`) and drives two X27.168 needles, the WS2812 LED ring, and the OLED.

All commands below run from the repo root in PowerShell or `cmd`, unless they say otherwise.

## Layout

| Path | What |
|---|---|
| `platformio.ini` | Build setup. Env `pico2` (default) is the v1 firmware for the Pico 2 that the owner bought; `pico` is the same for an original Pico; `m2_bringup` is the milestone 2 test firmware (`src/m2_bringup/`, see `docs/wiring.md`). |
| `include/gauge_config.h` | **Generated** from `config/gauge.json` by `tools/gen_firmware_config.py`. Never hand-edit it. |
| `lib/gauge_core/` | Portable logic with no Arduino code: needle model, LED ring model, X27 stepper driver, serial line parser and no-signal watchdog. Builds for the Pico and on the PC. |
| `lib/gauge_ui/` | OLED screens. |
| `src/` | The Arduino sketch: pins, state machine, hardware I/O. |
| `test/` | PC-side unit tests for `gauge_core`. |

## 1. Install the dev tools (once)

```
.venv\Scripts\pip install -r firmware\requirements-dev.txt
```

This installs PlatformIO (`pio`) and `ziglang` (a self-contained C++ compiler used only for the PC-side tests). The gaming PC needs them only to build and flash there (*2026-11-07: the bench moved to the gaming PC, so they're installed there too*).

The first Pico build downloads the toolchain and the Arduino-Pico core into `%USERPROFILE%\.platformio` (a few hundred MB). If that download ever fails with "Filename too long", see the Windows notes at https://arduino-pico.readthedocs.io/en/latest/platformio.html (enable git and Win32 long paths, then reboot).

## 2. Run the unit tests (no Pico needed)

```
.venv\Scripts\python.exe tools\run_native_tests.py
```

This compiles each `firmware\test\test_*.cpp` with `gauge_core` and runs it. It replays every golden vector in `tests\vectors\*.json`: needle angles must match the Python reference within 0.01°, and LED colors must match exactly. It also tests the serial parser, the watchdog, and the stepper driver. Exit code 0 means everything passed. `-k x27` runs only the files whose name contains `x27`.

The normal `pytest` run also calls this (`pc/tests/test_firmware_native.py`), and skips it on machines without `ziglang`.

PlatformIO's own `pio test -e native` is **not** used: it needs gcc, which we don't install.

## 3. Build

```
cd firmware
..\.venv\Scripts\pio run -e pico2
```

The firmware file ends up at `firmware\.pio\build\pico2\firmware.uf2` (the folder is named after the env).

Don't run two builds at the same time in the same folder; they share `.pio\build` and fail with "can't create ... .o".

### OLED type (compile-time switch)

The OLED isn't bought yet. `platformio.ini` sets `-DOLED_SH1106` (1.3" boards usually use SH1106). If the board turns out to be an SSD1306 (common on 0.96" boards), change that flag to `-DOLED_SSD1306` and rebuild.

### Changing gauge constants

Edit `config\gauge.json`, then regenerate the header and rebuild:

```
.venv\Scripts\python.exe tools\gen_firmware_config.py
```

A pytest test fails if the header is out of date.

## 4. Flash (milestone 2)

- **First time:** hold the Pico's **BOOTSEL** button while you plug in the USB cable, then let go. It shows up as a USB drive (`RP2350` for a Pico 2, `RPI-RP2` for an original Pico). Either drag `firmware.uf2` onto that drive, or run:
  ```
  cd firmware
  ..\.venv\Scripts\pio run -e pico2 -t upload
  ```
- **After that:** `pio run -e pico2 -t upload` normally resets the running Pico into the bootloader by itself, with no button press needed. If it can't find the board, use BOOTSEL again.
- Serial monitor (to see `#` log lines or type protocol lines by hand): `..\.venv\Scripts\pio device monitor` from `firmware\`. Close it before running the PC app, because only one program can open the COM port at a time.

## X27 stepper driver notes (`lib/gauge_core/src/gauge_core/x27_stepper.h`)

- Uses the X27's 6-state drive sequence `0x9, 0x1, 0x7, 0x6, 0xE, 0x8` (bit 0..3 = L293D IN1..IN4), taken from the SwitecX25 library's `stateMap` (clearwater/SwitecX25, BSD-2-Clause). The L293D outputs follow its inputs, so this is the same pattern SwitecX25 writes straight to the motor's pins.
- Non-blocking: call `update(micros())` every loop; it takes at most one step when one is due and returns true when the coil outputs changed.
- Acceleration ramp (firmware only; the browser view doesn't model it): from rest it starts at ~333 steps/s and reaches the configured max step rate after 12 steps. It slows down over the last few steps before the target, and brakes before reversing. No step is ever closer together than `1e6 / max_step_rate_hz` µs.
- Homing (`begin_home`): drives counterclockwise `total_steps + home_overshoot_steps` at a steady 1000 steps/s into the hard stop, then calls that position 0.

## UNVERIFIED until milestone 2 (real hardware)

Everything below is a best guess from datasheets and libraries. M2 checks each one on the bench:

- X27.168 **total steps** and **travel**. The manufacturer datasheet (Juken X27, v1.3, 2011) gives 1/3° per partial step and 315° → **945**, which the config uses; Adafruit's page says "about 600". Measure it.
- From the same datasheet: coil 230–290 Ω, 5 V typical drive (the L293D's drop leaves less), max 600°/s with acceleration (= our 1800 steps/s), start-stop without a ramp only up to 200°/s.
- **Pin-to-coil mapping**: which X27 pins form each coil (measured with the meter in `docs/wiring.md`), and the direction (+1 step = clockwise; if not, swap the two wires of one coil). The TB6612 works with the same bits as the L293D: IN1/IN2 differ → current one way or the other; equal → no current.
- **Max step rate** (1800 steps/s in config) and the **ramp table**: whether the motor keeps up through the L293D's voltage drop on USB 5 V without missing steps.
- **Homing** overshoot and rate.
- **WS2812 data at 3.3 V** without a level shifter.
- **OLED controller** (SH1106 vs SSD1306).
