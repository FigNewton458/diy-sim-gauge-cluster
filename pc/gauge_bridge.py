"""Gauge bridge: reads FH6 telemetry (UDP, replay, or mock) and feeds the outputs.

Run via run.bat, e.g.:
    run.bat --print                      listen for FH6 on the configured UDP port
    run.bat --mock --print               synthetic drive, no game needed
    run.bat --replay drive.fh6rec --print --loop
    run.bat --print --record drive.fh6rec
    run.bat --record demo/clip.fh6rec --obs    also record the screen in OBS, in step (demo clips)
    run.bat --mock --web                 browser gauge view on http://localhost:8765/
    run.bat --serial --print             drive the Pico (found by USB VID) from FH6
    run.bat --demo --serial              demo: game footage in the browser, cluster in step (demo.bat)

Structure: a source task decodes packets into a LatestTelemetry holder; a separate
fixed-rate tick task hands the latest value to every output (`async send(t)`).
"""

from __future__ import annotations

import argparse
import atexit
import asyncio
import json
import signal
import sys
import time
import webbrowser
from collections import deque
from pathlib import Path
from typing import Protocol

PC_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PC_DIR))

from car_makes import CarLogos  # noqa: E402
from car_names import CarNames  # noqa: E402
from demo import DemoSource  # noqa: E402
import obs_sync  # noqa: E402
import forza_fh6  # noqa: E402
from recording import RecordingError, RecordingWriter  # noqa: E402
from shift_point import ShiftPointLearner  # noqa: E402
from sources import MockSource, ReplaySource, SourceError, UdpSource  # noqa: E402
from telemetry import IDLE, Telemetry  # noqa: E402
from serial_output import SerialOutput, parse_vid  # noqa: E402
from web_output import WebOutput, WebOutputError  # noqa: E402

CONFIG_PATH = PC_DIR.parent / "config" / "gauge.json"
OBS_CONFIG = PC_DIR.parent / "config" / "obs_local.json"  # {"password": ...}; git-ignored
DEMO_DIR = PC_DIR.parent / "demo"  # clips for --demo (git-ignored: videos are big)
RECORDINGS_DIR = PC_DIR / "recordings"  # also offered in demo mode, without video
STALE_AFTER_S = 1.0  # default only; main() uses serial.no_signal_timeout_s from config/gauge.json
NO_PACKET_HINT_S = 5.0
NO_PACKET_HINT_REPEAT_S = 30.0


class Output(Protocol):
    async def send(self, t: Telemetry) -> None: ...


class Stats:
    """Counters shared by the bridge and the printer."""

    def __init__(self) -> None:
        self.start = time.monotonic()
        self.packets = 0
        self.decode_errors = 0
        self.last_packet: bytes | None = None
        self._window: deque[float] = deque()  # receipt times in the last second

    def packet(self) -> None:
        now = time.monotonic()
        self.packets += 1
        self._window.append(now)
        self._prune(now)

    def rate(self) -> float:
        self._prune(time.monotonic())
        return float(len(self._window))

    def _prune(self, now: float) -> None:
        while self._window and self._window[0] < now - 1.0:
            self._window.popleft()

    def elapsed(self) -> float:
        return time.monotonic() - self.start


class LatestTelemetry:
    """Most recent decoded telemetry and when it arrived."""

    def __init__(self) -> None:
        self.value: Telemetry | None = None
        self.updated = 0.0

    def set(self, t: Telemetry) -> None:
        self.value, self.updated = t, time.monotonic()

    def get(self, stale_after: float = STALE_AFTER_S) -> Telemetry | None:
        """None before the first packet; IDLE once stale; otherwise the latest value."""
        if self.value is None:
            return None
        return IDLE if time.monotonic() - self.updated > stale_after else self.value


