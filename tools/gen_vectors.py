"""Regenerate tests/vectors/*.json from the Python reference model (pc/gauge_model.py).

Deterministic: same inputs -> byte-identical files. The vector format is described
in tests/vectors/README.md. Each case carries its own config snapshot, so the vectors
stay valid when config/gauge.json is tuned (rerun this script only when the *model*
changes, or when you want the vectors to follow new default constants).

Usage: .venv/Scripts/python.exe tools/gen_vectors.py [OUT_DIR]
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pc"))

import gauge_model as gm  # noqa: E402
from drive_profile import LOOP_SECONDS, profile_at  # noqa: E402

CONFIG_PATH = REPO / "config" / "gauge.json"
DEFAULT_OUT = REPO / "tests" / "vectors"
ANGLE_DECIMALS = 6
DRIVE_DT = 1.0 / 60.0

# Windows of the synthetic drive (pc/drive_profile.py) recorded in the drive vectors,
# as (name, start_s, end_s). The simulation runs continuously over the whole loop;
# only these windows are written, each starting from the angle reached at its start.
DRIVE_WINDOWS = [
    ("idle_launch_1to2", 0.0, 4.4),  # idle, launch, 1->2 upshift at ~4.03 s
    ("upshift_2to3", 5.9, 6.6),  # fast rpm drop at ~6.10 s
    ("reach_200_hold", 34.3, 35.8),  # 200 mph reached at ~34.55 s, held 1 s, braking starts
    ("braking_downshifts", 38.65, 40.0),  # downshifts 6->1
    ("idle_menu_loop", 41.5, LOOP_SECONDS + 0.5),  # idle, no-signal drop to 0 at ~42.05 s, loop restart
]


def load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _pick(section: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    return {k: section[k] for k in keys}


def needle_snapshot(cfg: dict[str, Any], gauge: str) -> dict[str, Any]:
    return {
        gauge: _pick(cfg[gauge], ["min_value", "max_value", "sweep_deg"]),
        "needle": _pick(cfg["needle"], ["lag_tau_s", "max_slew_deg_per_s", "max_step_rate_hz"]),
        "motor": _pick(cfg["motor"], ["total_steps", "total_travel_deg"]),
    }


def led_snapshot(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "tach": _pick(cfg["tach"], ["min_value", "max_value"]),
        "redline": _pick(cfg["redline"], ["zone_start_offset_rpm", "shift_flash_pct", "shift_flash_hz"]),
        "led_ring": _pick(
            cfg["led_ring"],
            ["count", "first_led_index", "arc_led_count", "base_brightness", "lit_brightness", "yellow_led_count"],
        ),
    }


def r6(x: float) -> float:
    v = round(x, ANGLE_DECIMALS)
    return 0.0 if v == 0 else v  # no "-0.0" in the files


# --------------------------------------------------------------------------- needles


def needle_case(
    name: str,
    snapshot: dict[str, Any],
    gauge: str,
    dt: float,
    inputs: list[tuple[float, float | None]],
    initial_angle: float = 0.0,
    t0: float | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """inputs: list of (value, step_dt or None for the case dt). A snapshot with a
    peg_wiggle block needs t0: the wiggle phase uses each step's (rounded) t."""
    gp = gm.GaugeParams.from_config(snapshot, gauge)
    wiggle = gm.PegWiggleParams.from_config(snapshot)
    assert wiggle is None or t0 is not None, name
    needle = gm.Needle(gm.NeedleParams.from_config(snapshot), angle=r6(initial_angle))
    steps = []
    for k, (value, sdt) in enumerate(inputs):
        step_dt = dt if sdt is None else sdt
        t = 0.0 if t0 is None else round(t0 + k * dt, 6)
        target = gm.needle_target(value, gp, t, wiggle)
        angle = needle.step(target, step_dt)
        s: dict[str, Any] = {}
        if t0 is not None:
            s["t"] = t
        if sdt is not None:
            s["dt"] = sdt
        s["value"] = value
        s["target"] = r6(target)
        s["angle"] = r6(angle)
        steps.append(s)
    case: dict[str, Any] = {"name": name}
    if note:
        case["note"] = note
    case.update({"gauge": gauge, "config": snapshot, "dt": dt, "initial_angle": r6(initial_angle), "steps": steps})
    return case


