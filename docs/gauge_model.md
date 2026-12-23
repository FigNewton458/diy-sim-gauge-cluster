# Gauge model spec (needles, LED ring, OLED gear flash, boot)

This is the single behavioral spec for the needles, the LED ring, and the OLED gear-change flash. It has three implementations, and **all three must produce the same results**:

| Implementation | Path | Verified by |
|---|---|---|
| Python reference | `pc/gauge_model.py` | generates `tests/vectors/*.json` (`tools/gen_vectors.py`) |
| Browser | `pc/web/gauge_model.js` | `pc/web/selftest.html` replays the vectors |
| Firmware | `firmware/lib/gauge_core/` | `tools/run_native_tests.py` (also run by pytest) replays the vectors |

All constants come from `config/gauge.json`; the names below are its keys. If the behavior changes, update this doc, the Python reference, and the vectors first, then the JS and C++.

Decided with the owner 2026-10-31: Classic OEM style, 270° sweep, and **no printed red zone on the tach face**. The LED ring alone shows the per-car zones.

Updated with the owner 2026-11-01: speedometer 0–250 mph. The tach face remains 0–12,000 displayed rpm; if raw car redline is strictly greater than 12,500 rpm, multiply both current rpm and max rpm by 0.5 before tach needle and LED-ring calculations. At or below 12,500 rpm, use 1.0. This is display-only: normalized telemetry, serial values, speed, and OLED mph/gear stay unscaled. A 15,000 rpm redline therefore appears at 7,500 rpm.

---

## 1. Value → needle angle

For a gauge with `min_value`, `max_value`, `sweep_deg`:

```
frac   = clamp((value - min_value) / (max_value - min_value), 0, 1)
target = frac * sweep_deg          # degrees from the zero stop, clockwise
```

Angles are measured from the needle's zero position. Where zero sits on the dial (symmetric about straight up, so −135° from vertical at 270°) is a drawing concern, not part of the model.

### 1b. Peg wiggle

Decided with the owner 2026-11-01: a pegged needle wiggles, so you can tell "pegged" from "sitting exactly at max". Each needle is judged on its own: the speedo wiggles when speed > `speedo.max_value` (250 mph), the tach when the **displayed** rpm (after the high-redline half scale) > `tach.max_value` (12,000). Exactly at max does not wiggle.

```
if value > max_value:
    target = target - peg_wiggle.amplitude_deg * (1 - cos(2*pi * peg_wiggle.hz * t)) / 2
```

`t` is the output's own clock in seconds (browser frame clock; firmware `millis() / 1000`, computed in double). The target swings between full scale and full scale minus `amplitude_deg`, and goes through the section 2 filter like any other target, so lag softens it (at the defaults, 4° and 3 Hz, the needle moves roughly 2° peak to peak) and the motor step-rate limit still holds. `amplitude_deg` 0 turns it off. A config without a `peg_wiggle` block (older vector snapshots) never wiggles.

## 2. Needle motion (per update, time step `dt` seconds)

State: `angle` (degrees, starts at 0).

```
alpha    = 1 - exp(-dt / lag_tau_s)                  # first-order lag, frame-rate independent
desired  = angle + (target - angle) * alpha
max_rate = min(max_slew_deg_per_s,
               max_step_rate_hz * total_travel_deg / total_steps)   # deg/s
max_move = max_rate * dt
angle    = angle + clamp(desired - angle, -max_move, +max_move)
```

- If `lag_tau_s <= 0`, use `alpha = 1`.
- The firmware turns `angle` into a motor step target with `round(angle * total_steps / total_travel_deg)`. Step quantization isn't part of the vectors; they compare angles with a tolerance of 0.01°.

## 3. LED ring

Inputs: `rpm`, `max_rpm`, `signal` (bool; false when no telemetry is arriving), and `t` (seconds, the same clock as the needle updates; used only for the flash phase).

