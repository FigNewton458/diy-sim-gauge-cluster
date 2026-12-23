# Wiring guide

**Diagrams:** open `docs/wiring_diagrams.html` in a browser. It has block wiring diagrams for every step below, the physical pinouts of the Pico 2, L293D and 74AHCT125, and the complete cluster (both needles, ring, OLED) as the last diagram.

Milestone 2 (first flash, one needle, the LED ring) is below. Later milestones add sections. Pin assignments come from `firmware/src/pins.h`; if one changes there, it changes here in the same commit.

**Rules for every step**

1. **Unplug the USB cable before you add, move or remove any wire.** Plug it back in only after the multimeter checks for that step pass.
2. **Never connect a motor wire straight to a Pico pin.** Motors only connect to a driver's outputs.
3. Change one thing at a time, then test it. If something gets hot, smells, or the Pico's light goes out, unplug immediately and undo what you'd just changed.

---

## M2.0 Before you start

### Pico 2 pins used in M2

Physical pin numbers count from **1 at the USB end, down the left side to 20, then up the right side from 21 to 40**, when you look at the top of the board (components side, USB connector pointing up). The `GPn` names are printed on the underside.

| Physical pin | Name | Used for |
|---|---|---|
| 14 | GP10 | motor driver input 1 |
| 15 | GP11 | motor driver input 2 |
| 16 | GP12 | motor driver input 3 |
| 17 | GP13 | motor driver input 4 |
| 18 | GND | ground |
| 29 | GP22 | LED ring data |
| 36 | 3V3 (OUT) | 3.3 V supply out (TB6612 logic only) |
| 38 | GND | ground |
| 40 | VBUS | 5 V straight from USB |

**Do not use pin 39 (VSYS) or pin 37 (3V3_EN).** Pin 37 sits between 3V3 and GND, and grounding it turns the Pico's 3.3 V supply off.

### Breadboard basics (830-point board)

- Each numbered column of 5 holes (a–e) is connected inside. So is each column's other 5 holes (f–j). The gap in the middle separates them.
- The long rails along both edges (marked + red and − blue) run the length of the board. **On some boards the rails are split in the middle.** Check yours: meter on continuity (beep) mode, one probe in a rail hole at each end of the same rail. If it doesn't beep, add a short jumper across the split, on all four rails.
- Chips and the Pico go **across the middle gap**, so each pin has its own column of free holes. A wire "to Pico pin 14" goes into any free hole in the same column as that pin.

### Rails for M2

| Rail | Comes from | Label it with tape |
|---|---|---|
| Top + | Pico pin 40 (VBUS) | **5V** |
| Top − | Pico pin 38 (GND) | GND |
| Bottom + | Pico pin 36 (3V3 OUT) | **3V3** |
| Bottom − | Pico pin 18 (GND), plus one jumper from bottom − to top − | GND |

Mixing up 5V and 3V3 can damage the Pico. Label them before plugging anything in.

### Multimeter settings

| Check | Dial setting |
|---|---|
| Short circuit / connection | continuity (the diode or speaker symbol; it beeps when connected) |
| Coil resistance | Ω, **2000** range |
| Supply voltage | V DC (V with a straight line), **20** range |

A "no beep" check can give one short chirp that stops: that's a capacitor on the board charging from the meter, and it's fine. A **steady** beep means a short.

---

## M2.1 First flash: the Pico on its own

Nothing on the breadboard yet.

1. PlatformIO on this PC, once: `.venv\Scripts\pip install -r firmware\requirements-dev.txt` (from the repo root).
2. Hold the Pico's **BOOTSEL** button, plug in the USB cable, and let go. A drive named `RP2350` appears.
3. Flash the bring-up firmware:
   ```
   cd firmware
   ..\.venv\Scripts\pio run -e m2_bringup -t upload
   ```
4. **Pass:** the Pico's green LED blinks once a second.
5. Open the serial monitor: `.venv\Scripts\python.exe tools\serial_monitor.py` (from the repo root). Type `help`, Enter. **Pass:** it lists the commands. Type `quit` to exit.