def drive_value(t: float, gauge: str) -> float:
    tel = profile_at(t)
    if not tel.race_on:  # no signal: the needle falls to 0
        return 0.0
    return tel.rpm if gauge == "tach" else tel.speed_mph


def drive_file(cfg: dict[str, Any], gauge: str) -> dict[str, Any]:
    snap = needle_snapshot(cfg, gauge)
    gp = gm.GaugeParams.from_config(snap, gauge)
    needle = gm.Needle(gm.NeedleParams.from_config(snap))
    windows = [(n, round(a / DRIVE_DT), round(b / DRIVE_DT)) for n, a, b in DRIVE_WINDOWS]
    last = max(e for _, _, e in windows)
    cases = []
    k = 0
    for name, start, end in windows:
        while k < start:  # continuous simulation between windows
            needle.step(gm.value_to_angle(drive_value(k * DRIVE_DT, gauge), gp), DRIVE_DT)
            k += 1
        initial = r6(needle.angle)
        inputs = [(drive_value(j * DRIVE_DT, gauge), None) for j in range(start, end)]
        case = needle_case(name, snap, gauge, DRIVE_DT, inputs, initial_angle=initial, t0=start * DRIVE_DT)
        cases.append(case)
        # Continue the long-running simulation from the same rounded state the window used.
        needle = gm.Needle(needle.params, angle=initial)
        for value, _ in inputs:
            needle.step(gm.value_to_angle(value, gp), DRIVE_DT)
        k = end
    assert k == last
    return {
        "description": f"{gauge} needle following pc/drive_profile.py (one loop, {LOOP_SECONDS:.2f} s) at dt=1/60, "
        "recorded in windows. Each window starts from the angle the continuous simulation reached there.",
        "kind": "needle",
        "cases": cases,
    }


def edge_file(cfg: dict[str, Any]) -> dict[str, Any]:
    tach = needle_snapshot(cfg, "tach")
    speedo = needle_snapshot(cfg, "speedo")
    tau0 = copy.deepcopy(tach)
    tau0["needle"]["lag_tau_s"] = 0
    steprate = copy.deepcopy(tach)
    steprate["needle"]["max_step_rate_hz"] = 600  # 600 * 315/945 = 200 deg/s < 600 deg/s slew
    tmax = tach["tach"]["max_value"]
    dt60, dt1k, dt30 = 1.0 / 60.0, 1.0 / 1000.0, 1.0 / 30.0

    def hold(value: float, n: int) -> list[tuple[float, float | None]]:
        return [(value, None)] * n

    # Peg wiggle (spec 1b). Older snapshots have no peg_wiggle block, so the cases above
    # it never wiggle even when pegged.
    wig_speedo = copy.deepcopy(speedo)
    wig_speedo["peg_wiggle"] = _pick(cfg["peg_wiggle"], ["amplitude_deg", "hz"])
    wig_tach = copy.deepcopy(tach)
    wig_tach["peg_wiggle"] = wig_speedo["peg_wiggle"]
    wig_off = copy.deepcopy(wig_tach)
    wig_off["peg_wiggle"] = {"amplitude_deg": 0, "hz": 3}
    smax = speedo["speedo"]["max_value"]

    varying = [1.0 / 1000.0, 1.0 / 60.0, 1.0 / 30.0, 0.005, 0.0, 0.1, 1.0 / 144.0, 0.25]
    cases = [
        needle_case("step_up_0_to_max", tach, "tach", dt60, hold(tmax, 45),
                    note="Slew-limited at 10 deg/step, then the lag takes over near the target."),
        needle_case("step_down_max_to_0", tach, "tach", dt60, hold(0.0, 45), initial_angle=270.0),
        needle_case("clamp_above_max", tach, "tach", dt60, hold(15000.0, 10) + hold(99999.0, 30), initial_angle=250.0,
                    note="Targets above max_value clamp to sweep_deg."),
        needle_case("clamp_below_min", speedo, "speedo", dt60, hold(-50.0, 30), initial_angle=20.0,
                    note="Targets below min_value clamp to 0."),
        needle_case("speedo_peg_above_max", speedo, "speedo", dt60, hold(320.0, 45)),
        needle_case("small_move_lag_only", tach, "tach", dt60, hold(3100.0, 30), initial_angle=67.5,
                    note="Small move, never slew-limited: pure first-order lag. Never overshoots."),
        needle_case("tau0_step_up", tau0, "tach", dt60, hold(tmax, 30),
                    note="lag_tau_s = 0 -> alpha = 1: rate-limited straight line, then exactly on target."),
        needle_case("tau0_small_move", tau0, "tach", dt60, hold(1000.0, 3), initial_angle=20.0),
        needle_case("dt_1ms_step_up", tach, "tach", dt1k, hold(tmax, 200),
                    note="Firmware-loop rate. 0.6 deg/step slew clamp."),
        needle_case("dt_30hz_step_up_down", tach, "tach", dt30, hold(tmax, 20) + hold(2000.0, 20),
                    note="Slow browser frame rate."),
        needle_case("varying_dt", tach, "tach", dt60,
                    [(v, d) for v, d in zip([9000.0] * 4 + [4000.0] * 4 + [11000.0] * 4,
                                            varying + varying[:4])],
                    note="Per-step dt overrides the case dt; includes dt = 0 (no movement)."),
        needle_case("step_rate_limited", steprate, "tach", dt60, hold(tmax, 90),
                    note="max_step_rate_hz 600 -> 200 deg/s, tighter than the 600 deg/s slew."),
        needle_case("wiggle_speedo_pegged", wig_speedo, "speedo", dt60, hold(smax + 30.0, 90), initial_angle=270.0,
                    t0=0.0, note="Speed above max: target swings between sweep and sweep - amplitude."),
        needle_case("wiggle_tach_pegged_late_clock", wig_tach, "tach", dt60, hold(tmax + 500.0, 60),
                    initial_angle=270.0, t0=1234.5,
                    note="Large clock value: the phase must still match (double precision for t)."),
        needle_case("wiggle_exactly_at_max", wig_tach, "tach", dt60, hold(tmax, 30), initial_angle=270.0, t0=0.1,
                    note="value == max_value is not pegged (strictly greater): no wiggle."),
        needle_case("wiggle_enter_and_leave", wig_speedo, "speedo", dt60,
                    hold(smax - 10.0, 20) + hold(smax + 1.0, 40) + hold(smax - 10.0, 30), initial_angle=259.2,
                    t0=0.05, note="Below max, pegged, then below again: wiggle only while above."),
        needle_case("wiggle_amplitude_zero", wig_off, "tach", dt60, hold(tmax + 500.0, 30), initial_angle=270.0,
                    t0=0.0, note="amplitude_deg 0 disables the wiggle."),
    ]
    return {"description": "Needle edge cases.", "kind": "needle", "cases": cases}


