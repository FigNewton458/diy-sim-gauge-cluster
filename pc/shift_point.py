"""Per-car shift map, learned live: power curve + gear ratios -> shift hints
(docs/gauge_model.md section 3g).

Game-agnostic: works on any Telemetry that carries power_w, throttle, clutch and
drive_wheel_rad_s. Sources that don't get the fallback only.

Per car (car_id, max_rpm), remembered for the session (last 16 cars):

Power curve. Only full-throttle, clutch-out, forward-gear samples count. rpm is
binned (bin_rpm wide); positive power goes into the bin (last 64 samples, median
used). Power <= 0 is a fuel cut: brief ones happen during shifts, but the run of
bins at the top of the sampled range (at or above half of max_rpm) where at least
limiter_neg_frac of the samples are cuts is the rev limiter; it and everything above
it are ignored. A cut-heavy bin with full-power bins above it is shift noise.

Car-level shift rpm (shift_rpm; the LED arc's red zone, and the upshift point when a
gear can't be worked out yet): the centre of the last bin of the contiguous run,
from the peak-power bin upward, whose median power stays >= plateau_frac * peak.
"Confirmed" once a bin past that plateau exists (power seen dropping) or the limiter
was found; unconfirmed, it's max(fallback, plateau end); with no curve yet, the
fallback, fallback_frac * max_rpm.

Gear ratios. rpm / driven-wheel speed, per gear, clutch out (median of the last 64);
exact even with wheelspin, unlike rpm / road speed.

Road speed per wheel speed (one per car, effectively the tire radius). Only the gear map
page uses it, to draw the gear lines in mph: the median over low-slip samples (slip ratio
under _LOW_SLIP), or until there are enough of those, the 75th percentile of all samples,
since wheelspin pulls the value down. On the 2026-11-01 recordings low-slip landed within
0.2-0.5% of the real rpm on low-slip samples; a plain median was off by 1.6-4.7%.

Shift hints. At a given road speed, wheel thrust is engine power / speed in any
gear, so comparing power at the rpm each gear would give is enough:
  - upshift rpm for gear g: the lowest rpm from the power peak up where the power at
    rpm * ratio[g+1] / ratio[g] is >= the power at rpm; if there is no such rpm
    below the limiter, the top of the curve ("rev it out"). Before gear g+1's ratio
    is known (the first pull) or while the curve is unconfirmed: the car-level
    shift rpm.
  - UP when rpm >= shift_flash_pct * upshift rpm(g).
  - DOWN when gear g-1's ratio is known and, at rpm_down = rpm * ratio[g-1] / ratio[g],
    power(rpm_down) >= (1 + downshift_margin) * power(rpm), with rpm_down below
    shift_flash_pct * upshift rpm(g-1) (so it wouldn't ask straight back up). Both
    powers must be on the learned curve. Optionally only on throttle.
  - UP wins over DOWN.
  - Timeout (HintTimeout): a hint left on for hint_timeout_s goes dark until a gear
    change, a different hint (direction or downshift target), or hint_rearm_s with the
    raw hint off. Gaps shorter than hint_rearm_s count as "still on". This covers top
    gear at the limiter (FH6 doesn't report the gear count) and deliberate holds. It
    needs packet times: update(t, now_s); without now_s there is no timeout. Only the
    LEDs (shift_hint, shift_gear) go dark; the OLED follows steady_hint and steady_gear,
    the same hint and target without the timeout.
  - Downshift target (shift_gear, shown on the OLED; it doesn't change when DOWN fires):
    start at g-1 and step down while the next lower gear is mapped, stays below
    shift_flash_pct * its own upshift rpm, and gives >= (1 + downshift_margin) times the
    power of the gear chosen so far. Usually g-1; two or more down when braking hard.
  - OLED shift numbers (oled_up_rpm, oled_down_rpm; docs/gauge_model.md 5e), only once the
    map exists and the gears involved are known, otherwise 0 (not shown). Up: upshift rpm(g),
    which needs g+1's ratio, so the number stays blank in top gear. Down: the highest rpm
    in gear g where DOWN would fire (0 if it never does).

Checked against the 2026-11-01 recordings: car-level shift rpm within -150..+420 rpm
of the game's automatic upshifts; per-gear upshifts mostly land at the limiter (the
gears are close enough that the next gear never makes more power before it).
"""