class ConsolePrinter:
    """Prints one scrolling line per update at `hz`."""

    def __init__(self, stats: Stats, hz: float = 10.0, raw: bool = False) -> None:
        self.stats, self.period, self.raw = stats, 1.0 / hz, raw
        self._next = 0.0

    async def send(self, t: Telemetry) -> None:
        now = time.monotonic()
        if now < self._next:
            return
        # Keep a steady cadence; if we fell a whole period behind, restart from now.
        self._next = self._next + self.period if now - self._next < self.period else now + self.period
        line = format_line(self.stats.elapsed(), t, self.stats.rate())
        if self.raw and self.stats.last_packet is not None:
            line += "  " + format_raw(self.stats.last_packet)
        print(line, flush=True)


def format_raw(packet: bytes) -> str:
    """Undecoded FH6 fields used to verify the gear encoding and the 324th byte (first live session)."""
    try:
        f = forza_fh6.raw_fields(packet, ("Gear", "Steer", "Clutch"))
    except ValueError:
        return f"raw: bad length {len(packet)}"
    return f"raw gear={f['Gear']:3d} steer={f['Steer']:4d} clutch={f['Clutch']:3d} last_byte={packet[-1]:3d}"


_HINT_MARK = {1: "^", -1: "v"}  # shift LEDs: ^ red (upshift), v blue (downshift)


def format_line(elapsed: float, t: Telemetry, pkt_rate: float) -> str:
    return (
        f"{elapsed:7.2f}s {t.speed_mph:6.1f} mph {t.rpm:6.0f} rpm  max {t.max_rpm:5.0f}"
        f"  shift {t.shift_rpm:5.0f} up {t.upshift_rpm:5.0f} {_HINT_MARK.get(t.shift_hint, ' ')}"
        f"  idle {t.idle_rpm:4.0f}  gear {t.gear_label():>2}  {'race_on' if t.race_on else 'no_race'}"
        f"  {pkt_rate:4.0f} pkt/s"
    )


