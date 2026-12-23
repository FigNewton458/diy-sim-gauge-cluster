import asyncio

import fake_codec
from gauge_bridge import Bridge, Stats, format_line
from recording import read_recording
from sources import MockSource
from telemetry import Telemetry


class Capture:
    def __init__(self):
        self.got: list[Telemetry] = []

    async def send(self, t):
        self.got.append(t)


def test_bridge_ticks_outputs_and_records(monkeypatch, tmp_path):
    fake_codec.install(monkeypatch)
    cap, rec = Capture(), tmp_path / "out.fh6rec"
    bridge = Bridge(MockSource(120), [cap], Stats(), rate_hz=60, record=rec)
    asyncio.run(bridge.run(duration=0.4))
    assert bridge.stats.packets > 20 and bridge.stats.decode_errors == 0
    assert 10 <= len(cap.got) <= 40  # ~60 Hz for 0.4 s
    assert cap.got[0].rpm == 900
    records = list(read_recording(rec))
    assert len(records) == bridge.recorded == bridge.stats.packets
    assert records[0][0] == 0.0


def test_bridge_counts_decode_errors(monkeypatch):
    fake_codec.install(monkeypatch)

    class Junk:
        async def packets(self):
            for i in range(5):
                yield float(i), b"short"

    bridge = Bridge(Junk(), [], Stats(), rate_hz=60)
    asyncio.run(bridge.run(duration=1.0))
    assert bridge.stats.packets == 5 and bridge.stats.decode_errors == 5


def test_format_line():
    t = Telemetry(speed_mph=123.4, rpm=6850, max_rpm=8500, idle_rpm=900, gear=4, race_on=True)
    line = format_line(12.34, t, 127)
    assert "123.4 mph" in line and "6850 rpm" in line and "gear  4" in line and "127 pkt/s" in line


def test_hint_task_does_not_stop_a_live_bridge(monkeypatch):
    # Regression: the hint task used to return once packets arrived, which ended run() early.
    import gauge_bridge

    fake_codec.install(monkeypatch)
    monkeypatch.setattr(gauge_bridge, "NO_PACKET_HINT_S", 0.01)
    bridge = Bridge(MockSource(120), [], Stats(), rate_hz=60, hint="hint")
    asyncio.run(bridge.run(duration=0.5))
    assert bridge.stats.elapsed() >= 0.45
    assert bridge.stats.packets > 40


def test_record_refuses_to_overwrite(tmp_path, capsys):
    import pytest
    from gauge_bridge import parse_args

    existing = tmp_path / "drive.fh6rec"
    existing.write_bytes(b"x")
    ports = {"udp_listen_host": "127.0.0.1", "udp_listen_port": 5610}
    with pytest.raises(SystemExit):
        parse_args(["--record", str(existing)], ports)
    assert parse_args(["--record", str(existing), "--overwrite"], ports).overwrite
    with pytest.raises(SystemExit):
        parse_args(["--raw"], ports)