**Since 2026-11-01 the `max_rpm` input below is the car's shift rpm (§3g), not the telemetry's `max_rpm`.** The ring is a shift light. The formulas, parameter names, and vector files were kept unchanged; only what the callers pass changed. Both `rpm` and the shift rpm are display-scaled first (half scale for cars above 12,500 rpm, see the top of this file).
Output: `count` LEDs, each `(r, g, b)` with 0–255 integers. The arc LEDs are physical indices `first_led_index + i` (mod `count`) for `i = 0 .. arc_led_count-1`, running clockwise from the tach's zero. All other LEDs are always off.

### 3a. Zones (computed per car from `max_rpm`)

*2026-11-14 (owner): zones are counted in LEDs. There are always exactly `yellow_led_count` (3) yellows before red, where `yellow_start_frac` 0.6 used to give some cars 5 or more. At least one LED is always red, because high-revving cars whose shift rpm sat above the last LED's center (11,667) showed no red at all.*

```
red_start = max_rpm + zone_start_offset_rpm
center_i  = tach.min + (i + 0.5) / arc_led_count * (tach.max - tach.min)   # rpm at LED i's slice center
red_first = first i with center_i >= red_start, else arc_led_count - 1     # never past the last LED
zone_i    = RED    if i >= red_first
            YELLOW if i >= red_first - yellow_led_count
            GREEN  otherwise
```

Zone colors at full scale: GREEN `(0, 255, 0)`, YELLOW `(255, 160, 0)`, RED `(255, 0, 0)`.

### 3b. Brightness

```
lit_i = rpm >= center_i
b_i   = lit_brightness if lit_i else base_brightness
```

Each channel is scaled with **integer math, identically in every language**:

```
out = (channel * b + 127) // 255
```

### 3c. Shift LEDs (changed 2026-11-01)

The ring's other `count - arc_led_count` LEDs (6 of 24, below the dial; physical `first_led_index + arc_led_count + j`, mod `count`) are used **only** for shift timing. The arc never flashes; it always shows 3a/3b.

Input: `hint` = `1` (upshift), `-1` (downshift), `0` (neither), normally from the PC (§3g).

```
on = floor(t * shift_flash_hz * 2) is even
```

If `hint != 0` and `on`, every shift LED is RED (`hint` 1) or BLUE `(0, 0, 255)` (`hint` −1) at `lit_brightness`; otherwise they're off.

**Hint timeout (2026-11-01, owner).** The PC darkens a hint that has been on for `shift_light.hint_timeout_s` (2 s): after that long you're in top gear (FH6 doesn't report the gear count), drifting, or holding the gear on purpose. It re-arms on a gear change, a different hint (up/down switch, or a new downshift target, so long braking zones get a fresh 2 s per recommended gear), or once the hint's condition has been clear for `hint_rearm_s` (1 s). Gaps shorter than that don't restart the timer, so a flickering hint can't dodge it. Nothing is remembered between episodes. The timeout lives in `pc/shift_point.py` (`HintTimeout`) and uses packet times, so the LEDs and the browser's LEDs and gear map follow it. The OLED arrow doesn't, since 2026-11-08 (§5c). The firmware's own `fallback_hint` has no timeout.

When no hint is available (a 4- or 5-field serial line, the browser `?demo`), `fallback_hint` = `1` if `max_rpm > 0` and `rpm >= shift_flash_pct * max_rpm`, else `0`. It never says down.

### 3d. No signal / no car

If `signal` is false, or `max_rpm <= 0`, all LEDs are off. Behavior in the "system on, waiting for the game" state may be revisited.

### 3e. Faceplate implication

The tach face is printed with neutral ticks and numerals only. The red zone moves per car and is shown only by the ring.

### 3f. The shift range is the ring's job only

The 3c condition (`rpm >= shift_flash_pct * max_rpm`) drives **only the LED ring**. The OLED does not react to rpm; its gear box flashes on gear changes instead (§5). *(Changed 2026-10-31, owner: the old rpm-based OLED inversion duplicated the ring, lasted through whole gears, and showed at max rpm in top gear.)*

