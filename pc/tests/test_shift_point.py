"""ShiftPointLearner (pc/shift_point.py, docs/gauge_model.md 3g) on synthetic power curves."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import drive_profile  # noqa: E402
from shift_point import ShiftLightParams, ShiftPointLearner  # noqa: E402
from telemetry import Telemetry  # noqa: E402

CONFIG = json.loads((Path(__file__).resolve().parents[2] / "config" / "gauge.json").read_text(encoding="utf-8"))
P = ShiftLightParams.from_config(CONFIG)
MAX = 8000.0


def tel(rpm: float, power: float, *, car: int = 1, max_rpm: float = MAX, gear: int = 3, throttle: float = 1.0,
        clutch: float = 0.0, race_on: bool = True, wheel: float = 0.0) -> Telemetry:
    return Telemetry(speed_mph=80.0, rpm=rpm, max_rpm=max_rpm, idle_rpm=800.0, gear=gear, race_on=race_on,
                     car_id=car, power_w=power, throttle=throttle, clutch=clutch, drive_wheel_rad_s=wheel)


# Engine rpm per wheel rad/s for gears 1..4 (a close-ratio box: each gear 0.75x the last).
RATIOS = {1: 100.0, 2: 75.0, 3: 56.25, 4: 42.1875}


def drive_gears(learner: ShiftPointLearner, curve, lo: float = 3000, hi: float = 7900, gears=(1, 2, 3, 4),
                passes: int = 4) -> None:
    """Full-throttle pulls through `gears`, with wheel speed consistent with each gear's ratio."""
    for _ in range(passes):
        for g in gears:
            rpm = lo
            while rpm <= hi:
                learner.update(tel(rpm, curve(rpm), gear=g, wheel=rpm / RATIOS[g]))
                rpm += 20
    learner.current.recompute()


def sweep(learner: ShiftPointLearner, curve, lo: float, hi: float, passes: int = 10, **kw) -> Telemetry:
    """Full-throttle pulls from lo to hi rpm in 20 rpm steps; returns the last output."""
    out = None
    for _ in range(passes):
        rpm = lo
        while rpm <= hi:
            out = learner.update(tel(rpm, curve(rpm), **kw))
            rpm += 20
    return out


def peaked(peak_rpm: float, peak_w: float = 400_000.0):
    """Rises to peak_rpm, then falls 10% per 1000 rpm."""
    return lambda r: peak_w * (r / peak_rpm if r <= peak_rpm else 1 - 0.1 * (r - peak_rpm) / 1000)


def test_fallback_before_any_data():
    out = ShiftPointLearner(P).update(tel(3000, 0, throttle=0.2))
    assert out.shift_rpm == pytest.approx(P.fallback_frac * MAX)


def test_peak_then_drop_is_confirmed_at_plateau_end():
    lr = ShiftPointLearner(P)
    out = sweep(lr, peaked(6500), 4000, 7600)
    est = lr.current.estimate
    assert est.learned and est.confirmed
    # Plateau (>= 99% of peak) ends within one 100 rpm bin of 6500 + 100.
    assert 6500 <= out.shift_rpm <= 6700


def test_limiter_bins_are_ignored():
    lr = ShiftPointLearner(P)
    curve = lambda r: 400_000.0 * r / 7000 if r < 7000 else -50_000.0  # noqa: E731  rising, then fuel cut
    out = sweep(lr, curve, 4000, 7400)
    est = lr.current.estimate
    assert est.confirmed and est.limiter_rpm == 7000
    assert out.shift_rpm == pytest.approx(6950)  # last bin below the limiter


def test_brief_shift_cuts_are_not_a_limiter():
    lr = ShiftPointLearner(P)
    curve = peaked(6500)
    sweep(lr, curve, 4000, 7600)
    for _ in range(20):  # a few cuts mixed into a well-sampled bin, as during automatic upshifts
        lr.update(tel(6000, -1000.0))
    lr.current.estimate = lr.current.compute()
    assert lr.current.estimate.limiter_rpm is None


