"""Python reference implementation of docs/gauge_model.md (needles, LED ring, OLED gear flash).

This is the reference that tools/gen_vectors.py uses to write tests/vectors/*.json.
The browser (pc/web/gauge_model.js) and firmware (firmware/lib/gauge_core/) must
reproduce those vectors. If the behavior changes, change docs/gauge_model.md, this
file, and the vectors first.

Numerics: the needle model uses Python floats (IEEE double). The firmware C++ uses
float, so needle vectors are compared within 0.01 degrees. LED outputs are integers
and must match exactly; zone/center math is done in double here (see
tests/vectors/README.md for why the C++ should do the same).

No dependencies beyond the standard library.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

Color = tuple[int, int, int]

GREEN: Color = (0, 255, 0)
YELLOW: Color = (255, 160, 0)
RED: Color = (255, 0, 0)
BLUE: Color = (0, 0, 255)
OFF: Color = (0, 0, 0)

HINT_UP = 1
HINT_NONE = 0
HINT_DOWN = -1

ZONE_GREEN = "green"
ZONE_YELLOW = "yellow"
ZONE_RED = "red"
ZONE_COLORS: dict[str, Color] = {ZONE_GREEN: GREEN, ZONE_YELLOW: YELLOW, ZONE_RED: RED}


# --------------------------------------------------------------------------- params


@dataclass(frozen=True)
class GaugeParams:
    """Value-to-angle mapping for one dial (spec section 1)."""

    min_value: float
    max_value: float
    sweep_deg: float

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any], gauge: str) -> "GaugeParams":
        g = cfg[gauge]
        return cls(float(g["min_value"]), float(g["max_value"]), float(g["sweep_deg"]))


def display_tach_values(rpm: float, max_rpm: float, cfg: Mapping[str, Any]) -> tuple[float, float]:
    """Return RPM and redline values used by the tach needle and LED ring."""
    scaling = cfg["tach_scaling"]
    factor = float(scaling["high_rpm_factor"]) if max_rpm > float(scaling["threshold_rpm"]) else 1.0
    return rpm * factor, max_rpm * factor


def shift_rpm_or_fallback(shift_rpm: float, max_rpm: float, cfg: Mapping[str, Any]) -> float:
    """Spec 3g: the LED ring's reference rpm. 0 means "not sent": fallback_frac * max_rpm."""
    return shift_rpm if shift_rpm > 0 else float(cfg["shift_light"]["fallback_frac"]) * max_rpm


@dataclass(frozen=True)
class NeedleParams:
    """Needle motion constants (spec section 2)."""

    lag_tau_s: float
    max_slew_deg_per_s: float
    max_step_rate_hz: float
    total_steps: float
    total_travel_deg: float

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "NeedleParams":
        n, m = cfg["needle"], cfg["motor"]
        return cls(
            lag_tau_s=float(n["lag_tau_s"]),
            max_slew_deg_per_s=float(n["max_slew_deg_per_s"]),
            max_step_rate_hz=float(n["max_step_rate_hz"]),
            total_steps=float(m["total_steps"]),
            total_travel_deg=float(m["total_travel_deg"]),
        )

    @property
    def max_rate_deg_per_s(self) -> float:
        return min(
            self.max_slew_deg_per_s,
            self.max_step_rate_hz * self.total_travel_deg / self.total_steps,
        )


@dataclass(frozen=True)
class LedParams:
    """LED ring constants (spec section 3)."""

    tach_min: float
    tach_max: float
    count: int
    first_led_index: int
    arc_led_count: int
    base_brightness: int
    lit_brightness: int
    yellow_led_count: int
    zone_start_offset_rpm: float
    shift_flash_pct: float
    shift_flash_hz: float

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "LedParams":
        t, r, l = cfg["tach"], cfg["redline"], cfg["led_ring"]
        return cls(
            tach_min=float(t["min_value"]),
            tach_max=float(t["max_value"]),
            count=int(l["count"]),
            first_led_index=int(l["first_led_index"]),
            arc_led_count=int(l["arc_led_count"]),
            base_brightness=int(l["base_brightness"]),
            lit_brightness=int(l["lit_brightness"]),
            yellow_led_count=int(l["yellow_led_count"]),
            zone_start_offset_rpm=float(r["zone_start_offset_rpm"]),
            shift_flash_pct=float(r["shift_flash_pct"]),
            shift_flash_hz=float(r["shift_flash_hz"]),
        )


# --------------------------------------------------------------------------- needles


def value_to_angle(value: float, gauge: GaugeParams | Mapping[str, Any]) -> float:
    """Spec section 1: clamp to the dial range, map linearly onto 0..sweep_deg."""
    if not isinstance(gauge, GaugeParams):
        gauge = GaugeParams(float(gauge["min_value"]), float(gauge["max_value"]), float(gauge["sweep_deg"]))
    frac = (value - gauge.min_value) / (gauge.max_value - gauge.min_value)
    frac = min(1.0, max(0.0, frac))
    return frac * gauge.sweep_deg