### 3g. Shift rpm (learned per car)

Decided with the owner 2026-11-01, after the first `--raw` drive recording. FH6's `EngineMaxRpm` is not where you shift: across five cars the game's automatic upshifts came at 76–93% of it, and the rev limiter (power going negative at full throttle, i.e. fuel cut) sat 750–1,500 rpm below it. The game shifts at about the end of the peak-power band. So:

- The **PC** learns each car's shift rpm from the packet's `Power` at full throttle (`pc/shift_point.py`; algorithm in its docstring; constants in `config/gauge.json` `shift_light`). Cars are keyed by `(CarOrdinal, max_rpm)` and remembered (last 16) for the session.
- Until a car is learned, and in any output that doesn't receive it, `shift_rpm = shift_light.fallback_frac * max_rpm` (0.85).
- The serial `T` line and the WebSocket carry `shift_rpm` and `shift_hint` (docs/protocol.md).
- Arc: red zone from `shift_rpm + zone_start_offset_rpm` (0).

**Per-gear shift hints (owner, 2026-11-01, same day).** The PC also learns each gear's ratio (rpm ÷ driven-wheel speed, which is exact even with wheelspin). At a given road speed, thrust at the wheels is engine power ÷ speed in any gear, so comparing power at the rpm each gear would give is enough:

- **Upshift rpm for gear g:** the lowest rpm, from the power peak up, where the next gear (at `rpm × ratio[g+1] / ratio[g]`) makes at least as much power. If there's no such rpm before the limiter, the top of the learned curve, i.e. rev it out (that's what most cars in the recordings do). Until gear g+1's ratio is known (the first pull) or the curve is mapped down to that rpm, the car-level `shift_rpm`; before any learning, `fallback_frac × max_rpm`.
- **Hint 1** when `rpm >= shift_flash_pct × upshift rpm(g)` (0.97, a little early for reaction time).
- **Hint −1** when the gear below (ratio known) would give at least `downshift_margin` (7%; 5% felt slightly aggressive to the owner on 2026-11-01) more power, and its rpm would stay under `shift_flash_pct ×` its own upshift rpm, so it never asks straight back up. Both powers must be on the learned curve. Shown on and off throttle unless `downshift_require_throttle`. Up wins over down.
- On the sample recording: blue ~23% of off-throttle time in the 458 (braking toward a lower gear), ~1% on throttle.

On the 2026-11-01 recording the learner landed −150 to +420 rpm from the game's own shift points. The positive errors are cars with flat power right up to the limiter, where shifting at the limiter costs nothing.

### 3h. Gear map page (added 2026-11-02, owner)

`pc/web/map.html`: a phone page for checking what the learner holds for the current car (for example the F355 losing its map). It's PC-side only; the firmware knows nothing about it.

