"""Start and stop an OBS recording together with a telemetry recording (run.bat --record X --obs).

Talks to OBS's built-in WebSocket server (OBS 28 and later; protocol v5), with aiohttp's
client, so it adds no dependency. In OBS: Tools > WebSocket Server Settings > Enable,
port 4455; the password goes in config/obs_local.json (git-ignored) or --obs-password.

Sync: OBS reports the moment its recording output has started (RecordStateChanged,
OBS_WEBSOCKET_OUTPUT_STARTED). That time, on this PC's monotonic clock, and the arrival time
of the first FH6 packet on the same clock give the sidecar's video_offset_s (pc/demo.py):
the video time at which the telemetry recording's t = 0 happens. Capture and encoder delay
in OBS make it a frame or two off; the demo page's [ ] keys fix the rest by eye.

After stopping, the video is copied next to the recording as <name>.mp4. If OBS records to
MKV with "Automatically remux to MP4" on, the .mp4 appears a few seconds after the stop and
this waits for it.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import aiohttp

DEFAULT_URL = "ws://127.0.0.1:4455"
OP_HELLO, OP_IDENTIFY, OP_IDENTIFIED, OP_EVENT, OP_REQUEST, OP_RESPONSE = 0, 1, 2, 5, 6, 7
EVENT_OUTPUTS = 1 << 6  # EventSubscription.Outputs: RecordStateChanged
STARTED = "OBS_WEBSOCKET_OUTPUT_STARTED"
STOPPED = "OBS_WEBSOCKET_OUTPUT_STOPPED"
STOP_WAIT_S = 60.0  # OBS finishing the file after StopRecord
REMUX_WAIT_S = 180.0  # remuxing a long 1080p60 recording can take a while


class ObsError(RuntimeError):
    """OBS isn't reachable, refused us, or a request failed."""


def auth_string(password: str, salt: str, challenge: str) -> str:
    """obs-websocket v5: base64(sha256(base64(sha256(password + salt)) + challenge))."""
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


def load_password(path: Path) -> str | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pw = data.get("password") if isinstance(data, dict) else None
    return pw if isinstance(pw, str) and pw else None