@dataclass(frozen=True)
class PegWiggleParams:
    """Spec section 1b: a pegged needle oscillates just below full scale."""

    amplitude_deg: float
    hz: float

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "PegWiggleParams | None":
        """None when the config has no peg_wiggle block (older vector snapshots)."""
        w = cfg.get("peg_wiggle")
        if w is None:
            return None
        return cls(float(w["amplitude_deg"]), float(w["hz"]))


def peg_wiggle_deg(value: float, gauge: GaugeParams, t: float, params: PegWiggleParams | None) -> float:
    """Degrees to subtract from the target: 0 unless value > max_value, then
    amplitude * (1 - cos(2 pi hz t)) / 2, so the target swings between full scale and
    full scale - amplitude. t is the caller's clock in seconds."""
    if params is None or not value > gauge.max_value:  # NaN: no wiggle, as in C++ and JS
        return 0.0
    return params.amplitude_deg * 0.5 * (1.0 - math.cos(2.0 * math.pi * params.hz * t))


def needle_target(value: float, gauge: GaugeParams, t: float, wiggle: PegWiggleParams | None) -> float:
    """value_to_angle plus the peg wiggle: what the needle filter is fed."""
    return value_to_angle(value, gauge) - peg_wiggle_deg(value, gauge, t, wiggle)


class Needle:
    """Spec section 2: first-order lag, then a slew/step-rate clamp. Angle starts at 0."""

    def __init__(self, params: NeedleParams, angle: float = 0.0) -> None:
        self.params = params
        self.angle = float(angle)

    def step(self, target_deg: float, dt: float) -> float:
        p = self.params
        if p.lag_tau_s <= 0:
            alpha = 1.0
        else:
            alpha = 1.0 - math.exp(-dt / p.lag_tau_s)
        desired = self.angle + (target_deg - self.angle) * alpha
        max_move = p.max_rate_deg_per_s * dt
        delta = min(max_move, max(-max_move, desired - self.angle))
        self.angle = self.angle + delta
        return self.angle


# --------------------------------------------------------------------------- LED ring


def led_center_rpm(i: int, params: LedParams) -> float:
    """RPM at the center of arc LED i's slice. Evaluation order matches the spec exactly."""
    return params.tach_min + (i + 0.5) / params.arc_led_count * (params.tach_max - params.tach_min)


def red_first_led(max_rpm: float, params: LedParams) -> int:
    """Spec 3a: the first red arc LED, the first whose center is >= red_start, but never
    past the last LED, so at least one is always red."""
    red_start = max_rpm + params.zone_start_offset_rpm
    for i in range(params.arc_led_count):
        if led_center_rpm(i, params) >= red_start:
            return i
    return params.arc_led_count - 1


def zones(max_rpm: float, params: LedParams) -> list[str]:
    """Zone name for each arc LED i = 0..arc_led_count-1 (spec 3a): red from red_first_led,
    yellow for the yellow_led_count LEDs just below it, green below that."""
    red_first = red_first_led(max_rpm, params)
    out = []
    for i in range(params.arc_led_count):
        if i >= red_first:
            out.append(ZONE_RED)
        elif i >= red_first - params.yellow_led_count:
            out.append(ZONE_YELLOW)
        else:
            out.append(ZONE_GREEN)
    return out


