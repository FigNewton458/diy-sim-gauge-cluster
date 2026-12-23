# Gauge model test vectors

Golden traces for `docs/gauge_model.md`, written by `tools/gen_vectors.py` from the Python reference `pc/gauge_model.py`. Don't edit them by hand; change the model and regenerate. `pc/tests/test_gauge_model.py` fails if the Python model and these files disagree.

The JS (`pc/web/gauge_model.js`, via `pc/web/selftest.html`) and C++ (`firmware/lib/gauge_core/`, via `tools/run_native_tests.py`, also run by pytest) implementations must replay every case in every file.

## Files

| File | Kind | What it covers |
|---|---|---|
| `needle_tach_drive.json` | needle | Tach following one loop of `pc/drive_profile.py` at dt = 1/60, in windows: idle and launch with the 1→2 upshift, the 2→3 upshift, reaching and holding 200 mph, braking with downshifts, idle → no-signal drop to 0 → loop restart. |
| `needle_speedo_drive.json` | needle | The same windows for the speedo. |
| `needle_edge_cases.json` | needle | Step 0→max and max→0, clamping above max and below min, pegging the speedo at 320 mph, a lag-only small move, `lag_tau_s = 0`, dt = 1 ms and 1/30 s, a per-step varying dt (including dt = 0), and a step-rate limit tighter than the slew. |
| `gear_flash.json` | gear_flash | OLED gear-box invert (spec §5). Timed flash (5a): upshifts and downshifts with the exclusive end boundary, changes to/from R and N, the first gear after construction, a change during an active flash (restart with the new duration; a change to N doesn't cancel), repeated gears, signal loss → reset, custom durations (including 0 ms), one loop of `pc/drive_profile.py` at 30 fps. Shift-N invert (5b): a short N while moving (on for exactly the N), N longer than the cap, coasting into N below the speed threshold, speed exactly at / just below / just above the threshold, speed dropping mid-N (latches off), R → N, N at start and after reset, forward → N → forward (no timed flash on landing), direct shifts still timed, timed flash OR shift-N overlap, reset during an invert, custom threshold/cap, cap 0. |
| `leds_basic.json` | leds | Zones for max_rpm 6000 / 8500 / 11500 / 14000; rpm exactly at every LED center; zone starts landing exactly on a center; shift-flash phases including the exact phase boundaries; signal false and max_rpm ≤ 0; `first_led_index = 20` wrap. |

## Layout (all files)

```json
{
  "description": "...",
  "kind": "needle" | "leds" | "gear_flash",
  "cases": [ { "name": "...", "note": "...(optional)", "config": { ... }, "steps": [ ... ], ... } ]
}
```

Each case is self-contained: **load constants from the case's `config`**, never from the live `config/gauge.json`. Cases in the same file can have different configs (e.g. `tau0_*`, `step_rate_limited`, `wrap_first_led_20`). A `config` snapshot uses the same section and key names as `config/gauge.json`, holding only the keys the model needs.

Run each case from a fresh state. `note` is for humans only.

## Needle cases (`kind: "needle"`)

Case fields:

- `gauge`: `"tach"` or `"speedo"`, the config section that holds `min_value`, `max_value`, `sweep_deg`.
- `config`: `{<gauge>: {...}, "needle": {lag_tau_s, max_slew_deg_per_s, max_step_rate_hz}, "motor": {total_steps, total_travel_deg}}`.
- `dt`: default time step in seconds.
- `initial_angle`: needle angle (degrees) before the first step. The drive windows start mid-drive, so this is often not 0.

Step fields:

- input `value`: the gauge value (rpm or mph) for this update.
- input `dt` (optional): overrides the case `dt` for this step only.
- `t` (optional, drive files only): profile time in seconds, for readability. Not an input to the model. It wraps after the 43.05 s loop.
- expected `target`: `value_to_angle(value)` (spec §1), degrees.
- expected `angle`: the needle angle **after** this update (spec §2), degrees.

Replay:

```
needle.angle = case.initial_angle
for step in case.steps:
    dt     = step.dt if present else case.dt
    target = value_to_angle(step.value, config[case.gauge])
    angle  = needle.step(target, dt)
    check |target - step.target| <= 0.01 and |angle - step.angle| <= 0.01
```

Angles are rounded to 6 decimals. Python computes in double; the firmware may use float, hence the 0.01° tolerance.

## LED cases (`kind: "leds"`)

Case fields: `config` = `{"tach": {min_value, max_value}, "redline": {zone_start_offset_rpm, shift_flash_pct, shift_flash_hz}, "led_ring": {count, first_led_index, arc_led_count, base_brightness, lit_brightness, yellow_led_count}}`. LED cases have no `dt`; each step is independent (no state).

Step fields:

- inputs `t`, `rpm`, `max_rpm`, `signal`
- expected `leds`: `count` entries of `[r, g, b]`, indexed by **physical** LED position (index 0 is the ring's first physical LED). This must match exactly; there is no tolerance.

### Numerics: compute LED comparisons in double

Several vectors deliberately put an input exactly on a threshold: rpm equal to an LED center (`rpm >= center_i` lights it), `red_start` equal to a center, rpm equal to `shift_flash_pct * max_rpm`, and `t` exactly on a flash phase boundary. These values come from Python doubles and are written with full round-trip precision, so:

- **JS:** plain numbers match automatically, as long as you evaluate the formulas in the same order as the spec (`tach_min + (i + 0.5) / arc_led_count * (tach_max - tach_min)`; `shift_flash_pct * max_rpm`; `floor(t * shift_flash_hz * 2)`).
- **C++:** parse the inputs and compute these comparisons in `double`, with the same evaluation order. The RP2040 has no FPU, but this is 18 LEDs at 60 Hz, so double is cheap enough. In `float`, an equality case can land on the other side of a threshold. The needle model can stay in float.
- Brightness scaling is integer: `(channel * b + 127) / 255` with integer division (all operands non-negative).

## Gear-flash cases (`kind: "gear_flash"`)

Case fields: `config` = `{"oled": {upshift_flash_ms, downshift_flash_ms, shift_neutral_min_mph, shift_neutral_max_ms}}` (the `_ms` keys are integer ms; `shift_neutral_min_mph` is a number in mph). No `dt`; the steps carry absolute times.

Each step is processed in order, from a freshly constructed `GearFlash`:

- `t_ms` (int, non-decreasing within a case).
- `reset` (optional, `true`): call `reset()` (signal lost).
- `gear` (optional, int: -1 = R, 0 = N, 1..10) with `speed_mph` (number, present whenever `gear` is): call `update(gear, speed_mph, t_ms)`. Speeds are multiples of 0.1 mph, like the serial protocol's `speed_mph_x10`. Compare them to `shift_neutral_min_mph` in double (C++: `double`, parsed from the JSON value; the firmware itself passes `speed_mph_x10 / 10.0`, which gives the same double). Some steps sit exactly on the threshold.
- A step with neither `reset` nor `gear` only queries.
- expected `active`: `active(t_ms)` after the step's action. Exact match.

```
o  = case.config.oled
gf = GearFlash(o.upshift_flash_ms, o.downshift_flash_ms, o.shift_neutral_min_mph, o.shift_neutral_max_ms)
for step in case.steps:
    if step.reset: gf.reset()
    if "gear" in step: gf.update(step.gear, step.speed_mph, step.t_ms)
    check gf.active(step.t_ms) == step.active
```

Ends are exclusive: the timed flash is on for `t_ms` in `[start, start + duration)`, the shift-N invert at most for `[n_start, n_start + shift_neutral_max_ms)`. The timed-flash cases that predate the shift-N rule (`upshifts` through `custom_durations`) run at `speed_mph` 0, so their forward → N changes test the timed flash alone. Times in the vectors are small and never wrap; the C++ `millis()` wraparound (including mid-N) is covered by a separate native test (`firmware/test/test_gear_flash.cpp`).
