import asyncio
import socket
import time

import pytest

import fake_codec
from recording import RecordingWriter
from sources import MockSource, ReplaySource, SourceError, UdpSource


async def take(source, n, timeout=3.0):
    out = []

    async def go():
        async for item in source.packets():
            out.append(item)
            if len(out) >= n:
                break

    await asyncio.wait_for(go(), timeout)
    return out


def test_replay_pacing(tmp_path):
    path = tmp_path / "r.fh6rec"
    with RecordingWriter(path) as w:
        for i in range(21):
            w.write(i * 0.1, bytes([i]))  # 2.0 s of recording
    start = time.monotonic()
    got = asyncio.run(take(ReplaySource(path, speed=10.0), 21))
    elapsed = time.monotonic() - start
    assert [p for _, p in got] == [bytes([i]) for i in range(21)]
    assert 0.15 <= elapsed <= 0.6  # 2.0 s / 10x = 0.2 s


def test_replay_loop_keeps_time_increasing(tmp_path):
    path = tmp_path / "r.fh6rec"
    with RecordingWriter(path) as w:
        for i in range(3):
            w.write(i * 0.01, bytes([i]))
    got = asyncio.run(take(ReplaySource(path, speed=10.0, loop=True), 7))
    ts = [t for t, _ in got]
    assert [p[0] for _, p in got] == [0, 1, 2, 0, 1, 2, 0]
    assert all(b > a for a, b in zip(ts, ts[1:]))


def test_replay_missing_file(tmp_path):
    with pytest.raises(SourceError):
        ReplaySource(tmp_path / "nope.fh6rec")


def test_udp_receives_datagram():
    async def go():
        src = UdpSource("127.0.0.1", 0)
        await src.start()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"hello", ("127.0.0.1", src.port))
        return await take(src, 1)

    [(ts, data)] = asyncio.run(go())
    assert data == b"hello"


def test_udp_port_in_use_is_friendly():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

        async def go():
            await UdpSource("127.0.0.1", port).start()

        with pytest.raises(SourceError, match="another telemetry app"):
            asyncio.run(go())


def test_mock_yields_decodable_packets(monkeypatch):
    fake_codec.install(monkeypatch)
    got = asyncio.run(take(MockSource(rate_hz=200), 20))
    assert len(got) == 20
    ts = [t for t, _ in got]
    assert ts[1] - ts[0] == pytest.approx(1 / 200)
    first = fake_codec.decode(got[0][1])
    assert first.gear == 0 and first.rpm == 900 and first.race_on