- **Lines:** one straight line per learned gear, rpm against mph, from idle up to the limiter (or `max_rpm` before one is found). No power curves, and no upshift or downshift markers (the owner's call). Raw rpm: the half-scale tach rule doesn't apply here. A gear appears once it has `min_ratio_samples` samples.
- **Slope:** `ratio[g] / mph_per_rad_s`. The learner adds one per-car number, road speed per driven-wheel speed (effectively tire radius): the median over samples with slip ratio under 0.05, or until there are `min_ratio_samples` of those, the 75th percentile of all samples.
- **Dot:** actual speed and rpm, not snapped to the line, so a wrong ratio shows as a dot off its line. Above the line = wheelspin; a little below = braking. Both are normal. The current gear's line is highlighted; a mid-shift N keeps the last forward gear lit. Hidden in R and with no signal.
- **Hint point:** a hollow point at the current speed on the gear the learner wants, with a dashed link to the dot. Follows the hint that drives the shift LEDs, including its 2 s timeout (§3c): red = gear + 1, blue = `shift_gear`. If that gear has no line yet, only the "Wants gear N (not learned)" text shows.
- **Status line:** `MAPPED` / `LEARNING` / `FALLBACK` (`CarCurve.map_status()`), the limiter, the gear count, and `map lost ×N`: how many times a mapped car fell back to unmapped this session. A healthy car stays at 0; it's there so the F355 problem can't be missed by looking away.
- **Banner:** the car name from the car list (`pc/car_names.py`) or, winning over it, a name typed on the page (`config/car_names_local.json`, git-ignored, per machine), plus class and PI. Tap to edit; saving blank restores the list's name. Michroma font (`pc/web/fonts/`, SIL OFL).
- **Data:** `GET /map.json` (polled at 2 Hz) from `ShiftPointLearner.map_snapshot()`, and the existing `/ws` for the live layer. `POST /car_name` takes JSON only, so another website can't write to it without a CORS preflight, which the server doesn't answer.

### 3i. Boot animation (added 2026-11-07, owner)

While the needles home and sweep at power-on, the ring plays a self-test. It replaces the old chase and the needle-following fill. All integer milliseconds, so every implementation produces the same frames. `boot_led_frame(t_ms, D, params)`, with `D = boot.anim_ms` (placeholder 2400 ms, roughly the needles' boot time: homing ~1 s at 1 ms per step, then the sweep up, a 200 ms hold, and back; set it to the measured time after M2). `t` = `t_ms` clamped to `0 .. D-1`, so the last frame holds at and after the end. Every lit LED is at `lit_brightness`. With `A = arc_led_count`, `S = count - A`, and positions as in §3 (`physical_index`):

- **Arc, three fills, clockwise:** green, then yellow, then red. `pass = t*3 // D`; `n = min(A, (t*3 - pass*D)*A // D + 1)`. Arc LEDs `0 .. n-1` show the pass's colour; the rest show the previous pass's colour (off during the first pass). It ends all red.
- **Shift LEDs, at the same time,** in sixteenths of `D` (`seg = t*16 // D`):
  - seg 0–5: fill **blue counterclockwise**: `n = min(S, t*16*S // (6*D) + 1)`; lit are positions `A+S-1` down to `A+S-n` (the clockwise-last shift LED first).
  - seg 6: all off; seg 7: all blue (one flash).
  - seg 8–13: fill **red clockwise**: `n = min(S, (t*16 - 8*D)*S // (6*D) + 1)`; lit are positions `A .. A+n-1`.
  - seg 14: all off; seg 15: all red (one flash).
- "Clockwise" is the ring-position order of §3, which assumes the ring counts clockwise from `first_led_index`. M2.6 checks that on the real ring.

**Firmware:** the boot ends (LIVE or IDLE) when the needles have finished their sweep **and** `D` has passed, so the animation is sized to end with the needles. The OLED meanwhile shows its own boot screens (§5d).

## 4. Vector files

`tests/vectors/needle_*.json`, `tests/vectors/leds_*.json`, and `tests/vectors/gear_flash.json` hold:

- `"config"`: a snapshot of the constants used. Implementations must load the constants from this snapshot, not from the live `config/gauge.json`, so the vectors stay valid when the config is tuned.
- `"dt"` (needles only)
- `"steps"`: a list of `{inputs…, expected…}`.

`tools/gen_vectors.py` regenerates them deterministically.

**The exact file format is in [`tests/vectors/README.md`](../tests/vectors/README.md).** Each file holds several `cases`, and each case has its own `config`/`dt`/`steps`. Read that README, not just this summary. C++ note: do the LED threshold comparisons in `double`, in the order written above, so exact-boundary vectors match.

## 5. Gear-box invert (OLED)

The OLED's gear box inverts (white box, black digit) **around gear changes**. It does not look at rpm (§3f). Two sources drive it, and the box is inverted when **either** is on:

- **5a. Timed flash:** a direct forward → forward change flashes for a fixed time.
- **5b. Shift-N invert:** *2026-10-31 (owner).* FH6 may report N for a moment mid-shift; that's unknown until a live session. If it does, the box stays inverted **for as long as the game shows that N**, so the flash follows each car's real shift time. It's guarded so a car sitting in N never leaves the box solid white (bad look, and OLED burn-in).

Constants (`config/gauge.json` → `oled`):

| Key | Default | Units | Use |
|---|---|---|---|
| `upshift_flash_ms` | 250 | ms (integer) | 5a, forward → higher forward |
| `downshift_flash_ms` | 100 | ms (integer) | 5a, forward → lower forward (deliberately shorter) |
| `shift_neutral_min_mph` | 5 | mph (number) | 5b, minimum speed |
| `shift_neutral_max_ms` | 1000 | ms (integer) | 5b, cap on one N run |

Gears are the normalized protocol values: `-1` = R, `0` = N, `1`..`10` forward. A gear is **forward** if `gear >= 1`. An **N run** is a stretch of consecutive updates with `gear == 0`. It **begins** at the first N update after a non-N gear.

State:

- `last_gear`: the gear from the previous update, or *none* (after construction and `reset()`). This is the last gear seen of any kind, R and N included, so a pass through N breaks the timed-flash chain: `3 → N → 4` gets no timed flash when it lands on 4. The N period *was* the flash (5b).
- `flashing` (bool), `flash_start_ms`, `flash_dur_ms`: the timed flash.
- `n_inverting` (bool), `n_start_ms`: the shift-N invert of the current N run.

```
update(gear, speed_mph, t_ms):
    # 5a timed flash (unchanged)
    if flashing and (t_ms - flash_start_ms) >= flash_dur_ms:   # expired: forget it
        flashing = false
    if last_gear is not none and gear != last_gear and last_gear >= 1 and gear >= 1:
        flashing       = true
        flash_start_ms = t_ms
        flash_dur_ms   = upshift_flash_ms if gear > last_gear else downshift_flash_ms

    # 5b shift-N invert
    if gear == 0:
        if last_gear is not none and last_gear != 0:            # an N run begins
            n_inverting = (last_gear >= 1)                      # only straight from a forward gear
            n_start_ms  = t_ms
        if n_inverting and ((t_ms - n_start_ms) >= shift_neutral_max_ms
                            or speed_mph < shift_neutral_min_mph):
            n_inverting = false                                 # latched off for the rest of this N run
    else:
        n_inverting = false
    last_gear = gear

active(t_ms) = (flashing    and (t_ms - flash_start_ms) < flash_dur_ms)
            or (n_inverting and (t_ms - n_start_ms)     < shift_neutral_max_ms)

reset():                       # signal lost (entering IDLE / NO SIGNAL)
    last_gear = none; flashing = false; n_inverting = false
```

Rules this encodes:

- **Upshift** (forward → higher forward): on for `upshift_flash_ms`. **Downshift** (forward → lower forward): on for `downshift_flash_ms`.
- Changes **to or from R or N get no timed flash** (`N → 1`, `1 → N`, `R → 1`, `2 → R`, ...). In particular, forward → N → forward does not also get a timed flash when it lands.
- **Shift-N:** the box is inverted while all of these hold:
  - the gear is N;
  - the gear right before this N run was forward (`>= 1`);
  - `speed_mph >= shift_neutral_min_mph` at **every** update of the run so far;
  - `t_ms - n_start_ms < shift_neutral_max_ms`.

  It starts at the update where N arrives and ends at the update where the gear leaves N, so it lasts exactly as long as the game reports N (up to the cap).
- **Latched off:** if the speed is below the threshold at any update during the N run, including the first, the invert ends for the rest of that run, even if the speed rises again. After the cap expires it is off for the rest of the run too. Only a new N run that begins from a forward gear can invert again.
- **Never inverts (5b):** R → N; N as the first gear after construction or `reset()`; an N run that began from R; forward → N below the speed threshold (coasting or parked in N).
- The **first gear after construction or `reset()` doesn't flash**, whatever it is.
- Repeating the same gear does nothing to the timed flash: it neither starts nor extends it.
- A new change **during** an active timed flash restarts it from `t_ms` with the new change's duration (an upshift 50 ms into a downshift flash runs a full `upshift_flash_ms` from then). A non-flashing change (e.g. to N) during a timed flash does not cancel it; only `reset()` does. The two sources are independent: a timed flash still running when N arrives keeps the box on, even if the shift-N invert latches off.
- Ends are **exclusive**. The timed flash is on for `t_ms` in `[flash_start_ms, flash_start_ms + flash_dur_ms)`. The shift-N invert is on at most for `[n_start_ms, n_start_ms + shift_neutral_max_ms)`, so `shift_neutral_max_ms = 0` disables 5b, like a 0 ms flash.
- **Speed threshold numerics:** `speed_mph` is in mph, and the comparison is `speed_mph < shift_neutral_min_mph`, so exactly the threshold counts as moving. All three implementations evaluate it in **double** (Python float, JS number, C++ `double`). The firmware holds the speed as `speed_mph_x10` (int32, protocol §4c) and passes `speed_mph_x10 / 10.0`. That division is correctly rounded, so it equals what Python and JS get by parsing the same one-decimal value (`50 / 10.0 == 5.0`, `49 / 10.0 == 4.9`). The browser view passes the unquantized telemetry speed, so right at the threshold it can disagree with the Pico by the protocol's 0.05 mph rounding. That's harmless.
- `t_ms` is non-decreasing. Callers may call `update()` every loop with the current gear and speed (repeats are no-ops) or only on new telemetry frames; the result is the same.

**C++ (wraparound-safe):** `t_ms` is `millis()` as `uint32_t`, which wraps after ~49.7 days. Compute elapsed times in unsigned arithmetic, `uint32_t elapsed = now_ms - flash_start_ms;` (and `now_ms - n_start_ms`), and compare `elapsed < flash_dur_ms` (or `< shift_neutral_max_ms`). Never compare `now_ms` against a precomputed `start + dur` end time, which breaks when the sum wraps. The expiry step and the shift-N cap latch in `update()` keep a stale flash or invert from reappearing when `elapsed` itself wraps.

**Firmware use:** in LIVE, update with the gear and speed of the latest frame; call `reset()` on entering IDLE; the OLED draws the inverted box while `active(now_ms)`. The invert state is part of the OLED's redraw key, so both its start and its end trigger a redraw. The OLED redraw is capped at 20 Hz (50 ms), so a 100 ms downshift flash spans about two redraw slots, and a shift-N invert shows to within one slot of the N's real length.

The browser view (`pc/web/gauge.js`) runs the same `GearFlash` on its on-screen OLED mock, with the telemetry speed, and resets it when the signal drops.

`tests/vectors/gear_flash.json` (kind `gear_flash`) holds the golden traces; its format is in [`tests/vectors/README.md`](../tests/vectors/README.md).

### 5c. Shift arrow and downshift target (added 2026-11-01, owner)

- **Arrow:** right of the gear digit, 4 px gap, 16 × 18 px (8 px head, 6 × 10 px stem), centred on the gear box. Up for `hint = 1`, down for `hint = -1`. *2026-11-08 (owner, after playing): the arrow and target **ignore the LEDs' 2 s timeout** (§3c), so the screen always shows which gear makes the most power, even after the LEDs go dark.* The hint is the PC's `steady_hint`: the same hint that drives the shift LEDs, taken before the timeout. Serial lines without it fall back to the LEDs' hint (`shift_hint`, or the up-only fallback when there's no 6th field). Side effect: in top gear at the limiter the up arrow stays on, because FH6 doesn't report the gear count. The arrow shows steadily while the hint is on (the LEDs blink at `shift_flash_hz`, but the OLED's 20 Hz redraw can't blink evenly at 8 Hz).
- **Target gear:** only with `hint = -1` and a `steady_gear` of 1–9: that number, right-aligned at x = 126 in an 18 px bold font. It's the gear to shift down to (§3g: usually one down; two or more while braking hard).
- Both are drawn in the gear's colour, so they invert with the gear box (§5).
- The gear stays centred. *2026-11-08:* the one exception is `10`, which always moves left just enough to keep a 3 px gap before the column of §5e. (Before: only with a target.)
- *2026-11-08:* the arrow sits in a fixed column (§5e), centred at x = 96, instead of following the gear.
- The browser OLED mock draws the same arrow and target (approximately; it uses a browser font).
- Preview: `samples/oled_screens.html`, group "Shift hint" (rendered from the firmware code).

### 5e. Shift numbers (added 2026-11-08, owner)

The rpm to look for, so a glance at the screen tells you without waiting for the LEDs.

- **Where:** a fixed column between the gear and the target gear (x = 83–110, centre 96): the **upshift** number above the arrow (baseline 11), the **downshift** number below it (baseline 44), `u8g2_font_helvB08_tr`, centred. In the gear's colour, so they invert with the flash. The owner first suggested a super/subscript between the gear and the arrow; stacking them with the arrow fits without moving the gear, and the arrow points at the number it refers to.
- **Format:** krpm to one decimal: `9.5k`, `12.5k`.
- **Scale:** the tach needle's (§1b), because the number is read against the needle. On a car above 12,500 rpm the number is half the true rpm. The Pico applies the scale; the serial fields are raw.
- **Upshift:** the current gear's upshift rpm (§3g), the real shift point. The red LEDs start earlier, at `shift_flash_pct` of it.
- **Downshift:** the highest rpm in the current gear where the blue hint would fire at full throttle. Below it, the lower gear makes more power. Computed in `CarCurve.oled_down_rpm`.
- **Blank (field = 0) when:** the car's map isn't confirmed; the gear's ratio isn't known. Upshift also needs the next gear's ratio, so it stays blank in top gear (FH6 doesn't report the gear count). Downshift also needs the gear below, so there is none in 1st, and none when a downshift never pays or the power curve hasn't been learned low enough.
- Serial fields 10–11 (`up_rpm`, `down_rpm`, `docs/protocol.md`). The numbers don't time out.
- Preview: `samples/oled_screens.html`, group "Shift numbers".

