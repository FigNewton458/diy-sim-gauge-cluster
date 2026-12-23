import asyncio
import json

import pytest
from aiohttp import web

import obs_sync
from obs_sync import ObsError, ObsRecorder, auth_string, copy_video, write_sidecar

PASSWORD = "supersecretpassword"
SALT, CHALLENGE = "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI=", "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY="


def test_auth_string_matches_the_protocol_docs_example():
    assert auth_string(PASSWORD, SALT, CHALLENGE) == "1Ct943GAT+6YQUUX47Ia/ncufilbe6+oD6lY+5kaCu4="


class FakeObs:
    """Enough of obs-websocket v5 for ObsRecorder."""

    def __init__(self, password=PASSWORD, output_path="C:/Videos/2026-12-21 10-00-00.mkv"):
        self.password, self.output_path = password, output_path
        self.recording = False
        self.requests: list[str] = []
        self.report_started = True
        self.finalized = False  # set just before STOPPED: the file is complete only then
        self.ws = None

    async def handler(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.ws = ws
        hello = {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1}
        if self.password:
            hello["authentication"] = {"challenge": CHALLENGE, "salt": SALT}
        await ws.send_json({"op": 0, "d": hello})
        ident = json.loads((await ws.receive()).data)
        if self.password and ident["d"].get("authentication") != auth_string(self.password, SALT, CHALLENGE):
            await ws.close(code=4009)
            return ws
        assert ident["d"]["eventSubscriptions"] & obs_sync.EVENT_OUTPUTS
        await ws.send_json({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        async for msg in ws:
            d = json.loads(msg.data)["d"]
            kind, rid = d["requestType"], d["requestId"]
            self.requests.append(kind)
            ok, data = True, {}
            if kind == "GetRecordStatus":
                data = {"outputActive": self.recording}
            elif kind == "StartRecord":
                ok = not self.recording
                self.recording = True
            elif kind == "StopRecord":
                self.recording = False
                data = {"outputPath": self.output_path}
            await ws.send_json({"op": 7, "d": {"requestType": kind, "requestId": rid,
                                               "requestStatus": {"result": ok, "code": 100 if ok else 500},
                                               "responseData": data}})
            if kind == "StopRecord":
                await asyncio.sleep(0.05)
                self.finalized = True
                await ws.send_json({"op": 5, "d": {"eventType": "RecordStateChanged", "eventIntent": 64,
                                                   "eventData": {"outputActive": False, "outputState": obs_sync.STOPPED,
                                                                 "outputPath": self.output_path}}})
            if kind == "StartRecord" and self.report_started:
                await asyncio.sleep(0.05)
                await ws.send_json({"op": 5, "d": {"eventType": "RecordStateChanged", "eventIntent": 64,
                                                   "eventData": {"outputActive": True, "outputState": "OBS_WEBSOCKET_OUTPUT_STARTING"}}})
                await ws.send_json({"op": 5, "d": {"eventType": "RecordStateChanged", "eventIntent": 64,
                                                   "eventData": {"outputActive": True, "outputState": obs_sync.STARTED}}})
        return ws


async def serve(fake):
    app = web.Application()
    app.router.add_get("/", fake.handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, f"ws://127.0.0.1:{runner.addresses[0][1]}"


def test_start_and_stop_a_recording():
    async def go():
        fake = FakeObs()
        runner, url = await serve(fake)
        try:
            obs = ObsRecorder(url, PASSWORD)
            await obs.connect()
            started = await obs.start()
            assert started == obs.started_at and fake.recording
            path = await obs.stop()
            await obs.close()
            assert path == fake.output_path and not fake.recording
            assert fake.finalized  # stop() waits until OBS has finished the file
            assert fake.requests == ["GetRecordStatus", "StartRecord", "StopRecord"]
        finally:
            await runner.cleanup()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_refuses_when_already_recording_or_wrong_password():
    async def go():
        fake = FakeObs()
        fake.recording = True
        runner, url = await serve(fake)
        try:
            obs = ObsRecorder(url, PASSWORD)
            await obs.connect()
            with pytest.raises(ObsError, match="already recording"):
                await obs.start()
            await obs.close()
            with pytest.raises(ObsError, match="password"):
                await ObsRecorder(url, None).connect()
            with pytest.raises(ObsError):
                await ObsRecorder(url, "wrong").connect()
        finally:
            await runner.cleanup()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_cancelled_start_stops_obs():
    async def go():
        fake = FakeObs()
        fake.report_started = False
        runner, url = await serve(fake)
        try:
            obs = ObsRecorder(url, PASSWORD)
            await obs.connect()
            task = asyncio.create_task(obs.start())
            while not fake.recording:
                await asyncio.sleep(0.01)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert not fake.recording and obs.started_at is None
            with pytest.raises(ObsError, match="didn't report"):
                await obs._wait_state(obs_sync.STARTED, 0.05)
            await obs.close()
        finally:
            await runner.cleanup()

    asyncio.run(asyncio.wait_for(go(), 10))


def test_obs_quitting_mid_recording_still_saves_the_sync(tmp_path):
    from types import SimpleNamespace

    from gauge_bridge import finish_obs

    async def go():
        fake = FakeObs()
        runner, url = await serve(fake)
        try:
            obs = ObsRecorder(url, PASSWORD)
            await obs.connect()
            started = await obs.start()
            await fake.ws.close()
            await asyncio.sleep(0.05)
            await finish_obs(obs, SimpleNamespace(first_ts=started + 1.5, record=tmp_path / "clip.fh6rec"))
        finally:
            await runner.cleanup()

    asyncio.run(asyncio.wait_for(go(), 10))
    assert json.loads((tmp_path / "clip.json").read_text())["video_offset_s"] == 1.5


def test_unreachable_obs_explains_the_setting():
    async def go():
        with pytest.raises(ObsError, match="WebSocket"):
            await ObsRecorder("ws://127.0.0.1:1", None).connect()

    asyncio.run(go())


def test_sidecar_and_video_copy(tmp_path):
    rec = tmp_path / "demo" / "clip.fh6rec"
    rec.parent.mkdir()
    side = write_sidecar(rec, 1.23456, "C:/v.mkv")
    data = json.loads(side.read_text())
    assert data["video_offset_s"] == 1.235 and data["obs_video"] == "C:/v.mkv" and "note" not in data
    assert "note" in json.loads(write_sidecar(rec, None, None).read_text())

    mkv = tmp_path / "obs" / "rec.mkv"
    mkv.parent.mkdir()
    mkv.write_bytes(b"mkv")
    mkv.with_suffix(".mp4").write_bytes(b"remuxed")
    dest = asyncio.run(copy_video(str(mkv), rec, wait_s=5))
    assert dest == rec.with_suffix(".mp4") and dest.read_bytes() == b"remuxed"
    assert asyncio.run(copy_video(str(tmp_path / "missing.mkv"), rec, wait_s=0.5)) is None
    assert asyncio.run(copy_video(None, rec)) is None


def test_record_clip_end_to_end(tmp_path):
    """run.bat --record X --obs: OBS starts first, the offset is first packet minus OBS start,
    and the video ends up next to the recording."""
    import socket

    import forza_fh6
    from gauge_bridge import Bridge, Stats, run_with_web
    from sources import UdpSource
    from telemetry import Telemetry

    obs_video = tmp_path / "obs" / "2026-12-21 10-00-00.mp4"  # Hybrid MP4: no remux wait
    obs_video.parent.mkdir()
    obs_video.write_bytes(b"video")
    rec = tmp_path / "demo" / "clip.fh6rec"
    packet = forza_fh6.encode(Telemetry(speed_mph=50, rpm=4000, max_rpm=8000, idle_rpm=800, gear=3, race_on=True))

    async def go():
        fake = FakeObs(output_path=str(obs_video))
        runner, url = await serve(fake)
        try:
            src = UdpSource("127.0.0.1", 0)
            await src.start()
            bridge = Bridge(src, [], Stats(), 60.0, rec)
            obs = ObsRecorder(url, PASSWORD)
            task = asyncio.create_task(run_with_web(bridge, None, 1.0, obs=obs))
            while obs.started_at is None:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.3)  # the first packet arrives 0.3 s into the video
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                for _ in range(5):
                    s.sendto(packet, ("127.0.0.1", src.port))
                    await asyncio.sleep(0.01)
            await task
            return fake
        finally:
            await runner.cleanup()

    fake = asyncio.run(asyncio.wait_for(go(), 10))
    assert fake.requests[-1] == "StopRecord" and not fake.recording
    side = json.loads(rec.with_suffix(".json").read_text())
    assert 0.25 < side["video_offset_s"] < 0.6
    assert rec.with_suffix(".mp4").read_bytes() == b"video"
    from recording import read_recording
    assert len(list(read_recording(rec))) == 5