def test_rising_curve_unconfirmed_uses_highest_plateau_or_fallback():
    lr = ShiftPointLearner(P)
    rising = lambda r: 100.0 * r  # noqa: E731
    out = sweep(lr, rising, 4000, 7400)  # never seen dropping
    assert not lr.current.estimate.confirmed
    assert out.shift_rpm == pytest.approx(7450)  # above the 6800 fallback: seen still pulling there
    lr2 = ShiftPointLearner(P)
    out = sweep(lr2, rising, 3000, 5200)  # only revved low: the fallback stands
    assert out.shift_rpm == pytest.approx(P.fallback_frac * MAX)


@pytest.mark.parametrize("kw", [{"throttle": 0.5}, {"clutch": 0.3}, {"gear": 0}, {"gear": -1}, {"race_on": False}])
def test_only_full_throttle_forward_clutch_out_counts(kw):
    lr = ShiftPointLearner(P)
    sweep(lr, peaked(6000), 4000, 7600, **kw)
    assert lr.current.samples == 0


def test_cars_are_learned_separately_and_remembered():
    lr = ShiftPointLearner(P)
    a = sweep(lr, peaked(6500), 4000, 7600, car=1)
    b = sweep(lr, peaked(9000, 200_000.0), 6000, 10_500, car=2, max_rpm=11_000)
    assert b.shift_rpm > a.shift_rpm + 2000
    again = lr.update(tel(3000, 0, car=1, throttle=0))  # back in car 1: no relearning needed
    assert again.shift_rpm == a.shift_rpm
    # Same car_id but a different max_rpm (e.g. an engine swap) is a new car.
    assert lr.update(tel(3000, 0, car=1, max_rpm=9000, throttle=0)).shift_rpm == pytest.approx(
        P.fallback_frac * 9000)


def test_no_car_passes_through():
    t = tel(0, 0, max_rpm=0)
    assert ShiftPointLearner(P).update(t) is t


def test_shift_cuts_below_full_power_bins_are_not_the_limiter():
    # Regression (F355, 2026-11-01): a sparse mid-rpm bin with a few flat-shift cuts was taken as
    # the limiter, truncating the curve and dropping a learned map back to the fallback.
    lr = ShiftPointLearner(P)
    sweep(lr, peaked(7000), 4000, 7400, passes=3)
    for _ in range(6):  # a sparse bin at 5,550 rpm: 6 cuts, a handful of power samples
        lr.update(tel(5550, -1000.0))
    lr.current.recompute()
    est = lr.current.estimate
    assert est.limiter_rpm is None
    assert est.learned and est.confirmed


def test_implausibly_low_shift_point_is_not_trusted():
    # Peak at 4000 of 8000 (50%), dropping after: "confirmed", but below min_shift_frac * max_rpm.
    lr = ShiftPointLearner(P)
    out = sweep(lr, peaked(4000), 2500, 5500)
    est = lr.current.estimate
    assert not est.confirmed
    assert out.shift_rpm == pytest.approx(P.fallback_frac * MAX)


def test_gear_ratios_learned_from_wheel_speed():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), gears=(1, 2, 3))
    assert lr.current.ratios == pytest.approx({1: 100.0, 2: 75.0, 3: 56.25})


def test_first_pull_uses_car_level_until_next_gear_is_known():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), gears=(1,))  # only 1st seen: ratio of 2nd unknown
    car = lr.current
    assert car.upshift_rpm(1) == car.estimate.shift_rpm
    assert ShiftPointLearner(P).update(tel(3000, 0, gear=1, throttle=0)).upshift_rpm == pytest.approx(
        P.fallback_frac * MAX)  # brand-new car: the max_rpm fallback


def test_per_gear_upshift_is_the_power_crossover():
    # Sharp peak at 5000, falling 30%/1000 rpm: with 0.75 ratios the next gear (at 0.75 * rpm)
    # makes as much power once 0.75r/5000 = 1 - 0.3(r-5000)/1000, i.e. r = 5556, well before
    # the curve ends.
    curve = lambda r: 400_000.0 * (r / 5000 if r <= 5000 else 1 - 0.3 * (r - 5000) / 1000)  # noqa: E731
    lr = ShiftPointLearner(P)
    drive_gears(lr, curve, lo=2500, hi=7000)
    up = lr.current.upshift_rpm(2)
    assert up == pytest.approx(5556, abs=60)
    assert lr.current.hint(2, up + 200, 1.0) == 1


