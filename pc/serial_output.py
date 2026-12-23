"""Serial output: sends the protocol (pc/protocol.py) to the Pico over USB CDC.

The port is found by USB vendor ID (serial.usb_vid in config/gauge.json, 0x2E8A =
Raspberry Pi), not a hard-coded COM number; --serial-port overrides it.

The bridge calls `send(t)` at its tick rate (~60 Hz). send() never touches the port:
it drops the newest line into a one-slot mailbox, and a writer thread sends it, so
a stalled or unplugged Pico can't block the asyncio loop. Frames it fell behind on
are skipped, not queued.

- Hello (`H,1`), then the game (`G,fh6,Forza Horizon 6`), on every (re)connect. The
  Pico saves the game in flash (only when it changes) and shows it at boot.
- The car's logo (`B` line) when the car changes and after every (re)connect, because the
  Pico forgets it on reboot. Unlike T frames it is never skipped: only a newer logo replaces it.
- No T frames while race_on is false (paused, menus, stale input): the Pico then goes
  to NO SIGNAL after its 1 s timeout (docs/protocol.md).
- Unplugged or not there yet: retries every RETRY_S, printing only when the state changes.
- `#` lines from the Pico are echoed: the version banner and hello reply always,
  everything with verbose=True. Other bytes are ignored.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable

import serial
from serial.tools import list_ports

from protocol import frame_line, game_line, hello_line
from telemetry import Telemetry

RETRY_S = 1.0
WRITE_TIMEOUT_S = 0.5
_WAIT_S = 0.05  # writer wakes at least this often to read the Pico's replies
_ALWAYS_ECHO = ("# sim-gauge fw", "# hello", "# game", "# logo")


def parse_vid(v: Any) -> int:
    return int(v, 16) if isinstance(v, str) else int(v)


def find_ports(vid: int, lister: Callable[[], list] = list_ports.comports) -> list[str]:
    """COM ports whose USB vendor ID is `vid`, sorted by name."""
    return sorted(p.device for p in lister() if getattr(p, "vid", None) == vid)


class SerialOutput:
    """Bridge output to the Pico. Call start() before the bridge runs and stop() after."""

    def __init__(self, vid: int = 0x2E8A, baud: int = 115200, port: str | None = None, *,
                 verbose: bool = False, retry_s: float = RETRY_S,
                 opener: Callable[..., Any] = serial.Serial,
                 lister: Callable[[], list] = list_ports.comports,
                 log: Callable[[str], None] | None = None,
                 game: tuple[str, str] | None = None,
                 logo_for: Callable[[int], str] | None = None) -> None:
        self.vid, self.baud, self.port = vid, baud, port
        self._greeting = hello_line() + (game_line(*game) if game else "")
        self._logo_for = logo_for
        self._logo: str | None = None  # the current car's B line; guarded by _lock
        self._logo_due = False
        self.verbose, self.retry_s = verbose, retry_s
        self._open, self._list = opener, lister
        self._log = log or (lambda s: print(s, flush=True))
        self._pending: str | None = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._rx = b""
        self._status = ""  # last printed connection state, so retries don't spam
        self.connected_port: str | None = None
        self.sent = 0
        self.write_timeouts = 0

    # ------------------------------------------------------------------ output interface

    async def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="serial-out", daemon=True)
        self._thread.start()

    async def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None

    async def send(self, t: Telemetry) -> None:
        if not t.race_on:
            return
        logo = self._logo_for(t.car_id) if self._logo_for else None
        with self._lock:
            self._pending = frame_line(t)
            if logo is not None and logo != self._logo:
                self._logo, self._logo_due = logo, True
        self._wake.set()

    # ------------------------------------------------------------------ writer thread

    def _status_change(self, status: str, msg: str) -> None:
        if status != self._status:
            self._status = status
            self._log(msg)

    def _connect(self) -> Any | None:
        if self.port:
            name = self.port
        else:
            found = find_ports(self.vid, self._list)
            if not found:
                self._status_change("none", f"serial: no Pico found (USB VID 0x{self.vid:04X}); "
                                            f"plug it in, retrying every {self.retry_s:g} s")
                return None
            name = found[0]
            if len(found) > 1:
                self._status_change(f"many:{name}", f"serial: several Picos ({', '.join(found)}); using "
                                                    f"{name}. Pick one with --serial-port.")
        try:
            ser = self._open(name, self.baud, timeout=0, write_timeout=WRITE_TIMEOUT_S)
        except (serial.SerialException, OSError, ValueError) as e:
            self._status_change(f"err:{name}", f"serial: can't open {name}: {e} "
                                               f"(is a serial monitor holding it?); retrying")
            return None
        try:
            ser.write(self._greeting.encode("ascii"))
        except (serial.SerialException, OSError) as e:
            self._status_change(f"err:{name}", f"serial: {name} opened but hello failed: {e}; retrying")
            self._close(ser)
            return None
        self.connected_port = name
        self._rx = b""
        self._status_change(f"ok:{name}", f"serial: connected to {name}")
        return ser

    @staticmethod
    def _close(ser: Any) -> None:
        try:
            ser.close()
        except (serial.SerialException, OSError):
            pass

    def _read_replies(self, ser: Any) -> None:
        n = ser.in_waiting
        if not n:
            return
        self._rx += ser.read(n)
        *lines, self._rx = self._rx.split(b"\n")
        if len(self._rx) > 4096:  # no newline in sight: not our firmware talking
            self._rx = b""
        for raw in lines:
            line = raw.decode("ascii", "replace").rstrip("\r")
            if line.startswith("#") and (self.verbose or line.startswith(_ALWAYS_ECHO)):
                self._log(f"pico: {line}")

    def _write_logo(self, ser: Any, logo: str) -> bool:
        """True once written. On a timeout it stays due, unless a newer logo has replaced it.
        The leading newline ends anything a timed-out write left on the wire; blank lines are ignored."""
        try:
            ser.write(("\n" + logo).encode("ascii"))
        except serial.SerialTimeoutException:
            self._note_timeout()
            with self._lock:
                self._logo_due = True
            return False
        return True

    def _note_timeout(self) -> None:
        self.write_timeouts += 1
        if self.write_timeouts == 1 or self.write_timeouts % 600 == 0:
            self._log(f"serial: write timeout #{self.write_timeouts} (Pico not reading?)")

    def _run(self) -> None:
        ser = None
        while not self._stop.is_set():
            if ser is None:
                ser = self._connect()
                if ser is None:
                    self._stop.wait(self.retry_s)
                    continue
                with self._lock:
                    self._pending = None  # don't send a frame that waited through a reconnect
                    self._logo_due = self._logo is not None  # the Pico may have rebooted
            self._wake.wait(_WAIT_S)
            self._wake.clear()
            with self._lock:
                line, self._pending = self._pending, None
                logo = self._logo if self._logo_due else None
                self._logo_due = False
            try:
                if logo is not None and not self._write_logo(ser, logo):
                    line = None
                if line is not None:
                    try:
                        ser.write(line.encode("ascii"))
                        self.sent += 1
                    except serial.SerialTimeoutException:
                        self._note_timeout()  # Pico not reading; drop the frame, try the next
                self._read_replies(ser)
            except (serial.SerialException, OSError) as e:
                self._close(ser)
                ser, self.connected_port = None, None
                self._status_change("lost", f"serial: lost the Pico ({e}); reconnecting")
        if ser is not None:
            self._close(ser)
