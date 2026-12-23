import asyncio
import json
import shutil

import aiohttp
import pytest
from conftest import REPO_ROOT

import forza_fh6
from demo import DEFAULT_NUDGE_S, Clip, DemoSource, VideoClock, find_clips, load_clip
from recording import RecordingError, RecordingWriter
from shift_point import ShiftPointLearner
from telemetry import Telemetry
from web_output import WebOutput

CFG = json.loads((REPO_ROOT / "config" / "gauge.json").read_text(encoding="utf-8"))


def pkt(mph: float, rpm: float = 3000, gear: int = 3) -> bytes:
    return forza_fh6.encode(Telemetry(speed_mph=mph, rpm=rpm, max_rpm=8000, idle_rpm=800,
                                      gear=gear, race_on=True))


def write_rec(path, samples):
    with RecordingWriter(path) as w:
        for t, p in samples:
            w.write(t, p)


@pytest.fixture
def clipdir(tmp_path):
    d = tmp_path / "demo"
    d.mkdir()
    # 0..2 s at 100 Hz, a 1 s gap (menus), then 3..4 s. Speed = 10 x time, so it shows the time.
    samples = [(i / 100, pkt(i / 10)) for i in range(201)] + [(3 + i / 100, pkt(30 + i / 10)) for i in range(101)]
    write_rec(d / "drive.fh6rec", samples)
    (d / "drive.mp4").write_bytes(b"\x00" * 1000)
    (d / "drive.json").write_text(json.dumps({"video_offset_s": 1.5, "nudge_s": 0.0}))
    write_rec(d / "novideo.fh6rec", samples[:50])
    (d / "notes.txt").write_text("ignored")
    return d


def test_find_clips_pairs_files_and_puts_video_first(clipdir, tmp_path):
    other = tmp_path / "rec"
    other.mkdir()
    shutil.copy(clipdir / "novideo.fh6rec", other / "novideo.fh6rec")  # same name: first folder wins
    shutil.copy(clipdir / "novideo.fh6rec", other / "aaa.fh6rec")
    clips = find_clips([clipdir, other])
    assert [c.name for c in clips] == ["drive", "aaa", "novideo"]
    drive, _, novideo = clips
    assert drive.video == clipdir / "drive.mp4" and drive.video_offset_s == 1.5 and drive.nudge_s == 0.0
    assert novideo.video is None and novideo.nudge_s == DEFAULT_NUDGE_S and novideo.folder == "demo"


def test_index_at_respects_gaps(clipdir):
    lc = load_clip(find_clips([clipdir])[0], None)
    assert lc.index_at(-0.1) is None
    assert forza_fh6.decode(lc.packets[lc.index_at(1.005)]).speed_mph == pytest.approx(10.0, abs=0.01)
    assert lc.index_at(2.2) is not None  # within GAP_S of the last packet before the gap
    assert lc.index_at(2.5) is None  # FH6 wasn't sending: no signal
    assert lc.index_at(3.0) is not None
    assert lc.index_at(4.5) is None  # past the end


def test_truncated_recording_plays_what_is_there(clipdir, capsys):
    path = clipdir / "drive.fh6rec"
    path.write_bytes(path.read_bytes()[:-100])
    lc = load_clip(find_clips([clipdir])[0], None)
    assert len(lc.times) == 301  # of 302: the cut one is dropped
    assert "ends early" in capsys.readouterr().out
    (clipdir / "empty.fh6rec").write_bytes(b"nope")
    with pytest.raises(RecordingError):
        load_clip(Clip("empty", clipdir / "empty.fh6rec"), None)


def test_load_prelearns_the_shift_map():
    learner = ShiftPointLearner.from_config(CFG)
    clip = Clip("s", REPO_ROOT / "pc" / "recordings" / "sample_downshift_2026-11-01.fh6rec")
    load_clip(clip, learner)
    assert learner.current is not None and learner.current.mapped
    # learn=False after that: hints come from the map, nothing more is learned.
    n = sum(len(v) for v in learner.current.bins.values())
    t = forza_fh6.decode(load_clip(clip, None).packets[3000])
    learner.update(t, 1.0, learn=False)
    assert sum(len(v) for v in learner.current.bins.values()) == n


def test_video_clock_extrapolates_holds_and_hides_jitter():
    now = [100.0]
    c = VideoClock(mono=lambda: now[0])
    c.update("a", 10.0, playing=True)
    now[0] += 0.5
    assert c.now() == pytest.approx(10.5)
    c.update("a", 10.45, playing=True)  # page slightly behind our estimate: don't go backwards
    assert c.now() == pytest.approx(10.5)
    now[0] += 0.1
    assert c.now() == pytest.approx(10.55)
    c.update("a", 3.0, playing=True)  # a real seek back
    assert c.now() == pytest.approx(3.0)
    c.update("a", 3.0, playing=False)
    now[0] += 5
    assert c.now() == 3.0
    c.update("a", 1.0, playing=False)  # seek while paused
    assert c.now() == 1.0


