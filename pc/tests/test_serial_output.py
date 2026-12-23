import asyncio
import dataclasses
import threading
import time
from types import SimpleNamespace

import pytest
import serial

import forza_fh6
from protocol import frame_line, game_line, hello_line
from serial_output import SerialOutput, find_ports, parse_vid
from telemetry import IDLE, Telemetry

LIVE = Telemetry(speed_mph=123.4, rpm=6850, max_rpm=8500, idle_rpm=900, gear=4, race_on=True,
                 shift_rpm=7450, shift_hint=0)


def run(coro):
    return asyncio.run(coro)


def wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.005)
    raise AssertionError("timed out")


# ---------------------------------------------------------------------- protocol lines


def test_frame_line_matches_protocol_doc_example():
    assert frame_line(LIVE) == "T,1234,6850,8500,4,7450,0,0,0,0,0,0\n"
    down = dataclasses.replace(LIVE, shift_hint=-1, shift_gear=2, steady_hint=-1, steady_gear=2)
    assert frame_line(down) == "T,1234,6850,8500,4,7450,-1,2,-1,2,0,0\n"
    timed_out = dataclasses.replace(LIVE, steady_hint=-1, steady_gear=2)
    assert frame_line(timed_out) == "T,1234,6850,8500,4,7450,0,0,-1,2,0,0\n"
    numbers = dataclasses.replace(LIVE, oled_up_rpm=8250.4, oled_down_rpm=4700.0)
    assert frame_line(numbers) == "T,1234,6850,8500,4,7450,0,0,0,0,8250,4700\n"
    assert hello_line() == "H,1\n"


def test_widest_real_frame_line_fits_the_firmware_buffer():
    t = dataclasses.replace(LIVE, speed_mph=999.9, rpm=99999, max_rpm=99999, gear=-1, shift_rpm=99999, shift_hint=-1,
                            shift_gear=10, steady_hint=-1, steady_gear=10, oled_up_rpm=99999, oled_down_rpm=99999)
    assert len(frame_line(t)) - 1 <= 63  # LineParser::kMaxLine - 1


def test_frame_line_clamps_to_what_the_firmware_accepts():
    bad = dataclasses.replace(LIVE, speed_mph=-3.0, rpm=float("nan"), max_rpm=float("inf"),
                              gear=12, shift_rpm=-1, shift_hint=5, shift_gear=15, steady_hint=5, steady_gear=15,
                              oled_up_rpm=float("nan"), oled_down_rpm=-5.0)
    assert frame_line(bad) == "T,0,0,0,10,0,1,10,1,10,0,0\n"
    assert frame_line(dataclasses.replace(LIVE, gear=-4, shift_hint=-9)).split(",")[4] == "-1"
    assert frame_line(dataclasses.replace(LIVE, gear=-1, shift_hint=-1, shift_gear=-3,
                                          steady_hint=-9, steady_gear=-3)).endswith(",-1,7450,-1,0,-1,0,0,0\n")


def test_frame_line_rounds():
    t = dataclasses.replace(LIVE, speed_mph=99.96, rpm=6849.5, shift_rpm=7450.4)
    assert frame_line(t) == "T,1000,6850,8500,4,7450,0,0,0,0,0,0\n"


# ---------------------------------------------------------------------- port discovery


def _port(device, vid):
    return SimpleNamespace(device=device, vid=vid)


def test_find_ports_by_vid():
    ports = [_port("COM7", 0x2E8A), _port("COM3", 0x1234), _port("COM4", 0x2E8A), _port("COM1", None)]
    assert find_ports(0x2E8A, lambda: ports) == ["COM4", "COM7"]
    assert parse_vid("0x2E8A") == 0x2E8A and parse_vid(11914) == 11914


# ---------------------------------------------------------------------- SerialOutput


class FakeSerial:
    """Stands in for serial.Serial: records writes, can feed replies, can 'unplug'."""

    def __init__(self, name, baud, **kw):
        self.name, self.baud, self.kw = name, baud, kw
        self.written: list[bytes] = []
        self.rx = b""
        self.unplugged = False
        self.closed = False
        self.lock = threading.Lock()

    def write(self, data):
        if self.unplugged:
            raise serial.SerialException("device gone")
        with self.lock:
            self.written.append(bytes(data))
        return len(data)

    @property
    def in_waiting(self):
        if self.unplugged:
            raise serial.SerialException("device gone")
        return len(self.rx)

    def read(self, n):
        with self.lock:
            out, self.rx = self.rx[:n], self.rx[n:]
        return out

    def close(self):
        self.closed = True

    def lines(self):
        with self.lock:
            return b"".join(self.written).decode().splitlines()