If the monitor says "No Pico found", run it with `--list`. If nothing has VID 0x2E8A, try another cable (some are charge-only).

---

## Before the motors and ring arrive (B1–B4)

*Added 2026-11-07: the Adafruit order (motors, ring) is a week behind everything else.* These tests use only parts in hand. Do M2.0 and M2.1 first. B1 and B2 answer the top hardware risk (how much voltage each driver loses) before any motor is at stake. B3 gets the OLED showing the game. B4 is optional.

### B1 Driver test with stand-in coils: TB6612

An X27 coil is a 230–290 Ω resistor as far as voltage goes, so a **220 Ω resistor** (red-red-brown, from the ELEGOO kit) stands in for each coil. 220 is a little heavier than the real coil, so the test is slightly pessimistic.

USB unplugged. Wire the TB6612 exactly as the **M2.3 table**, except the last four rows: instead of the motor,

| From | To |
|---|---|
| TB6612 **A01** | one end of a 220 Ω resistor ("coil A") |
| TB6612 **A02** | the other end of coil A |
| TB6612 **B01** | one end of a second 220 Ω resistor ("coil B") |
| TB6612 **B02** | the other end of coil B |

Then the M2.3 multimeter checks (unplugged, then plugged in), and flash and open the serial monitor as in M2.1.

**Test** (meter on V DC, 20 range, probes straight across a resistor; a minus sign just means the current runs the other way, so write the number without it):
1. Note the **5V rail** voltage.
2. Type `step 1`. Measure across coil A, then coil B. Write both down.
3. Repeat step 2 five more times (six rows in all: that's one full turn of the drive pattern). Some rows read about 0 V on one coil; that's the pattern, not a fault.

**Expect:** each non-zero reading within about 0.2 V of the 5V rail. The resistors get barely warm (about 0.1 W each).

### B2 Same test through the L293D

USB unplugged. Move the four Pico wires and the two resistors from the TB6612 to the L293D, wired as the **M2.5 table** (resistor A across pins 3 and 6, resistor B across pins 11 and 14). Do the M2.5 meter checks, then the same six-row test.

**Expect:** lower readings than B1, perhaps 3–4 V. How much lower is exactly what we want to know.

**Report back** both tables and the 5V rail readings. This doesn't prove the motor will (or won't) skip on the L293D; M2.5 still decides that with the real needle. It tells us how much margin each driver leaves.

Leave the TB6612 on the board when you're done. On Saturday 11/14 (the motors arrive Thu 11/12; bench work is weekends only), M2.3 is the B1 wiring with the motor wires in place of the resistors.

### B3 OLED, then the game on the OLED

The OLED's header pins may come loose in the bag. If so, solder them first: it's the easiest first job. Push the short ends through the board from the front, rest the long ends in the breadboard so they stay straight, and solder each pin from the top (2–3 s per joint, a small cone of solder that wets both the pin and the pad).

**The pin order differs between OLED modules** (some start with GND, some with VCC). Wire by the labels printed on the module, never by position.

USB unplugged:

| OLED pin | To | Notes |
|---|---|---|
| VCC (or VDD) | **3V3** rail | not 5V: the module's pull-ups would put 5 V on Pico pins |
| GND | GND rail | |
| SCL (or SCK) | Pico pin 7 (GP5) | |
| SDA | Pico pin 6 (GP4) | |

**Multimeter, USB unplugged:** 3V3 rail to GND rail: **no beep**. **Plugged in:** 3V3 rail reads **3.2–3.4 V**.

**Flash the real firmware** (not the bring-up one). Close the serial monitor first: only one program can use the port.
```
cd firmware
..\.venv\Scripts\pio run -e pico2 -t upload
```
If upload can't find the Pico, unplug, hold BOOTSEL, plug in, and run it again.

**Pass:** the splash screen, then **NO SIGNAL** after a few seconds. (The firmware runs its boot sweep with no motors attached; nothing moves, which is fine.)

