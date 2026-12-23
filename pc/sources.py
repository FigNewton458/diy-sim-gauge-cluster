"""Telemetry sources. Each yields (timestamp_s, raw FH6 packet) from `packets()`.

Timestamps are seconds on a source-defined monotonic clock: wall-clock monotonic
for UDP, recorded time for replay, simulated drive time for mock. Only differences
matter. Every source yields raw packets, so the FH6 parser is always exercised.
"""

from __future__ import annotations

import asyncio
import errno
import time
from pathlib import Path
from typing import AsyncIterator

import forza_fh6
from drive_profile import profile_at
from recording import read_recording


class SourceError(RuntimeError):
    """A source could not start (e.g. port in use, missing file)."""


class UdpSource:
    """Listens for FH6 Data Out packets on host:port."""

    def __init__(self, host: str, port: int, queue_size: int = 8) -> None:
        self.host, self.port = host, port
        self._queue: asyncio.Queue[tuple[float, bytes]] = asyncio.Queue(queue_size)
        self._transport: asyncio.DatagramTransport | None = None

    async def start(self) -> None:
        """Bind the socket. Called by packets(); call it early to fail fast or learn the port."""
        if self._transport:
            return
        loop = asyncio.get_running_loop()
        queue = self._queue

        class _Proto(asyncio.DatagramProtocol):
            def datagram_received(self, data: bytes, addr: object) -> None:
                if queue.full():  # consumer stalled: drop the oldest, keep the newest
                    queue.get_nowait()
                queue.put_nowait((time.monotonic(), data))

        try:
            self._transport, _ = await loop.create_datagram_endpoint(
                _Proto, local_addr=(self.host, self.port)
            )
        except OSError as e:
            if e.errno == errno.EADDRINUSE or getattr(e, "winerror", None) == 10048:
                raise SourceError(
                    f"UDP port {self.port} on {self.host} is already in use; another telemetry "
                    f"app may be listening on this port. Close it or use --port with a different "
                    f"port (and set the same port in FH6)."
                ) from e
            raise SourceError(f"could not listen on UDP {self.host}:{self.port}: {e}") from e
        self.port = self._transport.get_extra_info("sockname")[1]

    def close(self) -> None:
        if self._transport:
            self._transport.close()
            self._transport = None

    async def packets(self) -> AsyncIterator[tuple[float, bytes]]:
        await self.start()
        try:
            while True:
                yield await self._queue.get()
        finally:
            self.close()


class ReplaySource:
    """Replays a .fh6rec recording at real time x speed, optionally looping."""

    def __init__(self, path: str | Path, speed: float = 1.0, loop: bool = False) -> None:
        if speed <= 0:
            raise ValueError("replay speed must be > 0")
        self.path, self.speed, self.loop = Path(path), speed, loop
        if not self.path.is_file():
            raise SourceError(f"recording not found: {self.path}")

    async def packets(self) -> AsyncIterator[tuple[float, bytes]]:
        clock = asyncio.get_running_loop().time
        start = clock()
        offset = 0.0  # added to recorded t on each pass so time keeps increasing
        t0: float | None = None
        while True:
            last_t = None
            prev_t = None
            frame = 1.0 / 60.0
            for t, packet in read_recording(self.path):
                if t0 is None:
                    t0 = t
                if prev_t is not None and t > prev_t:
                    frame = t - prev_t
                prev_t = t
                rt = t + offset
                delay = start + (rt - t0) / self.speed - clock()
                await asyncio.sleep(max(0.0, delay))  # sleep(0) still yields to other tasks
                last_t = rt
                yield rt, packet
            if not self.loop or last_t is None:
                return
            offset = last_t + frame - (t0 or 0.0)


class MockSource:
    """Synthetic drive (drive_profile) encoded as real FH6 packets at rate_hz."""

    def __init__(self, rate_hz: float = 120.0) -> None:
        if rate_hz <= 0:
            raise ValueError("rate_hz must be > 0")
        self.rate_hz = rate_hz

    async def packets(self) -> AsyncIterator[tuple[float, bytes]]:
        clock = asyncio.get_running_loop().time
        start = clock()
        n = 0
        while True:
            t = n / self.rate_hz
            delay = start + t - clock()
            await asyncio.sleep(max(0.0, delay))
            yield t, forza_fh6.encode(profile_at(t))
            n += 1
