"""Browser gauge view output: an aiohttp server with a static page and a WebSocket.

    GET /                 pc/web/index.html (and the other files in pc/web/)
    GET /config.json      config/gauge.json, re-read on every request (edit, then reload the page)
    GET /game.json        {"id", "name"} of the game being read (the boot screen shows the name)
    GET /vectors/index.json, /vectors/<file>   tests/vectors/ for pc/web/selftest.html
    GET /map.json         the current car's learned gear map, for pc/web/map.html
    POST /car_name        {"car_id", "name"} saves a typed car name; a blank name removes it
    Demo mode only (run.bat --demo, pc/demo.py; pc/web/demo.html):
    GET /demo/clips.json  the clips, with whether each has a video and its sync settings
    GET /demo/video/{name}  the clip's .mp4 (range requests, so the page can seek)
    GET /demo/status.json {"pico": COM port or null, "loading": [names]}
    WebSocket messages from the page: {"type": "clock", "clip", "t", "playing", "rate"} and
                          {"type": "nudge", "clip", "nudge_s"}
    GET /ws               WebSocket; each message is the latest telemetry as JSON:
                          {"speed_mph", "rpm", "max_rpm", "shift_rpm", "shift_hint", "shift_gear",
                           "steady_hint", "steady_gear", "up_rpm", "down_rpm", "gear", "race_on"}

The bridge calls `send(t)` at its tick rate. send() never waits on a client: each
client has its own sender task that always sends the newest frame and skips any
it fell behind on. A client that can't take a frame within SEND_TIMEOUT_S, or
whose connection is dead, is dropped.
"""

from __future__ import annotations

import asyncio
import errno
import json
import math
import re
import socket
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

from car_names import MAX_CAR_ID, CarNames
from telemetry import Telemetry

PC_DIR = Path(__file__).resolve().parent
REPO_ROOT = PC_DIR.parent
WEB_DIR = PC_DIR / "web"
CONFIG_PATH = REPO_ROOT / "config" / "gauge.json"
VECTORS_DIR = REPO_ROOT / "tests" / "vectors"
SAMPLES_DIR = REPO_ROOT / "samples"

SEND_TIMEOUT_S = 2.0
HEARTBEAT_S = 10.0  # WebSocket ping interval; finds clients that vanished without closing
_VECTOR_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.json$")
_SAMPLE_NAME = re.compile(r"^[A-Za-z0-9_.-]+\.(html|txt)$")
_NO_CACHE = {"Cache-Control": "no-cache"}


class WebOutputError(RuntimeError):
    """The web server could not start (e.g. port in use)."""


def telemetry_json(t: Telemetry) -> str:
    return json.dumps({
        "speed_mph": round(t.speed_mph, 2),
        "rpm": round(t.rpm, 1),
        "max_rpm": round(t.max_rpm, 1),
        "shift_rpm": round(t.shift_rpm, 1),
        "shift_hint": t.shift_hint,
        "shift_gear": t.shift_gear,
        "steady_hint": t.steady_hint,
        "steady_gear": t.steady_gear,
        "up_rpm": round(t.oled_up_rpm, 1),
        "down_rpm": round(t.oled_down_rpm, 1),
        "gear": t.gear,
        "race_on": bool(t.race_on),
    }, separators=(",", ":"))


def lan_ipv4_addresses() -> list[str]:
    """This PC's LAN IPv4 addresses (stdlib only). Primary route first; no loopback/link-local."""
    found: list[str] = []
    # The address the OS would use for outbound traffic. connect() on UDP sends nothing.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # TEST-NET-1, never routed
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    out: list[str] = []
    for ip in found:
        if ip.startswith(("127.", "169.254.", "0.")) or ip in out:
            continue
        out.append(ip)
    return out