class Harness:
    def __init__(self, ports=("COM9",), **kw):
        self.ports = list(ports)
        self.opened: list[FakeSerial] = []
        self.logs: list[str] = []
        self.out = SerialOutput(0x2E8A, 115200, opener=self.open, retry_s=0.02,
                                lister=lambda: [_port(p, 0x2E8A) for p in self.ports],
                                log=self.logs.append, **kw)

    def open(self, name, baud, **kw):
        s = FakeSerial(name, baud, **kw)
        self.opened.append(s)
        return s


def test_connects_by_vid_sends_hello_then_frames():
    h = Harness()

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        for _ in range(3):
            await h.out.send(LIVE)
            await asyncio.sleep(0.03)
        await h.out.stop()

    run(main())
    lines = h.opened[0].lines()
    assert lines[0] == "H,1"
    assert lines[1:] and all(line == "T,1234,6850,8500,4,7450,0,0,0,0,0,0" for line in lines[1:])
    assert h.opened[0].baud == 115200 and h.opened[0].closed
    assert "serial: connected to COM9" in h.logs


def test_no_frames_while_race_is_off():
    h = Harness()

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port)
        for t in (IDLE, dataclasses.replace(LIVE, race_on=False)):
            await h.out.send(t)
            await asyncio.sleep(0.03)
        await h.out.stop()

    run(main())
    assert h.opened[0].lines() == ["H,1"]
    assert h.out.sent == 0


def test_only_the_newest_frame_is_sent_when_behind():
    h = Harness()

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port)
        with h.out._lock:  # hold the mailbox so the writer can't drain it between sends
            for rpm in (1000, 2000, 3000):
                h.out._pending = frame_line(dataclasses.replace(LIVE, rpm=rpm))
        h.out._wake.set()
        wait_for(lambda: h.out.sent == 1)
        await asyncio.sleep(0.05)
        await h.out.stop()

    run(main())
    assert h.opened[0].lines()[1:] == ["T,1234,3000,8500,4,7450,0,0,0,0,0,0"]


def test_waits_for_the_pico_then_reconnects_after_unplug():
    h = Harness(ports=())

    async def main():
        await h.out.start()
        await asyncio.sleep(0.08)  # several retries with no Pico
        assert not h.opened
        h.ports.append("COM5")
        wait_for(lambda: h.out.connected_port == "COM5")
        h.opened[0].unplugged = True
        await h.out.send(LIVE)
        wait_for(lambda: len(h.opened) == 2 and h.out.connected_port == "COM5")
        await h.out.send(LIVE)
        wait_for(lambda: h.out.sent >= 1)
        await h.out.stop()

    run(main())
    assert sum("no Pico found" in s for s in h.logs) == 1  # retries don't spam
    assert any("lost the Pico" in s for s in h.logs)
    assert h.opened[1].lines()[0] == "H,1"  # hello again on reconnect
    assert h.opened[0].closed


def test_explicit_port_skips_discovery():
    h = Harness(ports=())
    h.out.port = "COM12"

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM12")
        await h.out.stop()

    run(main())
    assert h.opened[0].name == "COM12"


@pytest.mark.parametrize("verbose", [False, True])
def test_echoes_pico_lines(verbose):
    h = Harness(verbose=verbose)

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port)
        h.opened[0].rx = b"# sim-gauge fw 0.1\r\n# hello 1 ok\n# debug stuff\nnoise\n# part"
        wait_for(lambda: sum(s.startswith("pico:") for s in h.logs) >= 2)
        await asyncio.sleep(0.08)
        await h.out.stop()

    run(main())
    echoed = [s for s in h.logs if s.startswith("pico:")]
    want = ["pico: # sim-gauge fw 0.1", "pico: # hello 1 ok"] + (["pico: # debug stuff"] if verbose else [])
    assert echoed == want


def test_write_timeout_drops_the_frame_and_keeps_going():
    h = Harness()

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port)
        fake = h.opened[0]
        real_write = fake.write
        fake.write = lambda d: (_ for _ in ()).throw(serial.SerialTimeoutException("stalled"))
        await h.out.send(LIVE)
        wait_for(lambda: h.out.write_timeouts == 1)
        fake.write = real_write
        await h.out.send(LIVE)
        wait_for(lambda: h.out.sent == 1)
        await h.out.stop()

    run(main())
    assert len(h.opened) == 1  # a timeout is not a disconnect
    assert any("write timeout #1" in s for s in h.logs)


def test_bridge_cli_serial_flags():
    from gauge_bridge import parse_args

    ports = {"udp_listen_host": "127.0.0.1", "udp_listen_port": 5610, "web_port": 8765}
    a = parse_args(["--serial", "--serial-port", "COM5", "--verbose"], ports)
    assert a.serial and a.serial_port == "COM5" and a.verbose
    with pytest.raises(SystemExit):
        parse_args(["--serial-port", "COM5"], ports)