def test_source_follows_the_clock_with_offset_and_nudge(clipdir):
    async def go():
        src = DemoSource([clipdir])
        await src.ensure_loaded("drive")
        got = []

        async def take():
            async for t, p in src.packets():
                got.append((t, forza_fh6.decode(p).speed_mph))

        task = asyncio.create_task(take())
        src.set_clock("drive", 2.5, playing=False)  # video 2.5 s - offset 1.5 = recording 1.0 s
        await asyncio.sleep(0.25)
        held = list(got)
        src.set_nudge("drive", 0.5)  # needles 0.5 s ahead
        await asyncio.sleep(0.15)
        src.set_clock("drive", 0.0, playing=False)  # before the recording: nothing sent
        await asyncio.sleep(0.05)
        n = len(got)
        await asyncio.sleep(0.2)
        task.cancel()
        return held, got, n

    held, got, n = asyncio.run(go())
    assert held and all(mph == pytest.approx(10.0, abs=0.01) for _, mph in held)
    assert len(held) >= 2  # paused: the held packet is repeated so outputs don't go idle
    assert got[n - 1][1] == pytest.approx(15.0, abs=0.01)
    assert len(got) == n
    assert json.loads((clipdir / "drive.json").read_text())["nudge_s"] == 0.5


def test_web_endpoints_and_clock_messages(clipdir):
    async def go():
        src = DemoSource([clipdir])
        web = WebOutput(0, "127.0.0.1", announce=False, demo=src, pico_port=lambda: "COM7")
        await web.start()
        base = f"http://127.0.0.1:{web.port}"
        try:
            async with aiohttp.ClientSession() as s:
                clips = await (await s.get(base + "/demo/clips.json")).json()
                assert [c["name"] for c in clips] == ["drive", "novideo"]
                assert clips[0]["video"] and clips[0]["duration_s"] is None
                r = await s.get(base + "/demo/video/drive", headers={"Range": "bytes=100-199"})
                assert r.status == 206 and len(await r.read()) == 100
                assert (await s.get(base + "/demo/video/novideo")).status == 404
                assert (await s.get(base + "/demo/video/..%2Fdrive")).status == 404
                status = await (await s.get(base + "/demo/status.json")).json()
                assert status["pico"] == "COM7"
                async with s.ws_connect(base + "/ws") as ws:
                    await ws.send_str("not json")
                    await ws.send_json({"type": "clock", "clip": "nope", "t": 1, "playing": True})
                    await ws.send_json({"type": "clock", "clip": "novideo", "t": 0.2, "playing": True})
                    for _ in range(100):
                        if "novideo" in src.loaded:
                            break
                        await asyncio.sleep(0.02)
                    assert "novideo" in src.loaded and src.clock.clip == "novideo"
                    await ws.send_json({"type": "nudge", "clip": "drive", "nudge_s": 0.12})
                    await asyncio.sleep(0.1)
                    assert src.clips["drive"].nudge_s == 0.12
                clips = await (await s.get(base + "/demo/clips.json")).json()
                assert clips[1]["duration_s"] == pytest.approx(0.49)
        finally:
            await web.stop()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_one_page_drives_at_a_time_and_closing_it_pauses(clipdir):
    async def go():
        src = DemoSource([clipdir])
        web = WebOutput(0, "127.0.0.1", announce=False, demo=src)
        await web.start()
        url = f"http://127.0.0.1:{web.port}/ws"

        async def clock(ws, t, playing):
            await ws.send_json({"type": "clock", "clip": "novideo", "t": t, "playing": playing})
            await asyncio.sleep(0.05)

        try:
            async with aiohttp.ClientSession() as s:
                a, b = await s.ws_connect(url), await s.ws_connect(url)
                await clock(a, 100.0, True)
                await clock(b, 5.0, False)  # a second page, paused: ignored
                assert src.clock.playing and src.clock.now() >= 100
                await clock(b, 5.0, True)  # it starts playing: takes over
                await clock(a, 100.5, True)
                assert 5 <= src.clock.now() < 6
                await a.close()
                assert src.clock.playing
                await b.close()
                await asyncio.sleep(0.05)
                assert not src.clock.playing and 5 <= src.clock.now() < 6
        finally:
            await web.stop()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_websocket_refuses_other_sites():
    async def go():
        web = WebOutput(0, "127.0.0.1", announce=False)
        await web.start()
        url = f"http://127.0.0.1:{web.port}"
        try:
            async with aiohttp.ClientSession() as s:
                with pytest.raises(aiohttp.WSServerHandshakeError) as e:
                    await s.ws_connect(url + "/ws", origin="https://example.com")
                assert e.value.status == 403
                await (await s.ws_connect(url + "/ws", origin=url)).close()
        finally:
            await web.stop()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_demo_routes_only_in_demo_mode():
    async def go():
        web = WebOutput(0, "127.0.0.1", announce=False)
        await web.start()
        try:
            async with aiohttp.ClientSession() as s:
                r = await s.get(f"http://127.0.0.1:{web.port}/demo/clips.json")
                assert r.status == 404
        finally:
            await web.stop()

    asyncio.run(go())


def test_demo_and_obs_arguments(tmp_path):
    from gauge_bridge import parse_args

    ports = {"udp_listen_host": "127.0.0.1", "udp_listen_port": 5610}
    a = parse_args(["--demo"], ports)
    assert a.web and a.demo.name == "demo"
    assert parse_args(["--demo", str(tmp_path)], ports).demo == tmp_path
    with pytest.raises(SystemExit):
        parse_args(["--no-browser"], ports)
    with pytest.raises(SystemExit):
        parse_args(["--obs"], ports)  # needs --record
    with pytest.raises(SystemExit):
        parse_args(["--obs", "--record", str(tmp_path / "x.fh6rec"), "--mock"], ports)
    (tmp_path / "y.mp4").write_bytes(b"")
    with pytest.raises(SystemExit):
        parse_args(["--obs", "--record", str(tmp_path / "y.fh6rec")], ports)  # video would be overwritten
    assert parse_args(["--obs", "--record", str(tmp_path / "x.fh6rec")], ports).obs