### 5d. Boot screens (added 2026-11-07, owner)

During the boot (§3i), measured from the same start and over the same `D = boot.anim_ms`:

- **Bar sweep, `t < 3*D/8`** (900 ms at the placeholder 2400): a 5 px wide bar, perpendicular to the screen's diagonal, travels from the bottom-left corner to the top-right corner. With `L = sqrt(127² + 63²)` and a pixel's distance along the diagonal `s = (127*x + 63*(63 - y)) / L`, the pixel is on when `|s - p| <= 2.5`, where `p` runs linearly from `-2.5` to `L + 2.5`. The OLED redraws as fast as I2C allows during this phase (~25 ms a frame), not at the live 20 Hz cap, so the bar moves in ~4 px steps.
- **Game name, after that:** the game the PC last announced (`G` line, docs/protocol.md), saved in the Pico's flash so it shows from power-on. The largest font that fits, wrapped onto two lines at a space if needed. With no saved game (a new Pico), the splash shows instead.

**Remembered game (owner, 2026-11-07).** The Pico can't tell which game is running; the user can. For v1 the PC announces the game on connect and the Pico remembers the last one. *Later (not built):* a button on the Pico to pick from preset input maps; the Pico would store the choice and tell the PC which reader to run.

### 5f. Car logo (added 2026-11-08, owner)

The left of the live screen shows the current car's maker, sent by the PC as a `B` line (`docs/protocol.md`) when the car changes. At most 44 x 44 px, centred in the zone x = 2..45 and on the gear box, drawn in the gear's colour (black on the white flash box). Gear 10 draws no logo, because it needs that room. A car with no logo of its own shows the game's mark (`config/logos/fh6.pbm`); with no art at all, nothing is drawn. Art and the car-to-logo rules: `pc/car_makes.py`.
