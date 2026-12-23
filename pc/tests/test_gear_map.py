"""Gear map page data: learner snapshot, car names, /map.json and /car_name (docs/gauge_model.md 3h)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import aiohttp
import pytest
from conftest import REPO_ROOT

import forza_fh6
from car_names import LIST_PATH, CarNames, clean_name
from recording import read_recording
from shift_point import ShiftPointLearner
from telemetry import Telemetry
from web_output import WebOutput

CONFIG = json.loads((REPO_ROOT / "config" / "gauge.json").read_text(encoding="utf-8"))
MAX = 8000.0
RATIOS = {1: 100.0, 2: 75.0, 3: 56.25}
MPH_PER_RAD_S = 0.75


def tel(rpm, power, gear, *, slip=0.0, wheel=None, speed=None, car=7) -> Telemetry:
    wheel = rpm / RATIOS[gear] if wheel is None else wheel
    speed = wheel * MPH_PER_RAD_S if speed is None else speed
    return Telemetry(speed_mph=speed, rpm=rpm, max_rpm=MAX, idle_rpm=800.0, gear=gear, race_on=True, car_id=car,
                     power_w=power, throttle=1.0, drive_wheel_rad_s=wheel, tire_slip=slip, car_class="S1", car_pi=800)


def peaked(r):
    return 400_000.0 * (r / 6000 if r <= 6000 else 1 - 0.1 * (r - 6000) / 1000)


def pull(learner, gears=(1, 2, 3), passes=4, **kw):
    for _ in range(passes):
        for g in gears:
            for rpm in range(3000, 7900, 20):
                learner.update(tel(float(rpm), peaked(rpm), g, **kw))
    learner.current.recompute()


def test_snapshot_is_none_before_any_car():
    assert ShiftPointLearner.from_config(CONFIG).map_snapshot() is None


def test_snapshot_reports_gears_as_rpm_per_mph():
    learner = ShiftPointLearner.from_config(CONFIG)
    pull(learner)
    snap = learner.map_snapshot()
    assert (snap["car_id"], snap["car_class"], snap["car_pi"]) == (7, "S1", 800)
    assert snap["status"] == "mapped" and snap["map_losses"] == 0
    assert snap["gears"] == [{"gear": g, "rpm_per_mph": pytest.approx(RATIOS[g] / MPH_PER_RAD_S, abs=0.01)}
                             for g in (1, 2, 3)]
    json.dumps(snap)  # goes straight out as /map.json


def test_snapshot_status_while_learning():
    learner = ShiftPointLearner.from_config(CONFIG)
    assert learner.update(tel(3000.0, peaked(3000), 1))
    learner.current.recompute()
    assert learner.map_snapshot()["status"] == "fallback"


def test_wheelspin_does_not_set_the_road_factor_once_low_slip_data_exists():
    learner = ShiftPointLearner.from_config(CONFIG)
    pull(learner, passes=1)
    # Heavy wheelspin: the wheels turn at twice the road speed.
    for rpm in range(3000, 7900, 20):
        learner.update(tel(float(rpm), peaked(rpm), 1, slip=1.0, speed=rpm / RATIOS[1] * MPH_PER_RAD_S / 2))
    learner.current.recompute()
    assert learner.current.mph_per_rad_s == pytest.approx(MPH_PER_RAD_S, rel=1e-6)


def test_road_factor_without_low_slip_data_uses_the_upper_percentile():
    learner = ShiftPointLearner.from_config(CONFIG)
    # Half the samples spinning (road speed halved), none low-slip: the 75th percentile is the grippy value.
    for i, rpm in enumerate(range(3000, 7900, 20)):
        spin = i % 2 == 0
        k = MPH_PER_RAD_S / 2 if spin else MPH_PER_RAD_S
        learner.update(tel(float(rpm), peaked(rpm), 1, slip=0.5, speed=rpm / RATIOS[1] * k))
    learner.current.recompute()
    assert learner.current.mph_per_rad_s == pytest.approx(MPH_PER_RAD_S, rel=1e-6)


def test_map_loss_is_counted_when_a_false_limiter_collapses_the_curve():
    learner = ShiftPointLearner.from_config(CONFIG)
    pull(learner)
    car = learner.current
    assert car.mapped()
    # Everything from half of max_rpm up reads as fuel cut, so the usable curve no longer spans enough.
    car.bins.clear()
    for rpm in range(4000, 7900, 100):
        for _ in range(10):
            car.add_power(float(rpm), -1.0)
    car.recompute()
    snap = learner.map_snapshot()
    assert snap["status"] == "fallback" and snap["map_losses"] == 1
    car.recompute()
    assert learner.map_snapshot()["map_losses"] == 1  # counts the fall, not the time spent down


@pytest.mark.parametrize("name,ok", [("  Ferrari   F355 ", "Ferrari F355"), ("", ""), ("é ß", "é ß")])
def test_clean_name(name, ok):
    assert clean_name(name) == ok


@pytest.mark.parametrize("name", ["x" * 61, "a\x07b", "a‮b"])
def test_clean_name_rejects(name):
    with pytest.raises(ValueError):
        clean_name(name)


def write_list(tmp_path: Path) -> Path:
    p = tmp_path / "list.json"
    p.write_text(json.dumps({"names": {"253": "1994 Ferrari F355 Berlinetta"}}), encoding="utf-8")
    return p


def test_typed_names_win_persist_and_blank_restores_the_list(tmp_path):
    local = tmp_path / "local.json"
    names = CarNames(write_list(tmp_path), local)
    assert names.get(253) == "1994 Ferrari F355 Berlinetta" and names.get(9) is None
    names.set(253, "My F355")
    names.set(9, "Mystery car")
    again = CarNames(write_list(tmp_path), local)
    assert again.get(253) == "My F355" and again.get(9) == "Mystery car"
    again.set(253, " ")
    assert CarNames(write_list(tmp_path), local).get(253) == "1994 Ferrari F355 Berlinetta"


def test_damaged_name_files_are_ignored(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{ half", encoding="utf-8")
    names = CarNames(bad, tmp_path / "missing.json")
    assert names.get(253) is None
    assert "bad.json" in capsys.readouterr().out


@pytest.mark.skipif(not LIST_PATH.exists(), reason="the car list is left out of the public version")
def test_committed_list_resolves_the_recorded_cars():
    names = CarNames(local_path=Path("does-not-exist.json"))
    assert names.get(253) == "1994 Ferrari F355 Berlinetta"
    assert names.get(1173) == "2010 Lamborghini Murci\u00e9lago LP 670-4 SV"


def test_recording_decodes_class_and_builds_a_map_close_to_the_real_rpm():
    learner = ShiftPointLearner.from_config(CONFIG)
    close, total = 0, 0
    for ts, packet in read_recording(REPO_ROOT / "pc" / "recordings" / "sample_downshift_2026-11-01.fh6rec"):
        t = learner.update(forza_fh6.decode(packet), ts)
        if learner.current and learner.current.mph_per_rad_s and t.tire_slip < 0.03 and t.clutch == 0 and t.speed_mph > 20 \
                and t.gear in learner.current.ratios:
            total += 1
            line = learner.current.ratios[t.gear] / learner.current.mph_per_rad_s * t.speed_mph
            close += abs(t.rpm - line) < 0.02 * t.rpm
    snap = learner.map_snapshot()
    assert (snap["car_id"], snap["car_class"], snap["car_pi"]) == (1173, "A", 698)
    assert snap["status"] == "mapped" and len(snap["gears"]) == 5
    assert total > 100 and close / total > 0.95  # the dot rides the line when the tires grip


def test_decode_tire_slip_and_class_round_trip():
    t = forza_fh6.decode(forza_fh6.encode(tel(5000.0, 1.0, 1, slip=0.25)))
    assert t.tire_slip == pytest.approx(0.25) and t.car_class == "S1" and t.car_pi == 800


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 10))


async def started(tmp_path, gear_map) -> WebOutput:
    web = WebOutput(0, "127.0.0.1", announce=False, gear_map=gear_map,
                    car_names=CarNames(write_list(tmp_path), tmp_path / "local.json"))
    await web.start()
    return web


def test_map_json_adds_the_name_and_is_null_before_any_car(tmp_path):
    snaps = [None, {"car_id": 253, "gears": []}]

    async def main():
        web = await started(tmp_path, lambda: snaps[0])
        try:
            async with aiohttp.ClientSession() as s:
                url = f"http://127.0.0.1:{web.port}/map.json"
                async with s.get(url) as r:
                    assert r.status == 200 and await r.json() is None
                snaps[0] = snaps[1]
                async with s.get(url) as r:
                    assert (await r.json())["name"] == "1994 Ferrari F355 Berlinetta"
        finally:
            await web.stop()
    run(main())


def test_car_name_post_saves_and_rejects_bad_requests(tmp_path):
    async def main():
        web = await started(tmp_path, lambda: {"car_id": 9, "gears": []})
        try:
            async with aiohttp.ClientSession() as s:
                url = f"http://127.0.0.1:{web.port}/car_name"
                async with s.post(url, json={"car_id": 9, "name": "Mystery car"}) as r:
                    assert r.status == 200 and (await r.json())["name"] == "Mystery car"
                async with s.get(f"http://127.0.0.1:{web.port}/map.json") as r:
                    assert (await r.json())["name"] == "Mystery car"
                for bad in ({"car_id": "9", "name": "x"}, {"car_id": True, "name": "x"}, {"car_id": -1, "name": "x"},
                            {"car_id": 9, "name": 5}, {"car_id": 9}, {"car_id": 9, "name": "x" * 61}, [1]):
                    async with s.post(url, json=bad) as r:
                        assert r.status == 400, bad
                async with s.post(url, data=b"not json", headers={"Content-Type": "application/json"}) as r:
                    assert r.status == 400
                # A form post (all another website could send without a preflight) is refused.
                async with s.post(url, data={"car_id": "9", "name": "evil"}) as r:
                    assert r.status == 415
                async with s.post(url, data='{"car_id": 9, "name": "evil"}', headers={"Content-Type": "text/plain"}) as r:
                    assert r.status == 415
            assert web.car_names.get(9) == "Mystery car"
        finally:
            await web.stop()
    run(main())


def test_map_page_files_are_served(tmp_path):
    async def main():
        web = await started(tmp_path, lambda: None)
        try:
            async with aiohttp.ClientSession() as s:
                for path in ("map.html", "map.js", "map.css", "fonts/Michroma-Regular.ttf"):
                    async with s.get(f"http://127.0.0.1:{web.port}/{path}") as r:
                        assert r.status == 200, path
        finally:
            await web.stop()
    run(main())