def test_flat_curve_upshift_revs_to_the_limiter():
    curve = lambda r: 400_000.0 * min(1.0, r / 6000) if r < 7500 else -1.0  # noqa: E731  flat top, limiter 7500
    lr = ShiftPointLearner(P)
    drive_gears(lr, curve, lo=3000, hi=7700)
    assert lr.current.estimate.limiter_rpm == 7500
    assert lr.current.upshift_rpm(2) == pytest.approx(7450)  # top of the curve, just under the limiter


def test_downshift_hint_when_the_lower_gear_makes_more_power():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    car = lr.current
    # 3rd at 3500 rpm: 2nd would be at 3500 * 75 / 56.25 = 4667, ~33% more power, and below 2nd's upshift.
    assert car.hint(3, 3500, 0.0) == -1
    # 3rd at 6000: 2nd would be at 8000, past the upshift point: no.
    assert car.hint(3, 6000, 1.0) == 0
    # 1st has no lower gear.
    assert car.hint(1, 3000, 1.0) == 0
    out = lr.update(tel(3500, 0, gear=3, throttle=0, wheel=3500 / RATIOS[3]))
    assert out.shift_hint == -1


def test_downshift_target_gear():
    # peaked(6500) with 0.75 ratios: each gear's upshift is the crossover near 7660 rpm, so a
    # lower gear is allowed while it would sit below 0.97 * 7660 = 7430 rpm.
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    car = lr.current
    # 4th at 5500: 3rd (7333 rpm) makes 8% more, 2nd would be at 9778 (too high): one down.
    assert car.hint(4, 5500, 1.0) == -1
    assert car.down_target(4, 5500) == 3
    # 4th at 4000: 3rd (5333) +33%; 2nd (7111) another +14%, still under its upshift: two down.
    assert car.hint(4, 4000, 1.0) == -1
    assert car.down_target(4, 4000) == 2
    out = lr.update(tel(4000, 0, gear=4, throttle=0, wheel=4000 / RATIOS[4]))
    assert (out.shift_hint, out.shift_gear) == (-1, 2)
    # No hint, no target.
    out = lr.update(tel(7000, 0, gear=4, throttle=0, wheel=7000 / RATIOS[4]))
    assert out.shift_hint != -1 and out.shift_gear == 0


def test_oled_numbers_blank_until_the_map_exists():
    out = ShiftPointLearner(P).update(tel(3000, 100_000, gear=4, wheel=3000 / RATIOS[4]))
    assert (out.oled_up_rpm, out.oled_down_rpm) == (0, 0)


def test_oled_up_number_is_the_upshift_point_and_blank_in_top_gear():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    car = lr.current
    assert car.oled_up_rpm(3) == car.upshift_rpm(3) > 0
    assert car.oled_up_rpm(4) == 0  # no 5th gear seen: this may be top gear
    assert car.oled_up_rpm(0) == 0 and car.oled_up_rpm(-1) == 0
    out = lr.update(tel(5000, 0, gear=3, throttle=0, wheel=5000 / RATIOS[3]))
    assert out.oled_up_rpm == car.upshift_rpm(3)


def test_oled_down_number_is_where_the_blue_hint_stops():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    car = lr.current
    for gear in (2, 3, 4):
        down = car.oled_down_rpm(gear)
        assert down > 0
        assert car.hint(gear, down, 1.0) == -1
        for rpm in range(int(down) + 25, 7900, 25):  # never blue above it
            assert car.hint(gear, rpm, 1.0) != -1
    assert car.oled_down_rpm(1) == 0  # nothing below 1st
    out = lr.update(tel(5000, 0, gear=3, throttle=0, wheel=5000 / RATIOS[3]))
    assert out.oled_down_rpm == car.oled_down_rpm(3)


def test_oled_down_number_blank_when_a_downshift_never_pays():
    p = ShiftLightParams(**{**P.__dict__, "downshift_margin": 50.0})
    lr = ShiftPointLearner(p)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    assert lr.current.oled_down_rpm(3) == 0


def test_downshift_can_require_throttle():
    p = ShiftLightParams(**{**P.__dict__, "downshift_require_throttle": True})
    lr = ShiftPointLearner(p)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    assert lr.current.hint(3, 3500, 0.0) == 0
    assert lr.current.hint(3, 3500, 1.0) == -1