class _Client:
    """One browser connection with a one-slot 'latest frame' mailbox."""

    def __init__(self, ws: web.WebSocketResponse, peer: str) -> None:
        self.ws, self.peer = ws, peer
        self.pending: str | None = None
        self.ready = asyncio.Event()
        self.playing = False  # demo page: its last clock message said it was playing

    def offer(self, data: str) -> None:
        self.pending = data
        self.ready.set()

    async def pump(self) -> None:
        while not self.ws.closed:
            await self.ready.wait()
            self.ready.clear()
            data, self.pending = self.pending, None
            if data is None:
                continue
            try:
                await asyncio.wait_for(self.ws.send_str(data), SEND_TIMEOUT_S)
            except (asyncio.TimeoutError, ConnectionError, RuntimeError, OSError):
                await self.ws.close()
                return


class WebOutput:
    """Bridge output that serves the browser gauge view. Call start() before the bridge runs."""

    def __init__(self, port: int = 8765, host: str = "0.0.0.0", *,
                 web_dir: Path = WEB_DIR, config_path: Path = CONFIG_PATH,
                 vectors_dir: Path = VECTORS_DIR, samples_dir: Path = SAMPLES_DIR,
                 heartbeat_s: float | None = None,
                 announce: bool = True,
                 gear_map: Callable[[], dict[str, Any] | None] | None = None,
                 car_names: CarNames | None = None,
                 game: tuple[str, str] | None = None,
                 demo: Any = None,
                 pico_port: Callable[[], str | None] | None = None) -> None:
        self.port, self.host = port, host
        self.demo = demo  # a demo.DemoSource in demo mode
        self._demo_owner: _Client | None = None  # the demo page whose clock the cluster follows
        self.pico_port = pico_port
        self.game = game
        self.web_dir, self.config_path, self.vectors_dir = web_dir, config_path, vectors_dir
        self.samples_dir = samples_dir
        self.heartbeat_s = heartbeat_s  # print a status line this often (None = never)
        self.announce = announce
        self.gear_map, self.car_names = gear_map, car_names
        self.clients: set[_Client] = set()
        self.sent = 0
        self._runner: web.AppRunner | None = None
        self._next_heartbeat = 0.0

    # ------------------------------------------------------------------ lifecycle

    def make_app(self) -> web.Application:
        app = web.Application()
        app.router.add_get("/ws", self._ws)
        app.router.add_get("/config.json", self._config)
        app.router.add_get("/game.json", self._game)
        app.router.add_get("/map.json", self._map)
        app.router.add_post("/car_name", self._car_name)
        app.router.add_get("/vectors/index.json", self._vector_index)
        app.router.add_get("/vectors/{name}", self._vector_file)
        app.router.add_get("/samples/", self._sample_index)
        app.router.add_get("/samples/{name}", self._sample_file)
        if self.demo is not None:
            app.router.add_get("/demo/clips.json", self._demo_clips)
            app.router.add_get("/demo/video/{name}", self._demo_video)
            app.router.add_get("/demo/status.json", self._demo_status)
        app.router.add_get("/", self._index)
        app.router.add_get("/{path:.+}", self._static)
        app.on_shutdown.append(self._close_clients)
        return app

    async def start(self) -> None:
        runner = web.AppRunner(self.make_app(), access_log=None, handle_signals=False)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        try:
            await site.start()
        except OSError as e:
            await runner.cleanup()
            if e.errno == errno.EADDRINUSE or getattr(e, "winerror", None) in (10048, 10013):
                raise WebOutputError(
                    f"web port {self.port} is already in use (is another run.bat --web open?). "
                    f"Close it, or pick another port with --web-port."
                ) from e
            raise WebOutputError(f"could not start the web server on port {self.port}: {e}") from e
        self._runner = runner
        if self.port == 0 and runner.addresses:  # ephemeral port (tests)
            self.port = runner.addresses[0][1]
        if self.announce:
            self._print_urls()

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    def _print_urls(self) -> None:
        lines = ["Gauge view (open in a browser):", f"  this PC:  http://localhost:{self.port}/"]
        ips = lan_ipv4_addresses()
        for ip in ips:
            lines.append(f"  phone:    http://{ip}:{self.port}/   (same Wi-Fi)")
            lines.append(f"  gear map: http://{ip}:{self.port}/map.html")
            lines.append(f"  samples:  http://{ip}:{self.port}/samples/")
        if not ips:
            lines.append("  phone:    no LAN address found; is this PC on Wi-Fi/Ethernet?")
        lines.append(
            "  If the phone can't connect: allow Python on Private networks when Windows asks, or run "
            f"(admin): netsh advfirewall firewall add rule name=\"Gauge view {self.port}\" dir=in "
            f"action=allow protocol=TCP localport={self.port} profile=private"
        )
        print("\n".join(lines), flush=True)

    # ------------------------------------------------------------------ output interface

    async def send(self, t: Telemetry) -> None:
        if self.clients:
            data = telemetry_json(t)
            for c in list(self.clients):
                if c.ws.closed:
                    self.clients.discard(c)
                else:
                    c.offer(data)
            self.sent += 1
        if self.heartbeat_s:
            now = time.monotonic()
            if now >= self._next_heartbeat:
                if self._next_heartbeat:
                    print(f"web: {len(self.clients)} browser(s) connected; {t.speed_mph:5.1f} mph "
                          f"{t.rpm:5.0f} rpm gear {t.gear_label()}", flush=True)
                self._next_heartbeat = now + self.heartbeat_s

    # ------------------------------------------------------------------ handlers

    async def _ws(self, request: web.Request) -> web.WebSocketResponse:
        # Browsers let any site open a WebSocket here, so only our own pages may (no Origin: not a browser).
        origin = request.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
            raise web.HTTPForbidden(text="cross-site WebSocket refused")
        ws = web.WebSocketResponse(heartbeat=HEARTBEAT_S)
        await ws.prepare(request)
        client = _Client(ws, request.remote or "?")
        self.clients.add(client)
        if self.announce:
            print(f"web: browser connected from {client.peer} ({len(self.clients)} open)", flush=True)
        pump = asyncio.create_task(client.pump())
        try:
            async for msg in ws:  # only the demo page sends anything
                if msg.type == WSMsgType.ERROR:
                    break
                if msg.type == WSMsgType.TEXT and self.demo is not None:
                    await self._demo_message(msg.data, client)
        finally:
            self.clients.discard(client)
            if client is self._demo_owner:  # the page was closed: hold the cluster where it is
                self._demo_owner = None
                clock = self.demo.clock
                if clock.clip is not None:
                    self.demo.set_clock(clock.clip, clock.now(), False)
            pump.cancel()
            await asyncio.gather(pump, return_exceptions=True)
            if self.announce:
                print(f"web: browser {client.peer} disconnected ({len(self.clients)} open)", flush=True)
        return ws

    async def _close_clients(self, app: web.Application) -> None:
        for c in list(self.clients):
            await c.ws.close()

    async def _config(self, request: web.Request) -> web.Response:
        try:
            text = self.config_path.read_text(encoding="utf-8")
            json.loads(text)  # don't serve a half-edited file as if it were fine
        except (OSError, ValueError) as e:
            return web.Response(status=500, text=f"config/gauge.json: {e}", headers=_NO_CACHE)
        return web.Response(text=text, content_type="application/json", headers=_NO_CACHE)

    async def _game(self, request: web.Request) -> web.Response:
        body = {"id": self.game[0], "name": self.game[1]} if self.game else {}
        return web.json_response(body, headers=_NO_CACHE)

    async def _map(self, request: web.Request) -> web.Response:
        snap = self.gear_map() if self.gear_map else None
        if snap is not None and self.car_names is not None:
            snap = {**snap, "name": self.car_names.get(snap["car_id"])}
        return web.json_response(snap, headers=_NO_CACHE)

    async def _car_name(self, request: web.Request) -> web.Response:
        if self.car_names is None:
            raise web.HTTPNotFound()
        # JSON only: a web page elsewhere can't send this type to us without a CORS preflight we don't answer.
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            body = await request.json()
            car_id, name = body["car_id"], body["name"]
            if type(car_id) is not int or not 0 <= car_id <= MAX_CAR_ID or not isinstance(name, str):
                raise ValueError("car_id must be an integer and name a string")
            self.car_names.set(car_id, name)
        except (ValueError, KeyError, TypeError) as e:
            raise web.HTTPBadRequest(text=str(e)) from e
        except OSError as e:
            raise web.HTTPInternalServerError(text=f"could not save the name: {e}") from e
        return web.json_response({"name": self.car_names.get(car_id)}, headers=_NO_CACHE)

    async def _vector_index(self, request: web.Request) -> web.Response:
        names = sorted(p.name for p in self.vectors_dir.glob("*.json") if p.name != "index.json") \
            if self.vectors_dir.is_dir() else []
        return web.json_response(names, headers=_NO_CACHE)

    async def _vector_file(self, request: web.Request) -> web.StreamResponse:
        name = request.match_info["name"]
        path = self.vectors_dir / name
        if not _VECTOR_NAME.match(name) or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers=_NO_CACHE)

    async def _sample_index(self, request: web.Request) -> web.Response:
        """A tappable list of the review files in samples/, for opening them on a phone."""
        names = sorted(p.name for p in self.samples_dir.iterdir() if _SAMPLE_NAME.match(p.name))             if self.samples_dir.is_dir() else []
        items = "".join(f'<li><a href="{n}">{n}</a></li>' for n in names) or "<li>(none)</li>"
        page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                '<title>Samples</title><body style="background:#111;color:#ddd;font:18px sans-serif;padding:1em">'
                f'<h1 style="font-size:1.3em">Review samples</h1><ul style="line-height:2.2">{items}</ul>'
                '<p><a href="/">Live gauge view</a></p>')
        return web.Response(text=page, content_type="text/html", headers=_NO_CACHE)

    async def _sample_file(self, request: web.Request) -> web.StreamResponse:
        name = request.match_info["name"]
        path = self.samples_dir / name
        if not _SAMPLE_NAME.match(name) or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers=_NO_CACHE)

    async def _demo_message(self, text: str, client: _Client) -> None:
        try:
            m = json.loads(text)
            clip = m["clip"]
            if not isinstance(clip, str) or clip not in self.demo.clips:
                return
            if m.get("type") == "clock":
                t, rate = float(m["t"]), float(m.get("rate", 1.0))
                if not (math.isfinite(t) and math.isfinite(rate)):
                    return
                playing = bool(m["playing"])
                self.demo.request_load(clip, self.announce)
                # One page drives at a time: the first, until another one starts playing.
                if self._demo_owner is None or (playing and not client.playing):
                    self._demo_owner = client
                client.playing = playing
                if client is self._demo_owner:
                    self.demo.set_clock(clip, t, playing, rate)
            elif m.get("type") == "nudge":
                nudge = float(m["nudge_s"])
                if math.isfinite(nudge):
                    self.demo.set_nudge(clip, nudge)
        except (ValueError, KeyError, TypeError):
            return  # a malformed message from the page is ignored
        except OSError as e:
            print(f"demo: could not save the sync for {m.get('clip')}: {e}", flush=True)

    async def _demo_clips(self, request: web.Request) -> web.Response:
        return web.json_response(self.demo.rescan(), headers=_NO_CACHE)

    async def _demo_video(self, request: web.Request) -> web.StreamResponse:
        clip = self.demo.clips.get(request.match_info["name"])
        if clip is None or clip.video is None or not clip.video.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(clip.video)

    async def _demo_status(self, request: web.Request) -> web.Response:
        return web.json_response({
            "pico": self.pico_port() if self.pico_port else None,
            "serial": self.pico_port is not None,
            "loading": sorted(self.demo.loading),
        }, headers=_NO_CACHE)

    async def _index(self, request: web.Request) -> web.StreamResponse:
        return web.FileResponse(self.web_dir / "index.html", headers=_NO_CACHE)

    async def _static(self, request: web.Request) -> web.StreamResponse:
        root = self.web_dir.resolve()
        path = (root / request.match_info["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers=_NO_CACHE)