from __future__ import annotations

import dataclasses
import statistics
from bisect import bisect_left
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass
from typing import Any, Mapping

from telemetry import Telemetry

HINT_UP = 1
HINT_NONE = 0
HINT_DOWN = -1

_SAMPLES_PER_BIN = 64
_MAX_CARS = 16
_RECOMPUTE_EVERY = 30  # learning packets between recomputations (~3 per second at full rate)
# Below this (~7-8 mph) the clutch can still be slipping off the line without FH6 reporting
# it (AZ-1 on 2026-11-01: 1st gear read 289 at 5 rad/s, 101.6 from 10 up).
_MIN_WHEEL_RAD_S = 10.0
_SCAN_STEP_RPM = 25.0
_LOW_SLIP = 0.05
_ROAD_SAMPLES = 512


@dataclass(frozen=True)
class ShiftLightParams:
    fallback_frac: float
    min_throttle: float
    bin_rpm: float
    min_samples: int
    plateau_frac: float
    limiter_neg_frac: float
    min_span_frac: float
    min_shift_frac: float
    min_ratio_samples: int
    downshift_margin: float
    downshift_require_throttle: bool
    shift_flash_pct: float  # from the redline section: the hint fires this early
    hint_timeout_s: float = 2.0
    hint_rearm_s: float = 1.0

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "ShiftLightParams":
        s = cfg["shift_light"]
        return cls(float(s["fallback_frac"]), float(s["min_throttle"]), float(s["bin_rpm"]),
                   int(s["min_samples"]), float(s["plateau_frac"]), float(s["limiter_neg_frac"]),
                   float(s["min_span_frac"]), float(s["min_shift_frac"]), int(s["min_ratio_samples"]),
                   float(s["downshift_margin"]),
                   bool(s["downshift_require_throttle"]), float(cfg["redline"]["shift_flash_pct"]),
                   float(s["hint_timeout_s"]), float(s["hint_rearm_s"]))


def fallback_shift_rpm(max_rpm: float, params: ShiftLightParams) -> float:
    return params.fallback_frac * max_rpm


@dataclass(frozen=True)
class Estimate:
    shift_rpm: float
    learned: bool  # False: fallback only
    confirmed: bool  # power drop or limiter seen above the plateau
    limiter_rpm: float | None


