"""The Python reference model (pc/gauge_model.py) against docs/gauge_model.md and tests/vectors/."""

from __future__ import annotations

import dataclasses
import json
import sys

import pytest

from conftest import REPO_ROOT

import gauge_model as gm

VECTORS = REPO_ROOT / "tests" / "vectors"
VECTOR_FILES = sorted(VECTORS.glob("*.json"))
CONFIG = json.loads((REPO_ROOT / "config" / "gauge.json").read_text(encoding="utf-8"))


def _cases(kind: str):
    for path in VECTOR_FILES:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc["kind"] == kind:
            for case in doc["cases"]:
                yield pytest.param(case, id=f"{path.stem}:{case['name']}")


def test_expected_vector_files_exist():
    names = {p.name for p in VECTOR_FILES}
    assert {"needle_tach_drive.json", "needle_speedo_drive.json", "needle_edge_cases.json", "leds_basic.json",
            "gear_flash.json"} <= names


@pytest.mark.parametrize("case", list(_cases("needle")))
def test_needle_vectors(case):
    cfg = case["config"]
    gp = gm.GaugeParams.from_config(cfg, case["gauge"])
    wiggle = gm.PegWiggleParams.from_config(cfg)
    needle = gm.Needle(gm.NeedleParams.from_config(cfg), angle=case["initial_angle"])
    for k, step in enumerate(case["steps"]):
        target = gm.needle_target(step["value"], gp, step.get("t", 0.0), wiggle)
        angle = needle.step(target, step.get("dt", case["dt"]))
        assert target == pytest.approx(step["target"], abs=1e-6), f"step {k}"
        assert angle == pytest.approx(step["angle"], abs=1e-6), f"step {k}"


@pytest.mark.parametrize("case", list(_cases("leds")))
def test_led_vectors(case):
    p = gm.LedParams.from_config(case["config"])
    for k, s in enumerate(case["steps"]):
        if "boot_ms" in s:  # spec 3i
            frame = gm.boot_led_frame(s["boot_ms"], case["config"]["boot"]["anim_ms"], p)
        else:
            frame = gm.led_frame(s["rpm"], s["max_rpm"], s["signal"], s["t"], p, s.get("hint", 0))
        assert [list(c) for c in frame] == s["leds"], f"step {k}"


@pytest.mark.parametrize("case", list(_cases("gear_flash")))
def test_gear_flash_vectors(case):
    gf = gm.GearFlash.from_config(case["config"])
    for k, s in enumerate(case["steps"]):
        if s.get("reset"):
            gf.reset()
        if "gear" in s:
            gf.update(s["gear"], s["speed_mph"], s["t_ms"])
        assert gf.active(s["t_ms"]) == s["active"], f"step {k}"


def test_gear_flash_rules_from_live_config():
    gf = gm.GearFlash.from_config(CONFIG)
    up, down = CONFIG["oled"]["upshift_flash_ms"], CONFIG["oled"]["downshift_flash_ms"]
    assert down < up  # the owner: downshift flash noticeably shorter
    v = 60.0
    gf.update(3, v, 0)
    assert not gf.active(0)  # first gear seen
    gf.update(4, v, 1000)
    assert gf.active(1000) and gf.active(1000 + up - 1) and not gf.active(1000 + up)
    gf.update(3, v, 2000)
    assert gf.active(2000 + down - 1) and not gf.active(2000 + down)
    gf.update(0, 0.0, 3000)
    gf.update(1, 0.0, 3100)
    assert not gf.active(3100)  # via N
    gf.reset()
    gf.update(2, v, 4000)
    assert not gf.active(4000)  # first gear after reset


def test_shift_neutral_rules_from_live_config():
    gf = gm.GearFlash.from_config(CONFIG)
    o = CONFIG["oled"]
    nmin, nmax = float(o["shift_neutral_min_mph"]), int(o["shift_neutral_max_ms"])
    assert nmin > 0 and 0 < nmax <= 2000  # a car parked in N must not leave the box white
    gf.update(3, 50.0, 0)
    gf.update(0, 50.0, 100)
    assert gf.active(100) and gf.active(100 + nmax - 1) and not gf.active(100 + nmax)
    gf.update(4, 50.0, 200)
    assert not gf.active(200)  # N was the flash; no timed flash on landing
    gf.update(0, nmin, 300)
    assert gf.active(300)  # exactly the threshold counts
    gf.update(0, nmin - 0.1, 400)
    assert not gf.active(400)
    gf.update(0, 50.0, 500)
    assert not gf.active(500)  # latched off for this N run


def test_vectors_are_current(tmp_path):
    """Regenerating gives byte-identical files (generator deterministic and committed output fresh)."""
    sys.path.insert(0, str(REPO_ROOT / "tools"))
    try:
        import gen_vectors
    finally:
        sys.path.pop(0)
    for name, doc in gen_vectors.build_all(gen_vectors.load_config()).items():
        on_disk = (VECTORS / name).read_text(encoding="utf-8")
        assert gen_vectors.dumps(doc) == on_disk, f"{name} is stale: run tools/gen_vectors.py"