**Then drive it from the PC** (repo root):
1. `run.bat --serial --replay pc\recordings\sample_2026-11-01.fh6rec`: the gear and mph follow the recording, with the shift arrows and the downshift target gear. The gear box flashes white on gear changes.
2. On the gaming PC with FH6 running: double-click `run.bat` (same as `run.bat --serial --web`). The OLED follows the game, and the phone pages (gauges and `/map.html`) work at the same time.

| What you see | Fix |
|---|---|
| Blank screen, firmware otherwise running | re-check SDA/SCL (swapped is the usual mistake), then VCC/GND |
| Picture shifted 2 pixels, or garbled down one edge | it's an SSD1306, not an SH1106: change the build flag in `firmware/platformio.ini` |
| `run.bat --serial` says no Pico found | the serial monitor is still open, or the cable is charge-only |

**Report back:** whether the screen worked first time, and how the gear/mph/arrows look in the live game. This covers the serial half of M3 and the OLED part of M4; only the needle part has to wait.

### B4 Level shifter check (optional, 10 minutes) — dropped 2026-11-16 (owner), not done

*Not needed: the ring runs on 3.3 V data (M2.6). Kept as reference in case it ever flickers.*

Proves one 74AHCT125 works, so it's ready if the ring needs it in M2.6. No Pico involved.

USB unplugged. Place the chip across the middle gap (notch rule as for the L293D) and wire it as the **M2.6 level-shifter table**, except pin 2 (1A) goes to the **3V3 rail** instead of the Pico, and nothing on pin 3 (1Y).

1. Plug in. Pin 3 to GND reads **about 5 V** (4.5 V or more).
2. Unplug, move pin 2's wire to the GND rail, plug in. Pin 3 reads **about 0 V**.

Pass both and the chip turns a 3.3 V "high" into a 5 V one, which is its whole job in M2.6. Take it back off the board afterwards.

---

## M2.2 Prepare the motor (meter, then solder)

The X27's four pins are too thin for a breadboard to grip, so it needs wires soldered on.

**1. Find the two coils with the meter (Ω, 2000 range).** Number the pins 1–4 any way you like (masking-tape flags). Measure all six pairs:

| Pair | Expect |
|---|---|
| Two pairs | **230–290 Ω**: each is a coil |
| The other four | **1** or **OL** (open, no connection) |