class CarCurve:
    """Full-throttle power samples and gear ratios for one car."""

    def __init__(self, max_rpm: float, params: ShiftLightParams) -> None:
        self.max_rpm, self.p = max_rpm, params
        self.bins: dict[int, deque[float]] = defaultdict(lambda: deque(maxlen=_SAMPLES_PER_BIN))
        self.cuts: dict[int, int] = defaultdict(int)
        self.ratio_samples: dict[int, deque[float]] = defaultdict(lambda: deque(maxlen=_SAMPLES_PER_BIN))
        self.road_low_slip: deque[float] = deque(maxlen=_ROAD_SAMPLES)  # mph per wheel rad/s
        self.road_all: deque[float] = deque(maxlen=_ROAD_SAMPLES)
        self.mph_per_rad_s: float | None = None
        self.map_losses = 0  # times a mapped car fell back to unmapped; a healthy car stays at 0
        self.samples = 0  # power samples
        self._updates = 0
        self.estimate = Estimate(fallback_shift_rpm(max_rpm, params), False, False, None)
        self.ratios: dict[int, float] = {}
        self._xs: list[float] = []  # learned curve: bin centres (rpm) and median power
        self._ys: list[float] = []
        self._peak_x = 0.0
        self._upshift: dict[int, float] = {}
        self._downshift: dict[int, float] = {}

    # ------------------------------------------------------------------ learning

    def add_power(self, rpm: float, power_w: float) -> None:
        b = int(rpm // self.p.bin_rpm)
        if power_w <= 0:
            self.cuts[b] += 1
        else:
            self.bins[b].append(power_w)
        self.samples += 1

    def add_ratio(self, gear: int, rpm: float, wheel_rad_s: float) -> None:
        self.ratio_samples[gear].append(rpm / wheel_rad_s)

    def add_road(self, speed_mph: float, wheel_rad_s: float, slip: float) -> None:
        k = speed_mph / wheel_rad_s
        self.road_all.append(k)
        if slip < _LOW_SLIP:
            self.road_low_slip.append(k)

    def tick(self) -> None:
        """Called once per learning packet; recomputes every _RECOMPUTE_EVERY."""
        self._updates += 1
        if self._updates % _RECOMPUTE_EVERY == 0:
            self.recompute()

    def recompute(self) -> None:
        was_mapped = self.mapped()
        self.estimate = self.compute()
        if was_mapped and not self.mapped():
            self.map_losses += 1
        self.ratios = {g: statistics.median(v) for g, v in self.ratio_samples.items()
                       if len(v) >= self.p.min_ratio_samples}
        self._upshift = {}
        self._downshift = {}
        if len(self.road_low_slip) >= self.p.min_ratio_samples:
            self.mph_per_rad_s = statistics.median(self.road_low_slip)
        elif len(self.road_all) >= self.p.min_ratio_samples:
            self.mph_per_rad_s = sorted(self.road_all)[len(self.road_all) * 3 // 4]

    def compute(self) -> Estimate:
        p, w = self.p, self.p.bin_rpm
        fallback = fallback_shift_rpm(self.max_rpm, p)
        # The limiter is a ceiling: the lowest bin of the run of cut-dominated bins at the TOP of
        # the sampled range. A cut-dominated bin with full-power bins above it is shift noise
        # (live 2026-11-01, F355: a sparsely sampled 5,100-5,900 rpm bin with a few flat-shift
        # cuts was taken as the limiter, throwing away a learned map again and again).
        limiter = None
        for b in sorted(set(self.cuts) | set(self.bins), reverse=True):
            n_cut, n = self.cuts.get(b, 0), self.cuts.get(b, 0) + len(self.bins.get(b, ()))
            if n < p.min_samples:
                continue  # too few samples to say either way
            if b * w >= 0.5 * self.max_rpm and n_cut >= p.limiter_neg_frac * n:
                limiter = b
            else:
                break
        curve = {b: statistics.median(v) for b, v in self.bins.items()
                 if len(v) >= p.min_samples and (limiter is None or b < limiter)}
        self._xs = [(b + 0.5) * w for b in sorted(curve)]
        self._ys = [curve[b] for b in sorted(curve)]
        if not curve or (max(curve) - min(curve) + 1) * w < p.min_span_frac * self.max_rpm:
            self._xs, self._ys = [], []
            return Estimate(fallback, False, False, None if limiter is None else limiter * w)
        peak = max(curve.values())
        end = max(curve, key=curve.get)
        self._peak_x = (end + 0.5) * w
        confirmed = False
        for b in sorted(c for c in curve if c > end):
            if curve[b] >= p.plateau_frac * peak:
                end = b
            else:
                confirmed = True
                break
        if limiter is not None:
            confirmed = True
        shift = (end + 0.5) * w
        if shift < p.min_shift_frac * self.max_rpm:
            # Implausibly low: noisy early data (live 2026-11-01, a fresh car "learned" 4250 of 9500
            # off the launch for a few seconds). Every real car so far was >= 0.76 * max_rpm.
            confirmed = False
        if not confirmed:
            shift = max(fallback, shift)
        return Estimate(shift, True, confirmed, None if limiter is None else limiter * w)

    # ------------------------------------------------------------------ using the map

    def power_at(self, rpm: float) -> float | None:
        """Learned full-throttle power, linearly interpolated; None off the learned range."""
        xs, ys = self._xs, self._ys
        if not xs or rpm < xs[0] or rpm > xs[-1]:
            return None
        i = bisect_left(xs, rpm)
        if xs[i] == rpm:
            return ys[i]
        return ys[i - 1] + (ys[i] - ys[i - 1]) * (rpm - xs[i - 1]) / (xs[i] - xs[i - 1])

    def mapped(self) -> bool:
        return self.estimate.learned and self.estimate.confirmed and bool(self._xs)

    def upshift_rpm(self, gear: int) -> float:
        """Spec 3g: where to leave `gear`; the car-level shift rpm until the map says better."""
        if gear in self._upshift:
            return self._upshift[gear]
        out = self.estimate.shift_rpm
        r, r_next = self.ratios.get(gear), self.ratios.get(gear + 1)
        if self.mapped() and r and r_next:
            k = r_next / r
            rpm, top = self._peak_x, self._xs[-1]
            out = top  # no crossover below the limiter: rev it out
            while rpm <= top:
                here, there = self.power_at(rpm), self.power_at(rpm * k)
                if here is None or there is None:
                    out = self.estimate.shift_rpm  # can't tell yet (low rpm not mapped)
                    break
                if there >= here:
                    out = rpm
                    break
                rpm += _SCAN_STEP_RPM
        self._upshift[gear] = out
        return out

    def map_status(self) -> str:
        if self.mapped():
            return "mapped"
        return "learning" if self.estimate.learned else "fallback"

    def hint(self, gear: int, rpm: float, throttle: float) -> int:
        p = self.p
        if gear < 1:
            return HINT_NONE
        if rpm >= p.shift_flash_pct * self.upshift_rpm(gear):
            return HINT_UP
        r, r_down = self.ratios.get(gear), self.ratios.get(gear - 1)
        if gear < 2 or not self.mapped() or not r or not r_down:
            return HINT_NONE
        if p.downshift_require_throttle and throttle < 0.5:
            return HINT_NONE
        rpm_down = rpm * r_down / r
        if rpm_down >= p.shift_flash_pct * self.upshift_rpm(gear - 1):
            return HINT_NONE
        here, there = self.power_at(rpm), self.power_at(rpm_down)
        if here is None or there is None:
            return HINT_NONE
        return HINT_DOWN if there >= (1.0 + p.downshift_margin) * here else HINT_NONE

    def down_target(self, gear: int, rpm: float) -> int:
        """The gear to shift down to while hint() is DOWN (see the module doc)."""
        p, r = self.p, self.ratios.get(gear)
        best, best_power = gear - 1, None
        for k in range(gear - 1, 0, -1):
            r_k = self.ratios.get(k)
            if not r or not r_k:
                break
            rpm_k = rpm * r_k / r
            if rpm_k >= p.shift_flash_pct * self.upshift_rpm(k):
                break  # lower gears only rev higher
            power = self.power_at(rpm_k)
            if power is None:
                break
            if best_power is None:
                best_power = power  # gear - 1: what hint() compared against
            elif power >= (1.0 + p.downshift_margin) * best_power:
                best, best_power = k, power
        return best

    def oled_up_rpm(self, gear: int) -> float:
        """The OLED's upshift number for `gear`; 0 until the map and both gears are known."""
        if gear < 1 or not self.mapped() or not self.ratios.get(gear) or not self.ratios.get(gear + 1):
            return 0.0
        return self.upshift_rpm(gear)

    def oled_down_rpm(self, gear: int) -> float:
        """The highest rpm in `gear` where hint() would say DOWN at full throttle; 0 if none."""
        if gear in self._downshift:
            return self._downshift[gear]
        p, out = self.p, 0.0
        r, r_down = self.ratios.get(gear), self.ratios.get(gear - 1)
        if gear >= 2 and self.mapped() and r and r_down:
            k, lo = r_down / r, self._xs[0]
            cap = p.shift_flash_pct * self.upshift_rpm(gear - 1)
            rpm = min(self._xs[-1], p.shift_flash_pct * self.upshift_rpm(gear) - _SCAN_STEP_RPM)
            while rpm >= lo:
                here, there = self.power_at(rpm), self.power_at(rpm * k)
                if rpm * k < cap and here is not None and there is not None \
                        and there >= (1.0 + p.downshift_margin) * here:
                    out = rpm
                    break
                rpm -= _SCAN_STEP_RPM
        self._downshift[gear] = out
        return out


class HintTimeout:
    """Darkens a hint that has been on too long (see the module doc). One per learner."""

    def __init__(self, timeout_s: float, rearm_s: float) -> None:
        self.timeout_s, self.rearm_s = timeout_s, rearm_s
        self.reset()

    def reset(self) -> None:
        self._key: tuple[int, int, int] | None = None  # (hint, gear, target) of the current episode
        self._start = self._last_on = self._last_now = 0.0

    def apply(self, hint: int, gear: int, target: int, now_s: float) -> tuple[int, int]:
        """Raw hint and target in, displayed hint and target out."""
        if now_s < self._last_now:
            self.reset()  # clock went backwards (a looping replay)
        self._last_now = now_s
        key = (hint, gear, target) if hint else None
        if self._key is not None:
            if gear != self._key[1] or (key is not None and key != self._key) or \
                    now_s - self._last_on >= self.rearm_s:
                self._key = None  # gear change, a new hint, or clear long enough: re-armed
        if key is None:
            return HINT_NONE, 0
        if self._key is None:
            self._key, self._start = key, now_s
        self._last_on = now_s
        if now_s - self._start >= self.timeout_s:
            return HINT_NONE, 0
        return hint, target


class ShiftPointLearner:
    """update(t) on every decoded packet; returns t with shift_rpm, upshift_rpm,
    shift_hint, shift_gear, steady_hint, steady_gear and the OLED's shift numbers filled in."""

    def __init__(self, params: ShiftLightParams) -> None:
        self.p = params
        self.cars: OrderedDict[tuple[int, float], CarCurve] = OrderedDict()
        self.current: CarCurve | None = None
        self.current_info: Telemetry | None = None  # latest packet of the current car, for map_snapshot()
        self.timeout = HintTimeout(params.hint_timeout_s, params.hint_rearm_s)

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> "ShiftPointLearner":
        return cls(ShiftLightParams.from_config(cfg))

    def update(self, t: Telemetry, now_s: float | None = None, learn: bool = True) -> Telemetry:
        """learn=False: hints from what is already learned, nothing added (demo playback, whose
        clips were learned once on load and may be paused or rewound)."""
        if t.max_rpm <= 0:
            return t  # menus / no car: nothing to learn, LEDs are off anyway
        key = (t.car_id, round(t.max_rpm))
        car = self.cars.get(key)
        if car is None:
            car = self.cars[key] = CarCurve(t.max_rpm, self.p)
            while len(self.cars) > _MAX_CARS:
                self.cars.popitem(last=False)
        self.cars.move_to_end(key)
        if car is not self.current:
            self.timeout.reset()
        self.current, self.current_info = car, t
        if learn and t.race_on and t.gear >= 1 and t.clutch == 0:
            learned = False
            if t.throttle >= self.p.min_throttle:
                car.add_power(t.rpm, t.power_w)
                learned = True
            if t.drive_wheel_rad_s >= _MIN_WHEEL_RAD_S:
                car.add_ratio(t.gear, t.rpm, t.drive_wheel_rad_s)
                car.add_road(t.speed_mph, t.drive_wheel_rad_s, t.tire_slip)
                learned = True
            if learned:
                car.tick()
        up = car.upshift_rpm(t.gear) if t.gear >= 1 else car.estimate.shift_rpm
        hint = car.hint(t.gear, t.rpm, t.throttle) if t.race_on else HINT_NONE
        target = car.down_target(t.gear, t.rpm) if hint == HINT_DOWN else 0
        steady, steady_target = hint, target
        if now_s is not None:
            hint, target = self.timeout.apply(hint, t.gear, target, now_s)
        return dataclasses.replace(t, shift_rpm=car.estimate.shift_rpm, upshift_rpm=up, shift_hint=hint,
                                   shift_gear=target, steady_hint=steady, steady_gear=steady_target,
                                   oled_up_rpm=car.oled_up_rpm(t.gear), oled_down_rpm=car.oled_down_rpm(t.gear))

    def map_snapshot(self) -> dict[str, Any] | None:
        """What's in memory for the current car, for the gear map page; None before any car."""
        car, t = self.current, self.current_info
        if car is None or t is None:
            return None
        k = car.mph_per_rad_s
        return {
            "car_id": t.car_id,
            "car_class": t.car_class,
            "car_pi": t.car_pi,
            "max_rpm": car.max_rpm,
            "idle_rpm": t.idle_rpm,
            "status": car.map_status(),
            "limiter_rpm": car.estimate.limiter_rpm,
            "map_losses": car.map_losses,
            "gears": [{"gear": g, "rpm_per_mph": round(car.ratios[g] / k, 3)} for g in sorted(car.ratios)] if k else [],
        }