def test_bridge_drives_serial_output_from_mock(monkeypatch):
    import fake_codec
    from gauge_bridge import Bridge, Stats, run_with_web
    from sources import MockSource

    fake_codec.install(monkeypatch)
    h = Harness()

    async def main():
        bridge = Bridge(MockSource(120), [h.out], Stats(), rate_hz=60)
        await run_with_web(bridge, None, 0.5, h.out)

    run(main())
    lines = h.opened[0].lines()
    assert lines[0] == "H,1" and len(lines) > 10
    assert all(line.startswith("T,") and len(line.split(",")) == 12 for line in lines[1:])
    assert h.out._thread is None  # stopped after the bridge finished


# ---------------------------------------------------------------------- game line (G)


FORD, AUDI, NONE = "B,8,1,81\n", "B,8,1,ff\n", "B,0,0,\n"


def _logo_for(car_id):
    return {1: FORD, 2: AUDI}.get(car_id, NONE)


def _car(car_id):
    return dataclasses.replace(LIVE, car_id=car_id)


def _logos(lines):
    return [line for line in lines if line.startswith("B,")]


def test_logo_goes_once_per_car_and_before_that_cars_frame():
    h = Harness(logo_for=_logo_for)

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        for car in (1, 1, 1, 2, 2, 7):
            await h.out.send(_car(car))
            await asyncio.sleep(0.03)
        await h.out.stop()

    run(main())
    lines = h.opened[0].lines()
    assert _logos(lines) == [FORD.strip(), AUDI.strip(), NONE.strip()]
    assert lines.index(FORD.strip()) < next(i for i, x in enumerate(lines) if x.startswith("T,"))


def test_no_logo_while_the_race_is_off():
    h = Harness(logo_for=_logo_for)

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        await h.out.send(dataclasses.replace(LIVE, car_id=1, race_on=False))
        await asyncio.sleep(0.05)
        await h.out.stop()

    run(main())
    assert _logos(h.opened[0].lines()) == []


def test_logo_is_sent_again_after_a_reconnect():
    h = Harness(logo_for=_logo_for)

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        await h.out.send(_car(1))
        wait_for(lambda: FORD.strip() in h.opened[0].lines())
        h.opened[0].unplugged = True
        wait_for(lambda: len(h.opened) == 2 and h.out.connected_port == "COM9")
        wait_for(lambda: FORD.strip() in h.opened[1].lines())  # same car, no new send() needed
        await h.out.stop()

    run(main())
    assert h.opened[1].lines()[0] == "H,1"


def test_a_logo_is_not_dropped_with_late_frames():
    h = Harness(logo_for=_logo_for)

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        for _ in range(50):  # no pause, so only the last frame survives
            await h.out.send(_car(1))
        await asyncio.sleep(0.05)
        await h.out.stop()

    run(main())
    assert _logos(h.opened[0].lines()) == [FORD.strip()]


def test_a_logo_retries_after_a_write_timeout_and_starts_on_a_clean_line():
    h = Harness(logo_for=_logo_for)
    timeouts = []

    def open_with_stall(name, baud, **kw):
        s = FakeSerial(name, baud, **kw)
        real = s.write

        def write(data):
            if b"B," in data and not timeouts:
                timeouts.append(data)
                real(data[:3])  # half a line reached the wire
                raise serial.SerialTimeoutException("stalled")
            return real(data)

        s.write = write
        h.opened.append(s)
        return s

    h.out._open = open_with_stall

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        await h.out.send(_car(1))
        await asyncio.sleep(0.05)
        await h.out.stop()

    run(main())
    assert timeouts
    assert FORD.strip() in h.opened[0].lines()  # whole, on its own line, after the torn piece


def test_game_line_and_its_rules():
    assert game_line(*forza_fh6.GAME) == "G,fh6,Forza Horizon 6\n"
    assert game_line("ac_evo", "Assetto Corsa EVO") == "G,ac_evo,Assetto Corsa EVO\n"
    for gid, name in [("", "x"), ("FH6", "x"), ("abcdefghi", "x"), ("fh6", ""), ("fh6", "a,b"),
                      ("fh6", "x" * 21), ("fh6", "café"), ("fè6", "x")]:
        with pytest.raises(ValueError):
            game_line(gid, name)


def test_hello_then_game_on_every_connect():
    h = Harness(game=forza_fh6.GAME)

    async def main():
        await h.out.start()
        wait_for(lambda: h.out.connected_port == "COM9")
        await h.out.send(LIVE)
        await asyncio.sleep(0.03)
        await h.out.stop()

    run(main())
    lines = h.opened[0].lines()
    assert lines[:2] == ["H,1", "G,fh6,Forza Horizon 6"]
    assert lines[2:] and all(line.startswith("T,") for line in lines[2:])