class Bridge:
    def __init__(self, source, outputs: list[Output], stats: Stats, rate_hz: float,
                 record: Path | None = None, hint: str | None = None,
                 stale_after: float = STALE_AFTER_S, shift: ShiftPointLearner | None = None,
                 learn: bool = True) -> None:
        self.source, self.outputs, self.stats = source, outputs, stats
        self.learn = learn  # False in demo mode: clips are learned once when they load
        self.rate_hz, self.record, self.hint = rate_hz, record, hint
        self.stale_after = stale_after
        self.shift = shift
        self.latest = LatestTelemetry()
        self.recorded = 0
        self.first_ts: float | None = None  # source time of the first packet (UDP: time.monotonic())
        self._first_error: str | None = None

    async def run(self, duration: float | None = None) -> None:
        writer = RecordingWriter(self.record) if self.record else None
        tasks = [asyncio.create_task(self._read(writer)), asyncio.create_task(self._tick())]
        if self.hint:
            tasks.append(asyncio.create_task(self._hint()))
        try:
            done, _ = await asyncio.wait(
                tasks, timeout=duration, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                task.result()  # re-raise source errors
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if writer:
                self.recorded = writer.count
                writer.close()

    async def _read(self, writer: RecordingWriter | None) -> None:
        t_first: float | None = None
        async for ts, packet in self.source.packets():
            self.stats.packet()
            self.stats.last_packet = packet
            if self.first_ts is None:
                self.first_ts = ts
            if writer:
                if t_first is None:
                    t_first = ts
                writer.write(ts - t_first, packet)
            if self.stats.packets == 1:
                ok = "matches" if len(packet) == forza_fh6.PACKET_SIZE else "DOES NOT match"
                print(f"First packet: {len(packet)} bytes ({ok} expected {forza_fh6.PACKET_SIZE})",
                      flush=True)
            try:
                t = forza_fh6.decode(packet)
            except ValueError as e:
                self.stats.decode_errors += 1
                if self.stats.decode_errors == 1 or self.stats.decode_errors % 1000 == 0:
                    print(f"Decode error #{self.stats.decode_errors}: {e}", flush=True)
                continue
            # The learner sees every packet, not just the output ticks.
            self.latest.set(self.shift.update(t, ts, self.learn) if self.shift else t)
        print("Source finished.", flush=True)

    async def _tick(self) -> None:
        clock = asyncio.get_running_loop().time
        period = 1.0 / self.rate_hz
        next_t = clock()
        while True:
            t = self.latest.get(self.stale_after)
            if t is not None:
                for out in self.outputs:
                    await out.send(t)
            next_t += period
            now = clock()
            if next_t < now:  # fell behind: skip missed ticks rather than bursting
                next_t = now
            await asyncio.sleep(next_t - now)

    async def _hint(self) -> None:
        # Never returns: run() stops on the first finished task, so this must outlive the source.
        await asyncio.sleep(NO_PACKET_HINT_S)
        while True:
            if self.stats.packets == 0:
                print(self.hint, flush=True)
            await asyncio.sleep(NO_PACKET_HINT_REPEAT_S)

    def summary(self) -> str:
        lines = [
            f"Packets: {self.stats.packets}   decode errors: {self.stats.decode_errors}"
            f"   duration: {self.stats.elapsed():.1f} s",
        ]
        if self.record:
            lines.append(f"Recorded {self.recorded} packets to {self.record}")
        return "\n".join(lines)


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_args(argv: list[str] | None, ports: dict) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="run.bat", description="Read FH6 telemetry and drive the gauge outputs."
    )
    src = p.add_mutually_exclusive_group()
    src.add_argument("--mock", action="store_true", help="synthetic 0-200 mph drive, no game needed")
    src.add_argument("--replay", metavar="FILE", type=Path, help="replay a .fh6rec recording")
    src.add_argument("--demo", metavar="DIR", type=Path, nargs="?", const=DEMO_DIR,
                     help="demo player: game footage in the browser with the cluster in step; clips "
                          "from DIR (default demo/) and pc/recordings/. Implies --web")
    p.add_argument("--no-browser", action="store_true", help="with --demo: don't open the browser")
    p.add_argument("--host", default=ports["udp_listen_host"],
                   help="UDP listen address (default %(default)s)")
    p.add_argument("--port", type=int, default=ports["udp_listen_port"],
                   help="UDP listen port; must match FH6's Data Out port (default %(default)s)")
    p.add_argument("--replay-speed", type=float, default=1.0, metavar="X",
                   help="replay speed multiplier (default 1.0)")
    p.add_argument("--loop", action="store_true", help="loop the replay")
    p.add_argument("--mock-hz", type=float, default=120.0, help="mock packet rate (default 120)")
    p.add_argument("--record", metavar="FILE", type=Path, help="also save raw packets to FILE")
    p.add_argument("--overwrite", action="store_true", help="allow --record to replace an existing file")
    p.add_argument("--obs", action="store_true",
                   help="with --record: start and stop an OBS screen recording with it, save the sync "
                        "and copy the video next to the recording (a demo clip)")
    p.add_argument("--obs-url", default=obs_sync.DEFAULT_URL, help="OBS WebSocket server (default %(default)s)")
    p.add_argument("--obs-password", help="OBS WebSocket password (default: config/obs_local.json)")
    p.add_argument("--print", dest="print_", action="store_true", help="live console readout")
    p.add_argument("--raw", action="store_true",
                   help="with --print: also show raw Gear/Steer/Clutch bytes and the last packet byte")
    p.add_argument("--print-hz", type=float, default=10.0, help="console lines per second (default 10)")
    p.add_argument("--web", action="store_true",
                   help="serve the browser gauge view (phone or PC) and stream telemetry to it")
    p.add_argument("--web-port", type=int, default=ports.get("web_port", 8765), metavar="PORT",
                   help="port for --web (default %(default)s)")
    p.add_argument("--serial", action="store_true",
                   help="send the serial protocol to the Pico (found by USB vendor ID)")
    p.add_argument("--serial-port", metavar="COM", help="with --serial: use this port instead of searching")
    p.add_argument("--verbose", action="store_true", help="with --serial: echo every # line from the Pico")
    p.add_argument("--duration", type=float, metavar="S", help="exit after S seconds")
    args = p.parse_args(argv)
    if (args.replay_speed != 1.0 or args.loop) and not args.replay:
        p.error("--replay-speed and --loop need --replay")
    if args.obs and (not args.record or args.replay or args.mock or args.demo):
        p.error("--obs needs --record and a live game (e.g. run.bat --record demo\\clip.fh6rec --obs)")
    if args.obs and args.record and args.record.with_suffix(".mp4").exists() and not args.overwrite:
        p.error(f"{args.record.with_suffix('.mp4')} already exists; pick a new name or add --overwrite")
    if args.no_browser and not args.demo:
        p.error("--no-browser needs --demo")
    if args.demo:
        args.web = True
    if args.raw and not args.print_:
        p.error("--raw needs --print (e.g. run.bat --print --raw)")
    if args.record and args.replay and args.record.resolve() == args.replay.resolve():
        p.error("--record and --replay must be different files")
    if args.record and args.record.exists() and not args.overwrite:
        p.error(f"{args.record} already exists; pick a new name or add --overwrite")
    if (args.serial_port or args.verbose) and not args.serial:
        p.error("--serial-port and --verbose need --serial")
    if not 0 <= args.web_port <= 65535:
        p.error("--web-port must be 0-65535")
    if args.print_hz <= 0 or args.replay_speed <= 0 or args.mock_hz <= 0:
        p.error("rates and speeds must be > 0")
    return args