class ObsRecorder:
    def __init__(self, url: str = DEFAULT_URL, password: str | None = None, mono=time.monotonic) -> None:
        self.url, self.password, self._mono = url, password, mono
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._reader: asyncio.Task | None = None
        self._pending: dict[str, asyncio.Future] = {}
        self._state: asyncio.Queue[tuple[str, float, dict]] = asyncio.Queue()
        self.started_at: float | None = None  # monotonic time OBS said the recording started
        self.output_path: str | None = None

    async def connect(self) -> None:
        self._session = aiohttp.ClientSession()
        try:
            self._ws = await self._session.ws_connect(self.url, heartbeat=10.0)
        except (aiohttp.ClientError, OSError) as e:
            await self.close()
            raise ObsError(
                f"can't reach OBS at {self.url} ({e}). Is OBS open, with Tools > WebSocket "
                f"Server Settings > Enable WebSocket server ticked?") from e
        hello = await self._receive()
        if hello.get("op") != OP_HELLO:
            raise ObsError(f"unexpected first message from OBS: {hello}")
        ident: dict[str, Any] = {"rpcVersion": 1, "eventSubscriptions": EVENT_OUTPUTS}
        auth = hello["d"].get("authentication")
        if auth:
            if not self.password:
                await self.close()
                raise ObsError("OBS wants a password: put it in config/obs_local.json as "
                               '{"password": "..."} or pass --obs-password (OBS: Tools > WebSocket '
                               "Server Settings > Show Connect Info)")
            ident["authentication"] = auth_string(self.password, auth["salt"], auth["challenge"])
        await self._ws.send_json({"op": OP_IDENTIFY, "d": ident})
        msg = await self._receive()
        if msg.get("op") != OP_IDENTIFIED:
            await self.close()
            raise ObsError("OBS refused the connection (wrong password?)")
        self._reader = asyncio.create_task(self._read())

    async def _receive(self) -> dict:
        assert self._ws is not None
        try:
            msg = await self._ws.receive(timeout=5.0)
        except asyncio.TimeoutError as e:
            raise ObsError(f"nothing from {self.url} within 5 s; is that OBS's WebSocket port?") from e
        if msg.type != aiohttp.WSMsgType.TEXT:
            raise ObsError(f"OBS closed the connection ({msg.type.name}, code {self._ws.close_code})"
                           + (": wrong password?" if self._ws.close_code == 4009 else ""))
        return json.loads(msg.data)

    async def _read(self) -> None:
        assert self._ws is not None
        async for msg in self._ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            now = self._mono()
            m = json.loads(msg.data)
            d = m.get("d", {})
            if m.get("op") == OP_RESPONSE:
                fut = self._pending.pop(d.get("requestId", ""), None)
                if fut and not fut.done():
                    fut.set_result(d)
            elif m.get("op") == OP_EVENT and d.get("eventType") == "RecordStateChanged":
                data = d.get("eventData", {})
                self._state.put_nowait((data.get("outputState", ""), now, data))
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(ObsError("OBS closed the connection"))

    async def request(self, kind: str, data: dict | None = None) -> dict:
        assert self._ws is not None
        rid = uuid.uuid4().hex
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        body: dict[str, Any] = {"requestType": kind, "requestId": rid}
        if data:
            body["requestData"] = data
        try:
            await self._ws.send_json({"op": OP_REQUEST, "d": body})
        except (aiohttp.ClientError, ConnectionError) as e:
            self._pending.pop(rid, None)
            raise ObsError(f"OBS closed the connection before {kind}") from e
        try:
            d = await asyncio.wait_for(fut, 10.0)
        except asyncio.TimeoutError as e:
            raise ObsError(f"OBS didn't answer {kind} within 10 s") from e
        finally:
            self._pending.pop(rid, None)
        status = d.get("requestStatus", {})
        if not status.get("result"):
            raise ObsError(f"OBS {kind} failed: {status.get('comment') or status.get('code')}")
        return d.get("responseData") or {}

    async def _wait_state(self, want: str, timeout: float) -> tuple[float, dict]:
        end = self._mono() + timeout
        while True:
            left = end - self._mono()
            if left <= 0:
                raise ObsError(f"OBS didn't report {want} within {timeout:g} s")
            try:
                state, at, data = await asyncio.wait_for(self._state.get(), left)
            except asyncio.TimeoutError:
                continue  # the check above reports it
            if state == want:
                return at, data

    async def start(self) -> float:
        status = await self.request("GetRecordStatus")
        if status.get("outputActive"):
            raise ObsError("OBS is already recording; stop it first so the video starts with the telemetry")
        try:
            await self.request("StartRecord")
            self.started_at, _ = await self._wait_state(STARTED, 10.0)
        except BaseException:  # Ctrl+C (cancellation) too: don't leave OBS recording on its own
            try:
                await self.request("StopRecord")
            except ObsError:
                pass  # it never started, or OBS is gone
            raise
        return self.started_at

    async def stop(self) -> str | None:
        try:
            data = await self.request("StopRecord")
            self.output_path = data.get("outputPath")
            # The answer comes before OBS has finished writing the file; STOPPED comes after.
            _, ev = await self._wait_state(STOPPED, STOP_WAIT_S)
            self.output_path = ev.get("outputPath") or self.output_path
        except ObsError as e:
            print(f"OBS: stopping the recording: {e}", flush=True)
        return self.output_path

    async def close(self) -> None:
        if self._reader:
            self._reader.cancel()
            await asyncio.gather(self._reader, return_exceptions=True)
        if self._ws is not None:
            await self._ws.close()
        if self._session is not None:
            await self._session.close()
        self._ws = self._session = self._reader = None


def write_sidecar(recording: Path, video_offset_s: float | None, obs_video: str | None) -> Path:
    path = recording.with_suffix(".json")
    data: dict[str, Any] = {"video_offset_s": round(video_offset_s, 3) if video_offset_s is not None else 0.0,
                            "nudge_s": 0.05}
    if obs_video:
        data["obs_video"] = obs_video
    if video_offset_s is None:
        data["note"] = "no telemetry arrived while OBS recorded; sync by hand with [ ] on the demo page"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


async def copy_video(obs_path: str | None, recording: Path, wait_s: float = REMUX_WAIT_S) -> Path | None:
    """Copy OBS's video to <recording>.mp4, waiting for an MKV's remuxed .mp4 if needed."""
    if not obs_path:
        return None
    src = Path(obs_path)
    if src.suffix.lower() != ".mp4":
        src = src.with_suffix(".mp4")
        print(f"OBS: waiting for the MP4 remux ({src.name}); in OBS, Settings > Advanced > "
              f"Recording > 'Automatically remux to MP4' must be on", flush=True)
        end = time.monotonic() + wait_s
        last = -1
        while True:  # done once it exists and has stopped growing
            size = src.stat().st_size if src.is_file() else -1
            if size > 0 and size == last:
                break
            if time.monotonic() > end:
                print(f"OBS: no {src.name} after {wait_s:g} s; copy the video yourself to "
                      f"{recording.with_suffix('.mp4')} (H.264 MP4)", flush=True)
                return None
            last = size
            await asyncio.sleep(1.0)
    dest = recording.with_suffix(".mp4")
    await asyncio.to_thread(shutil.copyfile, src, dest)
    return dest