# --------------------------------------------------------------------------- LEDs


def led_case(name: str, snapshot: dict[str, Any], inputs: list[tuple],
             note: str | None = None) -> dict[str, Any]:
    """inputs: (t, rpm, max_rpm, signal[, hint]); hint defaults to 0 and is written only when set."""
    p = gm.LedParams.from_config(snapshot)
    steps = []
    for t, rpm, max_rpm, signal, *rest in inputs:
        hint = rest[0] if rest else gm.HINT_NONE
        frame = gm.led_frame(rpm, max_rpm, signal, t, p, hint)
        s: dict[str, Any] = {"t": t, "rpm": rpm, "max_rpm": max_rpm, "signal": signal}
        if hint:
            s["hint"] = hint
        s["leds"] = [list(c) for c in frame]
        steps.append(s)
    case: dict[str, Any] = {"name": name}
    if note:
        case["note"] = note
    case.update({"config": snapshot, "steps": steps})
    return case


def leds_file(cfg: dict[str, Any]) -> dict[str, Any]:
    snap = led_snapshot(cfg)
    p = gm.LedParams.from_config(snap)
    centers = [gm.led_center_rpm(i, p) for i in range(p.arc_led_count)]

    def sweep(max_rpm: float) -> list[tuple[float, float, float, bool]]:
        r = max_rpm + p.zone_start_offset_rpm
        y = centers[max(0, gm.red_first_led(max_rpm, p) - p.yellow_led_count)]
        flash = p.shift_flash_pct * max_rpm
        rpms = [0.0, centers[0] - 0.5, centers[0], y, r, flash - 1.0]
        rpms += [c for c in centers if c < flash][1::3]
        return [(0.0, rpm, max_rpm, True) for rpm in sorted(set(rpms)) if 0 <= rpm < flash]

    inputs_sweeps = []
    for m in (6000.0, 8500.0, 11500.0, 14000.0):
        inputs_sweeps += sweep(m)

    # Every LED center, exactly (lit uses >=), at max_rpm 14000 so nothing flashes.
    centers_eq = [(0.0, c, 14000.0, True) for c in centers]

    # Zone boundaries: red_start = 9000 exactly on center 13 (red from 13, yellow 10..12);
    # 300 (red from LED 0, no room for yellow); 11,700 and 13,000, above the last center
    # (11,667), still get LED 17 red with 3 yellows below it.
    boundaries = [(0.0, 0.0, 9000.0, True), (0.0, 0.0, 300.0, True), (0.0, 2000.0, 9000.0, True),
                  (0.0, 0.0, 11700.0, True), (0.0, 0.0, 13000.0, True)]

    # Shift LEDs at 8 Hz: period 0.125 s, on for [0, 0.0625). t values are exact binary fractions.
    # The arc keeps showing zones and rpm underneath; only the shift LEDs flash (spec 3c).
    flash_ts = [0.0, 0.03125, 0.0625 - 2**-20, 0.0625, 0.09375, 0.125, 1.0, 1.0625, 2.5 + 2**-10, 10.03125]
    flash = [(t, 8075.0, 8500.0, True, gm.HINT_UP) for t in flash_ts]
    flash += [(t, 3000.0, 8500.0, True, gm.HINT_DOWN) for t in flash_ts[:6]]
    flash += [(0.0, 9000.0, 8500.0, True), (0.03125, 13000.0, 8500.0, True),  # no hint: no flash at any rpm
              (0.0, 5700.0, 6000.0, True, gm.HINT_UP), (0.0, 13300.0, 14000.0, True, gm.HINT_DOWN)]

    off = [
        (0.0, 5000.0, 8500.0, False),  # no signal
        (0.0, 8400.0, 8500.0, False, gm.HINT_UP),  # no signal, hint ignored
        (0.0, 5000.0, 0.0, True),  # no car
        (0.0, 5000.0, -100.0, True, gm.HINT_DOWN),
    ]

    wrap = copy.deepcopy(snap)
    wrap["led_ring"]["first_led_index"] = 20
    wrap_inputs = [(0.0, 0.0, 8500.0, True), (0.0, 4000.0, 8500.0, True), (0.0, 8075.0, 8500.0, True, gm.HINT_UP),
                   (0.0625, 8075.0, 8500.0, True, gm.HINT_UP), (0.0, 3000.0, 8500.0, True, gm.HINT_DOWN)]

    cases = [
        led_case("zone_sweeps", snap, inputs_sweeps,
                 note="max_rpm 6000 (diesel), 8500, 11500, 14000 (above dial max); rpm at zone starts, LED centers, "
                      "and just below the flash threshold."),
        led_case("led_centers_equality", snap, centers_eq, note="rpm exactly at each LED center lights it (>=)."),
        led_case("zone_boundary_equality", snap, boundaries,
                 note="red_start exactly on an LED center makes it red; yellow is always the yellow_led_count LEDs "
                      "below red; red_start past the last center still leaves the last LED red."),
        led_case("shift_flash", snap, flash,
                 note="8 Hz flash on the shift LEDs only: red for hint 1, blue for hint -1; the arc is unchanged. "
                      "No hint, no flash, whatever the rpm."),
        led_case("off_states", snap, off, note="signal false, or max_rpm <= 0: all off, hint or not."),
        led_case("wrap_first_led_20", wrap, wrap_inputs,
                 note="first_led_index 20: arc LEDs are physical 20..23 then 0..13; shift LEDs 14..19."),
    ]
    return {"description": "LED ring frames.", "kind": "leds", "cases": cases}