def test_no_downshift_hint_before_the_map_exists():
    lr = ShiftPointLearner(P)
    out = lr.update(tel(3000, 100_000, gear=4, wheel=3000 / RATIOS[4]))
    assert out.shift_hint == 0


def test_real_sample_recording():
    """pc/recordings/sample_2026-11-01.fh6rec: 458 Speciale, AZ-1 (bike engine), Venom F5."""
    import forza_fh6
    from recording import read_recording

    path = Path(__file__).resolve().parents[1] / "recordings" / "sample_2026-11-01.fh6rec"
    lr = ShiftPointLearner(P)
    for _, packet in read_recording(path):
        lr.update(forza_fh6.decode(packet))
    got = {key: car.estimate for key, car in lr.cars.items()}
    # Values as learned on 2026-11-01; a change here means the learner changed, so re-check by eye.
    # 458 Speciale: 9,050 before the limiter-as-ceiling fix, 9,250 after (no ceiling found: its
    # top bin has overshoot samples without cuts; the power plateau runs flat to 9,200).
    assert got[(2184, 10000)].shift_rpm == pytest.approx(9250, abs=150)
    assert got[(3854, 16500)].shift_rpm == pytest.approx(14750, abs=150)  # AZ-1, half-scale tach
    assert got[(3600, 9000)].shift_rpm == pytest.approx(8350, abs=150)  # Venom F5
    assert all(e.learned and e.confirmed for e in got.values())


def test_real_downshift_lap():
    """pc/recordings/sample_downshift_2026-11-01.fh6rec: one car (max 9500), Legend Island circuit."""
    import forza_fh6
    from recording import read_recording

    path = Path(__file__).resolve().parents[1] / "recordings" / "sample_downshift_2026-11-01.fh6rec"
    lr = ShiftPointLearner(P)
    runs = {1: 0, -1: 0}
    prev = 0
    for _, packet in read_recording(path):
        out = lr.update(forza_fh6.decode(packet))
        hint = out.shift_hint if out.race_on else 0
        # The OLED's target gear: only with a blue hint, and always a lower forward gear.
        assert (out.shift_gear == 0) if out.shift_hint != -1 else (1 <= out.shift_gear < out.gear)
        if hint and hint != prev:
            runs[hint] += 1
        prev = hint
    est = lr.cars[(1173, 9500)].estimate
    assert est.confirmed and est.shift_rpm == pytest.approx(8450, abs=150)
    # 2026-11-01: 53 red and 35 blue on-transitions (every flicker counts; merging gaps under
    # 0.3 s gives 30 and 22). A big change here means the hint logic changed; re-check by eye
    # on the phone with --replay.
    assert 35 <= runs[1] <= 75
    assert 20 <= runs[-1] <= 55


def test_mock_drive_learns_its_upshift_point():
    lr = ShiftPointLearner(P)
    out = None
    for k in range(int(drive_profile.LOOP_SECONDS * 120)):  # one lap at the mock's 120 Hz
        out = lr.update(drive_profile.profile_at(k / 120))
    assert lr.current.estimate.learned
    assert out.shift_rpm == pytest.approx(drive_profile.UPSHIFT_RPM, abs=100)


# ---------------------------------------------------------------- hint timeout (2026-11-01)

def _run(to, steps, t0=0.0, dt=0.01):
    """steps: (seconds, hint, gear, target). Returns [(t, shown_hint, shown_target)]."""
    out, t = [], t0
    for dur, h, g, tg in steps:
        end = t + dur
        while t < end - 1e-9:
            out.append((round(t, 3),) + to.apply(h, g, tg, t))
            t += dt
    return out


def _shown(rows, t):
    return next(r for r in rows if r[0] >= t)[1:]


def test_hint_goes_dark_after_two_seconds():
    from shift_point import HintTimeout
    rows = _run(HintTimeout(2.0, 1.0), [(3.0, 1, 3, 0)])
    assert _shown(rows, 1.99) == (1, 0)
    assert _shown(rows, 2.0) == (0, 0)
    assert _shown(rows, 2.9) == (0, 0)