# --------------------------------------------------------------------------- spec unit tests

# Arc LED i = physical LED i here, so the unit tests index arc positions directly;
# test_wrap_mapping covers first_led_index.
LED = dataclasses.replace(gm.LedParams.from_config(CONFIG), first_led_index=0)
TACH = gm.GaugeParams.from_config(CONFIG, "tach")
NEEDLE = gm.NeedleParams.from_config(CONFIG)


def test_value_to_angle_linear_and_clamped():
    assert gm.value_to_angle(0, TACH) == 0
    assert gm.value_to_angle(6000, TACH) == pytest.approx(135)
    assert gm.value_to_angle(12000, TACH) == 270
    assert gm.value_to_angle(20000, TACH) == 270
    assert gm.value_to_angle(-5, TACH) == 0
    assert gm.value_to_angle(125, CONFIG["speedo"]) == pytest.approx(135)


def test_speedometer_and_high_rpm_tach_scaling():
    assert CONFIG["speedo"]["max_value"] == 250
    assert gm.value_to_angle(125, CONFIG["speedo"]) == pytest.approx(135)
    assert gm.display_tach_values(9000, 12500, CONFIG) == (9000, 12500)
    assert gm.display_tach_values(14514, 15000, CONFIG) == (7257, 7500)
    assert gm.value_to_angle(7257, TACH) == pytest.approx(163.2825)
    # The ring's reference is the shift rpm, half-scaled with the same factor (max_rpm 15,000 -> 0.5).
    # Shift 14,000 -> 7,000 displayed: LED 11 (center 7,667) is red, dim at 12,000 rpm (6,000 displayed).
    scaled_rpm, scaled_shift = gm.display_tach_values(12000, 15000, CONFIG)[0], 14000 * 0.5
    assert gm.zones(scaled_shift, LED)[11] == gm.ZONE_RED
    assert gm.led_frame(scaled_rpm, scaled_shift, True, 0, LED)[11] == gm.scale(gm.RED, LED.base_brightness)
    # 13,700 rpm -> 6,850 >= 0.97 * 7,000: the fallback hint is up and the shift LEDs flash red.
    scaled_rpm = gm.display_tach_values(13700, 15000, CONFIG)[0]
    hint = gm.fallback_hint(scaled_rpm, scaled_shift, LED)
    assert hint == gm.HINT_UP
    assert gm.fallback_hint(gm.display_tach_values(13000, 15000, CONFIG)[0], scaled_shift, LED) == gm.HINT_NONE
    assert gm.led_frame(scaled_rpm, scaled_shift, True, 0, LED, hint)[LED.arc_led_count:] == [
        gm.scale(gm.RED, LED.lit_brightness)
    ] * (LED.count - LED.arc_led_count)


def test_shift_rpm_fallback():
    assert gm.shift_rpm_or_fallback(7300, 8000, CONFIG) == 7300
    assert gm.shift_rpm_or_fallback(0, 8000, CONFIG) == pytest.approx(CONFIG["shift_light"]["fallback_frac"] * 8000)


def test_peg_wiggle_only_above_max_and_per_needle():
    w = gm.PegWiggleParams.from_config(CONFIG)
    speedo = gm.GaugeParams.from_config(CONFIG, "speedo")
    tach = gm.GaugeParams.from_config(CONFIG, "tach")
    half_period = 0.5 / w.hz  # cos = -1: full amplitude
    assert gm.needle_target(251, speedo, half_period, w) == pytest.approx(270 - w.amplitude_deg)
    assert gm.needle_target(250, speedo, half_period, w) == 270  # exactly at max: no wiggle
    assert gm.needle_target(251, speedo, 0.0, w) == 270  # phase 0: at full scale
    assert gm.needle_target(12001, tach, half_period, w) == pytest.approx(270 - w.amplitude_deg)
    # A 15,000 rpm redline car at 14,000 rpm displays 7,000: not pegged.
    rpm, _ = gm.display_tach_values(14000, 15000, CONFIG)
    assert gm.needle_target(rpm, tach, half_period, w) == gm.value_to_angle(rpm, tach)
    assert gm.PegWiggleParams.from_config({}) is None


def test_integer_scaling_rounds_half_up():
    assert gm.scale((255, 160, 0), 48) == (48, 30, 0)  # 7680+127 = 7807 // 255 = 30
    assert gm.scale((255, 160, 0), 8) == (8, 5, 0)  # 1280+127 = 1407 // 255 = 5
    assert gm.scale((255, 255, 255), 0) == (0, 0, 0)
    assert gm.scale((255, 255, 255), 255) == (255, 255, 255)
    assert gm.scale((1, 0, 0), 128) == (1, 0, 0)  # 128+127 = 255 -> 1
    assert gm.scale((1, 0, 0), 127) == (0, 0, 0)  # 127+127 = 254 -> 0