def boot_leds_file(cfg: dict[str, Any]) -> dict[str, Any]:
    """Spec 3i. Steps carry boot_ms instead of rpm inputs; the case config adds boot.anim_ms."""

    def case(name: str, snap: dict[str, Any], ts: list[int], note: str) -> dict[str, Any]:
        p = gm.LedParams.from_config(snap)
        d = int(snap["boot"]["anim_ms"])
        steps = [{"boot_ms": t, "leds": [list(c) for c in gm.boot_led_frame(t, d, p)]} for t in ts]
        return {"name": name, "note": note, "config": snap, "steps": steps}

    snap = {**led_snapshot(cfg), "boot": {"anim_ms": 2400}}
    d = 2400
    # Every boundary of the 3-pass arc and the 16-segment shift timeline, the instant before
    # it, plus a spread of times inside, the clamps, and the held last frame.
    ts = {0, 1, d - 1, d, d + 500, -50}
    for k in range(1, 3):
        ts |= {k * d // 3 - 1, k * d // 3}
    for k in range(1, 16):
        ts |= {k * d // 16 - 1, k * d // 16}
    ts |= set(range(0, d, 37))
    odd = {**snap, "boot": {"anim_ms": 1000}}
    wrap = copy.deepcopy(odd)
    wrap["led_ring"]["first_led_index"] = 20
    odd_ts = sorted({0, 62, 63, 333, 334, 374, 375, 437, 438, 499, 500, 875, 937, 938, 999, 1000} | set(range(0, 1000, 23)))
    return {"description": "LED ring boot animation frames (spec 3i).", "kind": "leds", "cases": [
        case("boot_2400", snap, sorted(ts), "anim_ms 2400: every pass and segment boundary, both sides; "
                                            "negative t clamps to 0, t >= anim_ms holds the last frame."),
        case("boot_1000", odd, odd_ts, "anim_ms 1000: not a multiple of 3 or 16, so the integer divisions round."),
        case("boot_wrap_first_led_20", wrap, odd_ts[::3], "first_led_index 20: positions wrap round the ring."),
    ]}


# --------------------------------------------------------------------------- OLED gear flash

GEAR_FLASH_DRIVE_FPS = 30


def gear_flash_snapshot(cfg: dict[str, Any]) -> dict[str, Any]:
    return {"oled": _pick(cfg["oled"], ["upshift_flash_ms", "downshift_flash_ms",
                                        "shift_neutral_min_mph", "shift_neutral_max_ms"])}


# A gear-flash input: ("g", gear, speed_mph, t_ms) updates, ("q", t_ms) only queries,
# ("reset", t_ms) resets.
GfInput = tuple


def gear_flash_case(name: str, snapshot: dict[str, Any], inputs: list[GfInput],
                    note: str | None = None) -> dict[str, Any]:
    gf = gm.GearFlash.from_config(snapshot)
    steps = []
    for inp in inputs:
        s: dict[str, Any] = {}
        if inp[0] == "g":
            _, gear, speed, t = inp
            gf.update(gear, speed, t)
            s = {"t_ms": t, "gear": gear, "speed_mph": speed}
        elif inp[0] == "reset":
            t = inp[1]
            gf.reset()
            s = {"t_ms": t, "reset": True}
        elif inp[0] == "q":
            t = inp[1]
            s = {"t_ms": t}
        else:
            raise ValueError(inp)
        s["active"] = gf.active(t)
        steps.append(s)
    case: dict[str, Any] = {"name": name}
    if note:
        case["note"] = note
    case.update({"config": snapshot, "steps": steps})
    return case


def gear_flash_file(cfg: dict[str, Any]) -> dict[str, Any]:
    snap = gear_flash_snapshot(cfg)
    up, down = snap["oled"]["upshift_flash_ms"], snap["oled"]["downshift_flash_ms"]

    # The timed-flash cases below predate the shift-N rule; they run at speed 0, so their
    # forward -> N changes never start a shift-N invert and they test the timed flash alone.
    def g(gear: int, t: int, speed: float = 0) -> GfInput:
        return ("g", gear, speed, t)

    def q(t: int) -> GfInput:
        return ("q", t)

    def reset(t: int) -> GfInput:
        return ("reset", t)

    upshifts = [g(1, 0), g(1, 100), g(2, 1000), q(1001), q(1000 + up - 1), q(1000 + up), q(1300),
                g(3, 2000), g(4, 3000), g(5, 4000), g(6, 5000), g(10, 6000), q(6000 + up - 1), q(6000 + up)]
    downshifts = [g(6, 0), g(5, 500), q(500 + down - 1), q(500 + down), g(4, 1000), g(2, 2000),
                  q(2000 + down - 1), q(2000 + down), g(1, 3000), q(3000 + down - 1), q(3000 + down)]
    boundary = [g(2, 0), g(3, 1000), q(1000 + up - 1), q(1000 + up), q(1000 + up + 1),
                g(2, 2000), g(2, 2000 + down - 1), g(2, 2000 + down), g(2, 2000 + down + 1)]
    neutral_reverse = [g(0, 0), g(1, 100), g(0, 200), g(-1, 300), g(1, 400), g(2, 500), q(510),
                       g(-1, 1000), g(0, 1100), g(3, 1200), g(0, 1300), g(4, 1400), q(1450),
                       g(-1, 2000), g(2, 2100), g(0, 2200), g(-1, 2300), g(0, 2400)]
    first_gear = [g(4, 0), q(1), g(4, 50), g(5, 100), q(101)]
    first_after_neutral = [g(0, 0), g(0, 20), g(1, 40), g(2, 60), q(61)]
    during = [g(2, 0), g(3, 1000), g(2, 1050), q(1050 + down - 1), q(1050 + down), q(1000 + up - 1),
              g(3, 2000), g(4, 2100), q(2100 + up - 1), q(2100 + up),
              g(4, 3000), g(3, 3000), g(4, 3050), q(3050 + up - 1), q(3050 + up),
              g(5, 4000), g(0, 4100), q(4100), q(4000 + up - 1), q(4000 + up),
              g(2, 5000), g(3, 5000 + up), q(5000 + up + up - 1), q(5000 + up + up)]
    repeated = [g(2, 0), g(3, 100), g(3, 150), g(3, 300), g(3, 100 + up - 1), g(3, 100 + up), g(3, 400),
                g(3, 1000), g(3, 5000), q(5001)]
    signal_loss = [g(2, 0), g(3, 100), reset(150), q(151), g(4, 200), g(5, 300), q(301), reset(320), q(321),
                   g(1, 1000), g(2, 1100), q(1101), g(3, 1500), reset(1600), reset(1700), g(4, 2000), q(2001)]

    custom = copy.deepcopy(snap)
    custom["oled"]["upshift_flash_ms"] = 40
    custom["oled"]["downshift_flash_ms"] = 0
    custom_inputs = [g(1, 0), g(2, 10), q(49), q(50), g(1, 100), q(100), q(101), g(2, 200), g(1, 220), q(220),
                     q(239), q(240)]

    # The shared synthetic drive at 30 fps: no signal (race_on false) resets, as in the browser view.
    import drive_profile as dp
    n = int(LOOP_SECONDS * GEAR_FLASH_DRIVE_FPS) + GEAR_FLASH_DRIVE_FPS // 2
    drive: list[GfInput] = []
    for k in range(n):
        t_ms = round(k * 1000 / GEAR_FLASH_DRIVE_FPS)
        tel = dp.profile_at(k / GEAR_FLASH_DRIVE_FPS)
        # Speed quantized to 0.1 mph, as the serial protocol sends it.
        drive.append(g(int(tel.gear), t_ms, round(tel.speed_mph, 1)) if tel.race_on else reset(t_ms))

    # ---- shift-N invert (spec 5b). Defaults: min 5 mph, cap 1000 ms.
    nmin, nmax = snap["oled"]["shift_neutral_min_mph"], snap["oled"]["shift_neutral_max_ms"]
    v = 60  # comfortably above the threshold
    short_n = [g(3, 0, v), q(up), g(0, 500, v), q(501), g(0, 560, v - 1), g(0, 620, v - 2), q(679),
               g(4, 680, v - 2), q(681), q(680 + up - 1), g(4, 1000, v),
               g(4, 2000, v), g(0, 2010, v), q(2010 + 99), g(3, 2110, v), q(2111)]
    long_n = [g(2, 0, 30), g(0, 100, 30), q(100 + nmax - 1), g(0, 100 + nmax - 1, 29), q(100 + nmax),
              g(0, 100 + nmax, 29), g(0, 1500, 40), q(1600), g(3, 2000, 40), q(2001),
              g(0, 2500, 40), q(2500 + nmax - 1), q(2500 + nmax), g(0, 2500 + nmax + 200, 40)]
    coast = [g(1, 0, 10), g(0, 100, 4.9), g(0, 200, 4.0), g(0, 300, 6), q(400), g(1, 500, 8), g(0, 600, 0),
             g(0, 700, 0), q(800)]
    exact = [g(1, 0, 10), g(0, 100, nmin), q(150), g(0, 200, nmin), q(250),
             g(1, 1000, 10), g(0, 1100, 4.9), q(1150),
             g(1, 2000, 10), g(0, 2100, 5.1), q(2150)]
    drop = [g(3, 0, 50), g(0, 100, 40), g(0, 300, 20), q(399), g(0, 400, 4.9), q(401), g(0, 500, 30), q(600),
            g(0, 700, 60), g(4, 800, 35), g(0, 900, 30), q(901)]
    rev_n = [g(-1, 0, 8), g(0, 100, 8), g(0, 200, 10), q(300), g(1, 400, 10), g(0, 500, 10), q(501),
             g(2, 1000, 20), g(0, 1100, 20), g(-1, 1200, 20), q(1201), g(0, 1300, 20), q(1301)]
    start_n = [g(0, 0, 30), q(1), g(0, 100, 30), q(200), g(1, 300, 30), q(301), g(0, 400, 30), q(401),
               reset(500), g(0, 600, 30), q(601), g(0, 700, 30)]
    via_n = [g(3, 0, v), g(0, 100, v), q(199), g(4, 200, v), q(201), q(200 + up - 1),
             g(4, 1000, v), g(0, 1050, v), g(3, 1100, v), q(1101), q(1100 + down - 1),
             g(3, 2000, v), g(0, 2000, v), g(4, 2000, v), q(2001)]
    direct = [g(3, 0, v), g(4, 100, v), q(100 + up - 1), q(100 + up), g(3, 500, v), q(500 + down - 1),
              q(500 + down), g(5, 1000, v), g(5, 1100, v), q(1000 + up)]
    overlap = [g(2, 0, 40), g(3, 100, 40), g(0, 200, 40), q(201), g(0, 250, 4), q(251), q(100 + up - 1),
               q(100 + up), g(0, 400, 40), q(401)]
    reset_n = [g(3, 0, v), g(0, 100, v), q(150), reset(200), q(201), g(0, 300, v), q(301), g(2, 400, v),
               g(0, 500, v), q(501), reset(600), q(600)]
    custom_n = copy.deepcopy(snap)
    custom_n["oled"]["shift_neutral_min_mph"] = 2.5
    custom_n["oled"]["shift_neutral_max_ms"] = 300
    custom_n_inputs = [g(1, 0, 10), g(0, 10, 2.5), q(309), q(310), g(1, 400, 3), g(0, 410, 2.4), q(411)]
    cap0 = copy.deepcopy(snap)
    cap0["oled"]["shift_neutral_max_ms"] = 0
    cap0_inputs = [g(2, 0, v), g(0, 10, v), q(10), g(0, 11, v), q(12)]

    cases = [
        gear_flash_case("upshifts", snap, upshifts, note=f"Forward -> higher forward: on for {up} ms, end exclusive."),
        gear_flash_case("downshifts", snap, downshifts,
                        note=f"Forward -> lower forward (also skipping gears): on for {down} ms, end exclusive."),
        gear_flash_case("end_boundary_exclusive", snap, boundary,
                        note="On at start + duration - 1, off at exactly start + duration, both as a query "
                             "and as a same-gear update."),
        gear_flash_case("neutral_and_reverse", snap, neutral_reverse,
                        note="Changes to or from R (-1) or N (0) never flash; 3 -> N -> 4 doesn't either."),
        gear_flash_case("first_gear_no_flash", snap, first_gear,
                        note="The first gear seen after construction doesn't flash; the next change does."),
        gear_flash_case("first_after_neutral", snap, first_after_neutral, note="N -> 1 no flash, 1 -> 2 flashes."),
        gear_flash_case("change_during_flash", snap, during,
                        note="A new change restarts the timer with its own duration; a change to N mid-flash "
                             "doesn't cancel it."),
        gear_flash_case("repeated_same_gear", snap, repeated, note="Repeating a gear neither starts nor extends a flash."),
        gear_flash_case("signal_loss_reset", snap, signal_loss,
                        note="reset() (no signal) ends any flash and forgets the gear: the next gear doesn't flash."),
        gear_flash_case("custom_durations", custom, custom_inputs,
                        note="upshift 40 ms; downshift 0 ms never shows."),
        gear_flash_case("drive_profile_30fps", snap, drive,
                        note="pc/drive_profile.py, one loop plus 0.5 s at 30 fps (t_ms rounded, speed rounded to "
                             "0.1 mph). race_on false resets, as the browser view does. The profile never passes "
                             "through N while moving, so only timed flashes appear."),
        gear_flash_case("shift_n_short", snap, short_n,
                        note="3 -> N -> 4 while moving: inverted for exactly the N run (on from the N update, "
                             "off at the 4 update), and landing on 4 adds no timed flash. A 100 ms N in "
                             "4 -> N -> 3 likewise."),
        gear_flash_case("shift_n_cap", snap, long_n,
                        note=f"N held while moving: on for [start, start + {nmax}) ms, then off for the rest of "
                             "that N run; a new N run from a forward gear starts a new window."),
        gear_flash_case("shift_n_coasting_slow", snap, coast,
                        note=f"Forward -> N below {nmin} mph never inverts, even if speed later rises in the "
                             "same N run."),
        gear_flash_case("shift_n_speed_threshold_exact", snap, exact,
                        note=f"Speed exactly {nmin} mph counts as moving (>=); 4.9 doesn't; 5.1 does."),
        gear_flash_case("shift_n_speed_drop_latches", snap, drop,
                        note="Speed falls below the threshold mid-N: off, and stays off for that N run even when "
                             "speed rises again. The next N run from a forward gear inverts again."),
        gear_flash_case("shift_n_from_reverse", snap, rev_n,
                        note="R -> N never inverts, at any speed; forward -> N -> R -> N: the second N run began "
                             "from R, so it doesn't either."),
        gear_flash_case("shift_n_at_start", snap, start_n,
                        note="N as the first gear after construction or reset() never inverts (no gear before it)."),
        gear_flash_case("shift_n_no_timed_flash_on_landing", snap, via_n,
                        note="forward -> N -> forward: the N period was the flash; landing doesn't start a timed "
                             "flash (up or down), even when the N lasts 0 ms."),
        gear_flash_case("direct_shift_still_timed", snap, direct,
                        note="Direct forward -> forward changes while moving keep the timed flash."),
        gear_flash_case("timed_flash_or_shift_n", snap, overlap,
                        note="A timed flash still running when N arrives keeps the box on after the shift-N "
                             "invert latches off; active() is the OR of both."),
        gear_flash_case("shift_n_reset", snap, reset_n,
                        note="reset() during a shift-N invert ends it; N right after reset doesn't invert."),
        gear_flash_case("shift_n_custom", custom_n, custom_n_inputs,
                        note="shift_neutral_min_mph 2.5 (exactly 2.5 counts, 2.4 doesn't), shift_neutral_max_ms 300."),
        gear_flash_case("shift_n_cap_zero", cap0, cap0_inputs,
                        note="shift_neutral_max_ms 0: the shift-N invert never shows."),
    ]
    return {"description": "OLED gear-change flash (docs/gauge_model.md section 5).", "kind": "gear_flash",
            "cases": cases}


# --------------------------------------------------------------------------- output


def dumps(doc: dict[str, Any]) -> str:
    """Readable JSON: structure indented, but each step on one line."""
    def one(x: Any) -> str:
        return json.dumps(x, separators=(", ", ": "))

    lines = ["{"]
    keys = [k for k in doc if k != "cases"]
    for k in keys:
        lines.append(f"  {json.dumps(k)}: {one(doc[k])},")
    lines.append('  "cases": [')
    for ci, case in enumerate(doc["cases"]):
        lines.append("    {")
        for k, v in case.items():
            if k == "steps":
                continue
            lines.append(f"      {json.dumps(k)}: {one(v)},")
        lines.append('      "steps": [')
        steps = case["steps"]
        for si, s in enumerate(steps):
            lines.append(f"        {one(s)}{',' if si < len(steps) - 1 else ''}")
        lines.append("      ]")
        lines.append("    }" + ("," if ci < len(doc["cases"]) - 1 else ""))
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def build_all(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        "needle_tach_drive.json": drive_file(cfg, "tach"),
        "needle_speedo_drive.json": drive_file(cfg, "speedo"),
        "needle_edge_cases.json": edge_file(cfg),
        "leds_basic.json": leds_file(cfg),
        "leds_boot.json": boot_leds_file(cfg),
        "gear_flash.json": gear_flash_file(cfg),
    }


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.mkdir(parents=True, exist_ok=True)
    for name, doc in build_all(load_config()).items():
        text = dumps(doc)
        json.loads(text)  # sanity: valid JSON
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        n = sum(len(c["steps"]) for c in doc["cases"])
        print(f"wrote {out / name}: {len(doc['cases'])} cases, {n} steps")


if __name__ == "__main__":
    main()