Name one coil **A** and the other **B**. Mark the pins **A1, A2, B1, B2** (which end is 1 or 2 doesn't matter yet). If you don't get exactly two pairs in that range, stop and tell Claude the six readings.

**2. Solder a wire to each pin.** Cut four jumper wires in half and use the halves with a male end. Use a different colour for each pin and write down which is which. Avoid red and black, which mean power and ground everywhere else. Keep the iron on each joint only briefly (2–3 s). The datasheet allows 260 °C for 10 s, and these are small pins.

**3. Re-measure from the wire ends.** Same readings as step 1 means the joints are good.

Push the red needle onto the shaft gently, straight down, supporting the motor body so you don't force the gears.

---

## M2.3 One needle through the TB6612 (start here)

Start with the **SparkFun TB6612**, not the L293D. The datasheet's typical motor voltage is 5 V. The TB6612 passes almost the full 5 V to the motor, while the L293D loses 1–2 V, so the TB6612 gives the motor a fair first test. The L293D gets its own test in M2.5.

Place the TB6612 board across the middle gap, away from the Pico. Its pin names are printed on the board; wire by name.

| From | To | Why |
|---|---|---|
| TB6612 **VM** | 5V rail | motor power |
| TB6612 **VCC** | **3V3** rail | logic power |
| TB6612 **GND** (any one) | GND rail | |
| TB6612 **STBY** | 3V3 rail | enables the driver |
| TB6612 **PWMA** | 3V3 rail | channel A always on |
| TB6612 **PWMB** | 3V3 rail | channel B always on |
| Pico pin 14 (GP10) | TB6612 **AIN1** | |
| Pico pin 15 (GP11) | TB6612 **AIN2** | |
| Pico pin 16 (GP12) | TB6612 **BIN1** | |
| Pico pin 17 (GP13) | TB6612 **BIN2** | |
| Motor wire **A1** | TB6612 **A01** | coil A |
| Motor wire **A2** | TB6612 **A02** | coil A |
| Motor wire **B1** | TB6612 **B01** | coil B |
| Motor wire **B2** | TB6612 **B02** | coil B |

**Multimeter, USB unplugged** (continuity mode):
- [ ] 5V rail to GND rail: **no beep**
- [ ] 3V3 rail to GND rail: **no beep**
- [ ] 5V rail to 3V3 rail: **no beep**
- [ ] GND rail top to GND rail bottom: **beep**

**Multimeter, USB plugged in** (V DC, 20 range; black probe on GND):
- [ ] 5V rail: **4.6–5.2 V**
- [ ] 3V3 rail: **3.2–3.4 V**

If any check fails, unplug and look for a wire in the wrong column.

**Test** (serial monitor):

*2026-11-14:* `m2_bringup` drives the **tach** driver (TB6612 #2, Pico pins 19–22 = GP14–17) by default, since that's where the first motor went. Type `motor speedo` to drive the GP10–13 wiring in the table above instead; `status` shows which.

1. `home`: the needle turns counterclockwise about a full sweep and stops against its stop. Some buzzing at the stop is normal.
2. `goto 470`: the needle turns **clockwise** to about the middle.
3. `sweep 3`: three smooth full sweeps.

| What you see | What's wrong | Fix (USB unplugged) |
|---|---|---|
| Moves the wrong way (`goto 470` goes counterclockwise) | one coil is reversed | swap A1 and A2 at A01/A02 |
| Buzzes or twitches but doesn't travel | coils mixed up, or a loose wire | re-check the A/B pairs (M2.2) and every motor wire |
| Nothing at all | no power to the driver | re-check STBY, VCC, VM and the rail voltages |

---

## M2.4 Measurements

**a. Total travel.**
1. `home`, then `goto 900`.
2. Type `step 10` again and again until the needle no longer moves (it hits the clockwise stop and just buzzes).
3. Note the last position where it still moved (`status` shows it). Expect about **945**.
4. Then type `home`.

**b. Missed steps (the mark test).** Steps the motor misses never come back until the next `home`, so this is the test that matters.
1. `home`, then `goto 470`. Mark the needle tip on a card behind it.
2. `sweep 20`, then `goto 470`.
3. **Pass:** the tip is back on the mark (within the needle's width).
4. Repeat at faster rates, e.g. `rate 2400`, `sweep 20`, `goto 470`, until it fails. Note the last rate that passed, then `rate 1800`.

Do this test with the needle on: its weight is part of the load.

**c. Report back:** the coil readings from M2.2, any wire swaps you needed, the travel from (a), and the last passing rate from (b).

---

## M2.5 Same test through the L293D (optional) — dropped 2026-11-16 (owner), not done

*The TB6612 is the v1 driver. Kept as reference in case the L293D fallback is ever needed.*

*2026-11-07 (owner): the **TB6612 is the v1 driver**, from the B1/B2 readings (~4.88 V vs ~3.53 V per coil). This step is now optional: do it only if you want to see the L293D drive a real needle, e.g. to know whether the fallback works. Skipping it is fine; go on to M2.6.*

USB unplugged. Take the four motor wires and the four Pico wires off the TB6612 (leave it on the board, or remove it).

The L293D's **notch or dot marks pin 1's end**. With the notch on the left, pins 1–8 run along the bottom left to right, and 9–16 along the top right to left (pin 16 is opposite pin 1). Place it across the middle gap.

| L293D pin | Name | To |
|---|---|---|
| 1 | 1,2EN | 5V rail |
| 2 | 1A (IN1) | Pico pin 14 (GP10) |
| 3 | 1Y (OUT1) | motor **A1** |
| 4, 5 | GND | GND rail |
| 6 | 2Y (OUT2) | motor **A2** |
| 7 | 2A (IN2) | Pico pin 15 (GP11) |
| 8 | VCC2 (motor supply) | 5V rail |
| 9 | 3,4EN | 5V rail |
| 10 | 3A (IN3) | Pico pin 16 (GP12) |
| 11 | 3Y (OUT3) | motor **B1** |
| 12, 13 | GND | GND rail |
| 14 | 4Y (OUT4) | motor **B2** |
| 15 | 4A (IN4) | Pico pin 17 (GP13) |
| 16 | VCC1 (logic supply) | 5V rail |

If you swapped A1/A2 in M2.3, keep the same swap here. The firmware is the same for both drivers.

**Multimeter, USB unplugged:** the same four continuity checks as M2.3, plus pin 16 to pin 4: **no beep**.

**USB plugged in:** pin 16 to GND reads **4.6–5.2 V**.

**Then** repeat the M2.4(b) mark test at 1800 and report the result. This only tells us whether the L293D is a usable fallback; the TB6612 is the v1 driver either way.

---

## M2.6 LED ring

The ring has **six pads** on the back: Data Input, Data Output, two "Power 5V DC" and two "Power Signal Ground". The second 5V and GND pads are only there for chaining rings together. Below, the pads you use are 5V, GND and DIN.

**Before soldering, meter the bare ring** (continuity / beep mode):
- [ ] 5V pad to the other 5V pad: **beep** (they're the same connection)
- [ ] GND pad to the other GND pad: **beep**
- [ ] either 5V pad to either GND pad: **no steady beep**

If the two 5V pads or the two GND pads don't beep together, stop: something is wired or soldered wrong.

**Solder three wires:** **Data Input**, **one** 5V pad and **one** GND pad. Pick whichever 5V and GND pads are handiest; they're interchangeable. **Leave Data Output, the second 5V and the second GND empty.** One pair carries plenty for 24 LEDs at the firmware's low brightness. Make sure no solder bridges a pad to its neighbour, then re-check the last box above with the wires on.

USB unplugged, then:

| From | To | Notes |
|---|---|---|
| Ring 5V | 5V rail | |
| Ring GND | GND rail | |
| Pico pin 29 (GP22) | one end of a **330 Ω** resistor | the ELEGOO kit's bag is labelled; or measure it (Ω, 2000 range: 320–340) |
| Other end of the resistor | Ring DIN | protects the first LED's input |
| **1000 µF** capacitor | across the 5V and GND rails, near the ring wires | **the stripe (−) side to GND.** Backwards, it can burst |
| Ring Data Output, second 5V, second GND | nothing | spare pads, leave empty |

**Multimeter, USB unplugged:**
- [ ] 5V rail to GND rail: **no beep**. A short beep that fades is the capacitor charging, which is fine; a steady beep is not.

**Test:**
1. `ring red`, `ring green`, `ring blue`, `ring white`: all 24 LEDs, steady, the right colour, dim on purpose.
2. `chase`: one LED walks around. Note **which LED lights first** (where it sits relative to the dial's zero) and **which way it walks**, clockwise or counterclockwise, looking at the LED side.
3. `ring off`.

**If the ring flickers, shows wrong colours, or only some LEDs work:** the 3.3 V data signal is too weak and needs the 74AHCT125 level shifter. USB unplugged, remove the GP22 → resistor wire, and add:

| 74AHCT125 pin | To |
|---|---|
| 14 (VCC) | 5V rail |
| 7 (GND) | GND rail |
| 1 (1OE) | GND rail (enables channel 1) |
| 2 (1A) | Pico pin 29 (GP22) |
| 3 (1Y) | the 330 Ω resistor → ring DIN |
| 4, 10, 13 (other OE pins) | 5V rail (unused channels off) |
| 5, 9, 12 (other inputs) | GND rail (unused inputs tied) |

The notch rule is the same as for the L293D: pin 1 is at the notch, and pin 14 is opposite it.

**Report back:** whether the ring worked without the level shifter, which LED lit first, and which way the chase went.

---

## When M2 is done

Write down the coil readings, any wire swaps, the travel steps, the fastest passing step rate and the ring results. If your motor's fastest passing rate is below `needle.max_step_rate_hz` in `config/gauge.json`, lower it there and run `tools/gen_firmware_config.py`, then rebuild the firmware.
