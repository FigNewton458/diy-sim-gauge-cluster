"""Demo mode: game footage on screen, the cluster in step with it.

A clip is a telemetry recording (<name>.fh6rec), optionally with the video of the same
drive (<name>.mp4) and a sidecar (<name>.json) holding the sync:

    {"video_offset_s": 1.234,   video time at which the recording's t = 0 happens
                                (written by run.bat --record ... --obs; 0 if unknown)
     "nudge_s": 0.05}           extra lead set with the [ ] keys on the demo page

    recording t = video t - video_offset_s + nudge_s

The browser page (pc/web/demo.html) is the clock: it plays the video and tells the app
where it is (play, pause, seek, and a few times a second). DemoSource turns that into
packets for the normal bridge, so the Pico, the gauge view and the shift learner see
exactly what they would see live. Clips without a video play on a clock the page runs
itself, with the on-screen gauges as the picture.

Each clip is read through the shift learner once when it loads, so the shift lights and
OLED shift numbers are right from the first gear change.
"""

from __future__ import annotations

import asyncio
import bisect
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

import forza_fh6
from recording import RecordingError, read_recording
from shift_point import ShiftPointLearner

DEFAULT_NUDGE_S = 0.05  # needles trail by roughly their lag (tau 0.08 s); LEDs and OLED don't
GAP_S = 0.25  # a gap longer than this in a recording is FH6 not sending (menus): no signal
POLL_S = 1 / 200  # how often DemoSource checks the clock
HOLD_REPEAT_S = 0.1  # while paused, re-send the held packet this often so outputs don't go idle
JITTER_S = 0.15  # while playing, a clock update this far behind is jitter, not a seek
_NAME = re.compile(r"^[A-Za-z0-9 _.()-]+$")


@dataclass
class Clip:
    name: str
    recording: Path
    video: Path | None = None
    video_offset_s: float = 0.0
    nudge_s: float = DEFAULT_NUDGE_S
    folder: str = ""  # which clip folder it came from (shown on the page)

    @property
    def sidecar(self) -> Path:
        return self.recording.with_suffix(".json")

    def info(self) -> dict:
        return {"name": self.name, "video": self.video is not None, "folder": self.folder,
                "nudge_s": round(self.nudge_s, 3), "video_offset_s": round(self.video_offset_s, 3)}

    def save_nudge(self, nudge_s: float) -> None:
        self.nudge_s = nudge_s
        data = read_sidecar(self.sidecar)
        data["nudge_s"] = round(nudge_s, 3)
        data.setdefault("video_offset_s", round(self.video_offset_s, 3))
        self.sidecar.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@dataclass
class LoadedClip:
    clip: Clip
    times: list[float]
    packets: list[bytes]
    duration: float = field(init=False)

    def __post_init__(self) -> None:
        self.duration = self.times[-1] if self.times else 0.0

    def index_at(self, t: float) -> int | None:
        """Index of the packet showing at recording time t; None if FH6 wasn't sending then."""
        i = bisect.bisect_right(self.times, t) - 1
        if i < 0 or t - self.times[i] > GAP_S:
            return None
        return i