def test_zone_boundaries():
    # Shift rpm 8200 (offset 0): first center >= 8200 is LED 12 (8333). Centers are (i + 0.5) * 666.67.
    assert LED.yellow_led_count == 3
    z = gm.zones(8200, LED)
    assert z[:9] == ["green"] * 9
    assert z[9:12] == ["yellow"] * 3  # always exactly 3 before red (2026-11-14)
    assert z[12:] == ["red"] * 6
    # A red start exactly on a center makes that LED red.
    assert gm.led_center_rpm(13, LED) == 9000.0
    assert gm.zones(9000, LED)[13] == "red" and gm.zones(9000, LED)[12] == "yellow"
    # Very low shift rpm: red from LED 0, no room for yellow.
    assert gm.zones(300, LED) == ["red"] * 18
    # Above the last center (11,667) or the dial max: LED 17 stays red, 3 yellows below it.
    for shift in (11700, 14000):
        z = gm.zones(shift, LED)
        assert z[17] == "red" and z[14:17] == ["yellow"] * 3 and z[:14] == ["green"] * 14


def test_lit_uses_greater_or_equal():
    c = gm.led_center_rpm(4, LED)
    assert gm.led_frame(c, 8500, True, 0, LED)[4] == gm.scale(gm.GREEN, LED.lit_brightness)
    assert gm.led_frame(c - 1e-9, 8500, True, 0, LED)[4] == gm.scale(gm.GREEN, LED.base_brightness)


def test_flash_phase():
    # 8 Hz: on during [0, 1/16), off during [1/16, 1/8).
    assert gm.flash_on(0.0, LED)
    assert gm.flash_on(0.0625 - 1e-9, LED)
    assert not gm.flash_on(0.0625, LED)
    assert not gm.flash_on(0.125 - 1e-9, LED)
    assert gm.flash_on(0.125, LED)
    n_shift = LED.count - LED.arc_led_count
    arc = gm.led_frame(8500, 8500, True, 0.0, LED)[: LED.arc_led_count]  # no hint
    for hint, color in ((gm.HINT_UP, gm.RED), (gm.HINT_DOWN, gm.BLUE)):
        on = gm.led_frame(8500, 8500, True, 0.0, LED, hint)
        off = gm.led_frame(8500, 8500, True, 0.07, LED, hint)
        assert on[LED.arc_led_count:] == [gm.scale(color, LED.lit_brightness)] * n_shift
        assert off[LED.arc_led_count:] == [gm.OFF] * n_shift
        assert on[: LED.arc_led_count] == off[: LED.arc_led_count] == arc  # the arc never flashes
    assert gm.led_frame(8500, 8500, True, 0.0, LED)[LED.arc_led_count:] == [gm.OFF] * n_shift


def test_off_states():
    assert gm.led_frame(5000, 8500, False, 0, LED) == [gm.OFF] * 24
    assert gm.led_frame(5000, 0, True, 0, LED) == [gm.OFF] * 24


def test_wrap_mapping():
    cfg = json.loads(json.dumps(CONFIG))
    cfg["led_ring"]["first_led_index"] = 20
    p = gm.LedParams.from_config(cfg)
    assert [gm.physical_index(i, p) for i in (0, 3, 4, 17)] == [20, 23, 0, 13]
    frame = gm.led_frame(0, 8500, True, 0, p)
    lit_positions = [k for k, c in enumerate(frame) if c != gm.OFF]
    assert lit_positions == list(range(0, 14)) + list(range(20, 24))
    assert frame[20] == gm.scale(gm.GREEN, p.base_brightness)  # arc LED 0
    assert frame[13] == gm.scale(gm.RED, p.base_brightness)  # arc LED 17


def test_max_rate_is_min_of_slew_and_step_rate():
    # config: 1200 steps/s * 315/945 = 400 deg/s, tighter than the 600 deg/s slew (2026-11-14)
    assert NEEDLE.max_rate_deg_per_s == pytest.approx(400.0)
    tight = gm.NeedleParams(0.08, 600, 600, 945, 315)
    assert tight.max_rate_deg_per_s == pytest.approx(200.0)


@pytest.mark.parametrize("dt", [1 / 1000, 1 / 60, 1 / 30, 0.25, 2.0])
@pytest.mark.parametrize("start,target", [(0.0, 270.0), (270.0, 0.0), (100.0, 103.0), (50.0, 49.0)])
def test_approach_never_overshoots(dt, start, target):
    for params in (NEEDLE, gm.NeedleParams(0.0, 600, 1800, 945, 315)):
        n = gm.Needle(params, angle=start)
        prev_err = abs(target - start)
        for _ in range(400):
            n.step(target, dt)
            err = target - n.angle
            assert (err >= 0) == (target - start >= 0) or err == 0  # same side as the start, or on it
            assert abs(err) <= prev_err + 1e-12
            prev_err = abs(err)


def test_tau_zero_reaches_target_exactly():
    n = gm.Needle(gm.NeedleParams(0.0, 600, 1800, 945, 315), angle=20.0)
    assert n.step(22.5, 1 / 60) == 22.5


def test_slew_limit_per_step():
    n = gm.Needle(NEEDLE)
    assert n.step(270, 1 / 60) == pytest.approx(400 / 60)
    assert n.step(270, 1 / 1000 * 0) == pytest.approx(400 / 60)  # dt = 0: no movement