def _windows_setup() -> None:
    """Finer timer resolution (asyncio sleeps otherwise round to ~15.6 ms), and Ctrl+Break acts like Ctrl+C."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)
        atexit.register(ctypes.windll.winmm.timeEndPeriod, 1)
    except (OSError, AttributeError):
        pass
    signal.signal(signal.SIGBREAK, signal.default_int_handler)


async def run_with_web(bridge: Bridge, web: WebOutput | None, duration: float | None,
                       serial_out: SerialOutput | None = None, open_url: str | None = None,
                       obs: obs_sync.ObsRecorder | None = None) -> None:
    """Run the bridge, with the web server and serial output (if any) started first and
    stopped after, in one loop. open_url: open this page in the default browser once serving."""
    started = []
    try:
        for out in (web, serial_out):
            if out is not None:
                await out.start()
                started.append(out)
        if open_url and web is not None:
            url = open_url.format(port=web.port)
            print(f"Demo player: {url}  (opening it in the browser)", flush=True)
            webbrowser.open(url)
        if obs is not None:
            await obs.connect()
            await obs.start()
            print("OBS: recording. Drive, then press Ctrl+C here to stop both recordings.", flush=True)
        await bridge.run(duration)
    finally:
        for out in reversed(started):
            await out.stop()
        if obs is not None and obs.started_at is not None:
            await finish_obs(obs, bridge)
        elif obs is not None:
            await obs.close()


async def finish_obs(obs: obs_sync.ObsRecorder, bridge: Bridge) -> None:
    """Stop OBS, write the sync sidecar and copy the video next to the telemetry recording."""
    print("OBS: stopping the recording...", flush=True)
    path = await obs.stop()
    await obs.close()
    offset = bridge.first_ts - obs.started_at if bridge.first_ts is not None else None
    side = obs_sync.write_sidecar(bridge.record, offset, path)
    if offset is None:
        print("OBS: no telemetry arrived while recording; the clip has no sync.", flush=True)
    else:
        print(f"OBS: telemetry starts {offset:.3f} s into the video; sync saved to {side}", flush=True)
    video = await obs_sync.copy_video(path, bridge.record)
    if video:
        print(f"OBS: video copied to {video}. The clip is ready for demo.bat.", flush=True)


def main(argv: list[str] | None = None) -> int:
    cfg = load_config()
    ports = cfg["ports"]
    args = parse_args(argv, ports)
    _windows_setup()

    hint = None
    shift = ShiftPointLearner.from_config(cfg)
    try:
        if args.demo:
            folders = [args.demo, RECORDINGS_DIR]
            source = DemoSource(folders, shift)
            n_video = sum(c.video is not None for c in source.clips.values())
            print(f"Source: demo player, {len(source.clips)} clips ({n_video} with video) from "
                  f"{' and '.join(str(f) for f in folders)}")
            if not args.demo.is_dir():
                print(f"  ({args.demo} doesn't exist yet: put <name>.fh6rec + <name>.mp4 clips there)")
        elif args.mock:
            source = MockSource(args.mock_hz)
            print(f"Source: mock drive at {args.mock_hz:g} Hz")
        elif args.replay:
            source = ReplaySource(args.replay, args.replay_speed, args.loop)
            print(f"Source: replay {args.replay} at {args.replay_speed:g}x{' (looping)' if args.loop else ''}")
        else:
            source = UdpSource(args.host, args.port)
            print(f"Source: listening for FH6 Data Out on UDP {args.host}:{args.port}")
            hint = (
                f"No packets yet. In FH6: Settings > HUD and Gameplay > Data Out = On, "
                f"IP {args.host}, port {args.port}."
            )
    except SourceError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    stats = Stats()
    outputs: list[Output] = []
    if args.print_:
        outputs.append(ConsolePrinter(stats, args.print_hz, args.raw))
    car_names = CarNames()  # shared: a name typed on the phone also picks the OLED logo
    web = None
    if args.web:
        # Quiet: with --print the console readout shows activity; without it, one status line every 10 s.
        web = WebOutput(args.web_port, heartbeat_s=None if args.print_ else 10.0,
                        gear_map=shift.map_snapshot, car_names=car_names, game=forza_fh6.GAME,
                        demo=source if args.demo else None)
        outputs.append(web)
    serial_out = None
    if args.serial:
        s = cfg["serial"]
        # Every source (live, replay, mock) is FH6 for now; later readers bring their own GAME.
        logos = CarLogos(car_names.get, fallback=forza_fh6.GAME[0])
        print(f"OLED logos: {len(logos.lines)} loaded")
        serial_out = SerialOutput(parse_vid(s["usb_vid"]), int(s["baud"]), args.serial_port,
                                  verbose=args.verbose, game=forza_fh6.GAME, logo_for=logos.line)
        outputs.append(serial_out)
        if web is not None:
            web.pico_port = lambda: serial_out.connected_port
    bridge = Bridge(source, outputs, stats, ports["output_rate_hz"], args.record, hint,
                    stale_after=cfg["serial"]["no_signal_timeout_s"], shift=shift,
                    learn=not args.demo)
    obs = None
    if args.obs:
        obs = obs_sync.ObsRecorder(args.obs_url, args.obs_password or obs_sync.load_password(OBS_CONFIG))
    if args.record:
        print(f"Recording to {args.record}" + (" (and the screen in OBS)" if obs else ""))
    print("Press Ctrl+C to stop.", flush=True)

    code = 0
    try:
        open_url = "http://localhost:{port}/demo.html" if args.demo and not args.no_browser else None
        asyncio.run(run_with_web(bridge, web, args.duration, serial_out, open_url, obs))
    except KeyboardInterrupt:
        print("\nStopped.")
    except (SourceError, RecordingError, WebOutputError, obs_sync.ObsError) as e:
        print(f"Error: {e}", file=sys.stderr)
        code = 2
    print(bridge.summary(), flush=True)
    if serial_out is not None:
        print(f"Serial: {serial_out.sent} frames sent", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