def read_sidecar(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def find_clips(folders: list[Path]) -> list[Clip]:
    """Every <name>.fh6rec in the folders, with its <name>.mp4 and <name>.json if present.
    Clips with a video come first. A name found twice keeps the first folder's clip."""
    clips: dict[str, Clip] = {}
    for folder in folders:
        if not folder.is_dir():
            continue
        for rec in sorted(folder.glob("*.fh6rec")):
            name = rec.stem
            if name in clips or not _NAME.match(name):
                continue
            side = read_sidecar(rec.with_suffix(".json"))
            video = rec.with_suffix(".mp4")
            clips[name] = Clip(
                name, rec, video if video.is_file() else None,
                video_offset_s=_num(side.get("video_offset_s"), 0.0),
                nudge_s=_num(side.get("nudge_s"), DEFAULT_NUDGE_S),
                folder=folder.name,
            )
    return sorted(clips.values(), key=lambda c: (c.video is None, c.name.lower()))


def _num(v: object, default: float) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def load_clip(clip: Clip, learner: ShiftPointLearner | None) -> LoadedClip:
    """Read the recording; run it through the learner once so its gear maps are ready."""
    times: list[float] = []
    packets: list[bytes] = []
    try:
        for t, packet in read_recording(clip.recording):
            if times and t < times[-1]:
                raise RecordingError(f"{clip.recording}: timestamps go backwards at record {len(times)}")
            times.append(t)
            packets.append(packet)
            if learner is not None:
                try:
                    learner.update(forza_fh6.decode(packet))  # no time: learn only, no hint timeout
                except ValueError:
                    pass
    except RecordingError as e:
        if "truncated" not in str(e) or not times:
            raise
        # The app was stopped mid-write (or the copy was cut short): play what is there.
        print(f"demo: {clip.name} ends early ({e}); playing the first {times[-1]:.0f} s", flush=True)
    if not times:
        raise RecordingError(f"{clip.recording}: no packets")
    return LoadedClip(clip, times, packets)


class VideoClock:
    """The page's playback position, extrapolated between its updates."""

    def __init__(self, mono=time.monotonic) -> None:
        self._mono = mono
        self.clip: str | None = None
        self.playing = False
        self.rate = 1.0
        self._t = 0.0
        self._at = 0.0
        self._last = 0.0  # last value now() returned, to hide small backward jitter

    def update(self, clip: str, t: float, playing: bool, rate: float = 1.0) -> None:
        seek = clip != self.clip or not playing or not self.playing
        self.clip, self.playing, self.rate = clip, playing, rate
        self._t, self._at = t, self._mono()
        if seek:
            self._last = t

    def now(self) -> float:
        t = self._t + (self._mono() - self._at) * self.rate if self.playing else self._t
        if self.playing and self._last - JITTER_S < t < self._last:
            return self._last
        self._last = t
        return t


class DemoSource:
    """Yields the recorded packet for wherever the page's video is, as (recording t, packet)."""

    def __init__(self, folders: list[Path], learner: ShiftPointLearner | None = None,
                 clock: VideoClock | None = None) -> None:
        self.folders = folders
        self.learner = learner
        self.clock = clock or VideoClock()
        self.clips = {c.name: c for c in find_clips(folders)}
        self.loaded: dict[str, LoadedClip] = {}
        self.loading: dict[str, asyncio.Task] = {}
        self.errors: dict[str, str] = {}

    # ------------------------------------------------------------------ page interface

    def rescan(self) -> list[dict]:
        """Clip list for the page; picks up clips copied in while the app runs."""
        for c in find_clips(self.folders):
            if c.name not in self.clips:
                self.clips[c.name] = c
        out = []
        for c in sorted(self.clips.values(), key=lambda c: (c.video is None, c.name.lower())):
            info = c.info()
            lc = self.loaded.get(c.name)
            info["duration_s"] = round(lc.duration, 3) if lc else None
            info["error"] = self.errors.get(c.name)
            out.append(info)
        return out

    def request_load(self, name: str, announce: bool = True) -> None:
        """Start loading a clip in the background unless it is loaded, loading or broken."""
        if name in self.loaded or name in self.loading or name in self.errors or name not in self.clips:
            return
        self.loading[name] = asyncio.create_task(self._load(self.clips[name], announce))

    async def ensure_loaded(self, name: str) -> LoadedClip:
        """Load a clip now (tests, and the first clip at startup). KeyError for an unknown name."""
        if name not in self.clips:
            raise KeyError(name)
        self.request_load(name, announce=False)
        if name in self.loading:
            await asyncio.gather(self.loading[name], return_exceptions=True)
        if name not in self.loaded:
            raise RecordingError(self.errors.get(name, f"{name}: not loaded"))
        return self.loaded[name]

    async def _load(self, clip: Clip, announce: bool) -> None:
        try:
            # Reading and checking the file is the slow part, so it runs in a thread. The learner
            # is only ever used from the event loop, so the learning pass runs here, yielding now
            # and then so the outputs keep ticking during a long recording.
            lc = await asyncio.to_thread(load_clip, clip, None)
            if self.learner is not None:
                for n, p in enumerate(lc.packets):
                    try:
                        self.learner.update(forza_fh6.decode(p))
                    except ValueError:
                        pass
                    if n % 2000 == 1999:
                        await asyncio.sleep(0)
            self.loaded[clip.name] = lc
            if announce:
                print(f"demo: loaded {clip.name} ({lc.duration:.0f} s, {len(lc.times)} packets)", flush=True)
        except (RecordingError, OSError) as e:
            self.errors[clip.name] = str(e)
            print(f"demo: could not load {clip.name}: {e}", flush=True)
        finally:
            self.loading.pop(clip.name, None)

    def set_clock(self, clip: str, t: float, playing: bool, rate: float = 1.0) -> None:
        self.clock.update(clip, t, playing, rate)

    def set_nudge(self, clip: str, nudge_s: float) -> None:
        c = self.clips.get(clip)
        if c is None:
            raise KeyError(clip)
        c.save_nudge(max(-5.0, min(5.0, nudge_s)))

    def recording_time(self, clip: Clip, video_t: float) -> float:
        if clip.video is None:
            return video_t  # the page's own clock runs on recording time
        return video_t - clip.video_offset_s + clip.nudge_s

    # ------------------------------------------------------------------ source interface

    async def packets(self) -> AsyncIterator[tuple[float, bytes]]:
        last_key: tuple[str, int] | None = None
        last_sent = 0.0
        mono = time.monotonic
        while True:
            await asyncio.sleep(POLL_S)
            name = self.clock.clip
            lc = self.loaded.get(name) if name else None
            if lc is None:
                last_key = None
                continue
            t = self.recording_time(lc.clip, self.clock.now())
            i = lc.index_at(t)
            if i is None:
                last_key = None  # nothing recorded here: let the outputs go idle
                continue
            key = (lc.clip.name, i)
            now = mono()
            if key != last_key or now - last_sent >= HOLD_REPEAT_S:
                last_key, last_sent = key, now
                yield t, lc.packets[i]