def scale(color: Color, b: int) -> Color:
    """Spec 3b: integer brightness scaling, identical in every language."""
    return tuple((c * b + 127) // 255 for c in color)  # type: ignore[return-value]


def flash_on(t: float, params: LedParams) -> bool:
    """Spec 3c: flash phase; on for the first half of each period."""
    return math.floor(t * params.shift_flash_hz * 2) % 2 == 0


def physical_index(i: int, params: LedParams) -> int:
    """Physical LED index for ring position i from arc LED 0 (wraps around the ring).
    0..arc_led_count-1 are the tach arc; the rest are the shift LEDs below the dial."""
    return (params.first_led_index + i) % params.count


def fallback_hint(rpm: float, max_rpm: float, params: LedParams) -> int:
    """Spec 3c: the shift hint when the PC didn't send one (4/5-field serial lines, the
    browser demo): up from shift_flash_pct * max_rpm (max_rpm = the shift rpm, see 3g),
    never down (that needs the PC's per-car map)."""
    return HINT_UP if max_rpm > 0 and rpm >= params.shift_flash_pct * max_rpm else HINT_NONE


def led_frame(rpm: float, max_rpm: float, signal: bool, t: float, params: LedParams,
              hint: int = HINT_NONE) -> list[Color]:
    """Full ring frame: `count` (r, g, b) tuples indexed by physical LED position."""
    frame: list[Color] = [OFF] * params.count
    if not signal or max_rpm <= 0:  # spec 3d
        return frame

    for i, zone in enumerate(zones(max_rpm, params)):  # spec 3a/3b
        lit = rpm >= led_center_rpm(i, params)
        b = params.lit_brightness if lit else params.base_brightness
        frame[physical_index(i, params)] = scale(ZONE_COLORS[zone], b)

    if hint != HINT_NONE and flash_on(t, params):  # spec 3c: shift LEDs only
        color = scale(RED if hint > 0 else BLUE, params.lit_brightness)
        for j in range(params.arc_led_count, params.count):
            frame[physical_index(j, params)] = color
    return frame


def boot_led_frame(t_ms: int, duration_ms: int, params: LedParams) -> list[Color]:
    """Spec 3i: the boot self-test at t_ms into a boot of duration_ms. Integer math only.
    Arc: green, yellow, red fills, clockwise. Shift LEDs: blue fill counterclockwise, one
    flash, red fill clockwise, one flash. Holds the last frame from duration_ms on."""
    frame: list[Color] = [OFF] * params.count
    d = int(duration_ms)
    if d <= 0:
        return frame
    t = min(max(int(t_ms), 0), d - 1)
    a, s = params.arc_led_count, params.count - params.arc_led_count
    lit = params.lit_brightness

    colors = (GREEN, YELLOW, RED)
    n_pass = t * 3 // d
    n = min(a, (t * 3 - n_pass * d) * a // d + 1)
    for i in range(a):
        c = colors[n_pass] if i < n else (colors[n_pass - 1] if n_pass > 0 else None)
        if c is not None:
            frame[physical_index(i, params)] = scale(c, lit)

    if s > 0:
        seg = t * 16 // d
        if seg < 6:  # blue fill, counterclockwise from the last shift LED
            n = min(s, t * 16 * s // (6 * d) + 1)
            for m in range(n):
                frame[physical_index(a + s - 1 - m, params)] = scale(BLUE, lit)
        elif seg == 7 or seg == 15:  # the one flash (seg 6 and 14 are its off half)
            color = scale(BLUE if seg == 7 else RED, lit)
            for j in range(a, a + s):
                frame[physical_index(j, params)] = color
        elif 8 <= seg < 14:  # red fill, clockwise from the first shift LED
            n = min(s, (t * 16 - 8 * d) * s // (6 * d) + 1)
            for m in range(n):
                frame[physical_index(a + m, params)] = scale(RED, lit)
    return frame


# --------------------------------------------------------------------------- OLED gear flash


@dataclass(frozen=True)
class GearFlashParams:
    """OLED gear-box invert constants (spec section 5). Times are integer milliseconds;
    shift_neutral_min_mph is mph, compared as a double."""

    upshift_flash_ms: int
    downshift_flash_ms: int
    shift_neutral_min_mph: float
    shift_neutral_max_ms: int

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "GearFlashParams":
        o = cfg["oled"]
        return cls(int(o["upshift_flash_ms"]), int(o["downshift_flash_ms"]),
                   float(o["shift_neutral_min_mph"]), int(o["shift_neutral_max_ms"]))


class GearFlash:
    """Spec section 5: the OLED gear box inverts around gear changes.

    Two sources, OR'd by active(t_ms):
      - timed flash: a forward -> different forward change, upshift_flash_ms / downshift_flash_ms;
      - shift-N: while in an N run that began from a forward gear, as long as the speed
        stays >= shift_neutral_min_mph and for at most shift_neutral_max_ms.

    update(gear, speed_mph, t_ms) on each telemetry frame (repeats are no-ops),
    active(t_ms) when drawing, reset() when the signal is lost. Ends are exclusive.
    """

    def __init__(self, params: GearFlashParams) -> None:
        self.params = params
        self.reset()

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "GearFlash":
        return cls(GearFlashParams.from_config(cfg))

    def reset(self) -> None:
        self.last_gear: int | None = None
        self.flashing = False
        self.flash_start_ms = 0
        self.flash_dur_ms = 0
        self.n_inverting = False
        self.n_start_ms = 0

    def update(self, gear: int, speed_mph: float, t_ms: int) -> None:
        p = self.params
        # Timed flash (spec 5a).
        if self.flashing and t_ms - self.flash_start_ms >= self.flash_dur_ms:
            self.flashing = False
        last = self.last_gear
        if last is not None and gear != last and last >= 1 and gear >= 1:
            self.flashing = True
            self.flash_start_ms = t_ms
            self.flash_dur_ms = p.upshift_flash_ms if gear > last else p.downshift_flash_ms
        # Shift-N invert (spec 5b).
        if gear == 0:
            if last is not None and last != 0:  # an N run begins
                self.n_inverting = last >= 1
                self.n_start_ms = t_ms
            if self.n_inverting and (t_ms - self.n_start_ms >= p.shift_neutral_max_ms
                                     or speed_mph < p.shift_neutral_min_mph):
                self.n_inverting = False  # latched off for the rest of this N run
        else:
            self.n_inverting = False
        self.last_gear = gear

    def active(self, t_ms: int) -> bool:
        timed = self.flashing and t_ms - self.flash_start_ms < self.flash_dur_ms
        shift_n = self.n_inverting and t_ms - self.n_start_ms < self.params.shift_neutral_max_ms
        return timed or shift_n