def test_short_gaps_do_not_restart_the_timer():
    from shift_point import HintTimeout
    # On 1.5 s, off 0.5 s (a flicker), on again: the 2 s ran out at t = 2.0 regardless.
    rows = _run(HintTimeout(2.0, 1.0), [(1.5, -1, 4, 3), (0.5, 0, 4, 0), (1.0, -1, 4, 3)])
    assert _shown(rows, 1.6) == (0, 0)  # raw hint off
    assert _shown(rows, 2.0) == (0, 0)  # back on, but already timed out
    assert _shown(rows, 2.5) == (0, 0)


def test_rearms_after_one_second_clear():
    from shift_point import HintTimeout
    rows = _run(HintTimeout(2.0, 1.0), [(2.5, 1, 3, 0), (1.0, 0, 3, 0), (1.0, 1, 3, 0)])
    assert _shown(rows, 2.4) == (0, 0)
    assert _shown(rows, 3.5) == (1, 0)  # clear for a full second: a fresh 2 s


def test_gear_change_and_new_target_rearm():
    from shift_point import HintTimeout
    to = HintTimeout(2.0, 1.0)
    # Heavy braking: 5th -> target 4 times out; target becomes 3: back on for a new 2 s.
    rows = _run(to, [(2.2, -1, 5, 4), (2.2, -1, 5, 3)])
    assert _shown(rows, 2.1) == (0, 0)
    assert _shown(rows, 2.2) == (-1, 3)
    assert _shown(rows, 4.1) == (-1, 3)
    assert _shown(rows, 4.3) == (0, 0)
    # Shifted to 3rd, which recommends 2nd: new gear, new timer.
    rows = _run(to, [(1.0, -1, 3, 2)], t0=4.4)
    assert _shown(rows, 4.4) == (-1, 2)
    # Up and down are different hints too.
    rows = _run(HintTimeout(2.0, 1.0), [(2.5, 1, 4, 0), (0.5, -1, 4, 3)])
    assert _shown(rows, 2.5) == (-1, 3)


def test_clock_going_backwards_resets():
    from shift_point import HintTimeout
    to = HintTimeout(2.0, 1.0)
    _run(to, [(2.5, 1, 6, 0)], t0=100.0)
    assert to.apply(1, 6, 0, 0.0) == (1, 0)  # looping replay restarted its clock


def test_no_timeout_without_packet_times():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    for _ in range(1000):
        out = lr.update(tel(4000, 0, gear=4, throttle=0, wheel=4000 / RATIOS[4]))
    assert out.shift_hint == -1


def test_steady_hint_outlasts_the_led_timeout():
    lr = ShiftPointLearner(P)
    drive_gears(lr, peaked(6500), lo=2500, hi=7900)
    held = tel(4000, 0, gear=4, throttle=0, wheel=4000 / RATIOS[4])
    first = lr.update(held, 100.0)
    assert first.shift_hint == -1 and (first.steady_hint, first.steady_gear) == (-1, first.shift_gear)
    for i in range(1, 60):  # 5.9 s, in steps shorter than the re-arm gap
        out = lr.update(held, 100.0 + i * 0.1)
    assert (out.shift_hint, out.shift_gear) == (0, 0)  # LEDs dark
    assert (out.steady_hint, out.steady_gear) == (-1, first.shift_gear)  # OLED keeps it


def test_real_lap_hints_never_show_longer_than_the_timeout():
    """sample_downshift_2026-11-01.fh6rec with its recorded packet times."""
    import forza_fh6
    from recording import read_recording

    path = Path(__file__).resolve().parents[1] / "recordings" / "sample_downshift_2026-11-01.fh6rec"
    lr = ShiftPointLearner(P)
    start = last = None
    key = None
    longest = 0.0
    for ts, packet in read_recording(path):
        t = lr.update(forza_fh6.decode(packet), ts)
        k = (t.shift_hint, t.gear, t.shift_gear) if t.shift_hint else None
        if k is not None:
            # Same hint shown again within the re-arm gap: the same episode.
            if k != key or ts - last >= P.hint_rearm_s:
                start = ts
            key, last = k, ts
            longest = max(longest, ts - start)
    assert longest < P.hint_timeout_s
