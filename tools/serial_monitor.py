"""Serial monitor for the Pico: shows what it prints, sends what you type.

    .venv\\Scripts\\python tools\\serial_monitor.py            find the Pico by USB VID
    .venv\\Scripts\\python tools\\serial_monitor.py --port COM5
    .venv\\Scripts\\python tools\\serial_monitor.py --list     list serial ports

Type a line and press Enter to send it, e.g.:
    H,1                     hello (the Pico answers "# hello 1 ok")
    T,1234,6850,8500,4      123.4 mph, 6850 rpm, max 8500, 4th gear
    T,0,0,0,0               needles to zero

The Pico goes to NO SIGNAL after 1 s without a T line, so by default the last T line
you typed is re-sent every 100 ms (--no-hold turns that off). Type "stop" to stop
repeating it, "quit" (or Ctrl+C) to exit. Other lines (e.g. the M2 bring-up commands)
are sent once, as typed.

Only one program can have the port open: close this before run.bat --serial.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

import serial
from serial.tools import list_ports

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "pc"))

from serial_output import find_ports, parse_vid  # noqa: E402

HOLD_PERIOD_S = 0.1


def _reader(ser: serial.Serial, stop: threading.Event) -> None:
    buf = b""
    while not stop.is_set():
        try:
            data = ser.read(ser.in_waiting or 1)
        except (serial.SerialException, OSError) as e:
            print(f"\n[port closed: {e}]", flush=True)
            stop.set()
            return
        buf += data
        *lines, buf = buf.split(b"\n")
        for raw in lines:
            print("< " + raw.decode("ascii", "replace").rstrip("\r"), flush=True)


def _holder(ser: serial.Serial, stop: threading.Event, held: list[bytes | None], lock: threading.Lock) -> None:
    while not stop.wait(HOLD_PERIOD_S):
        with lock:
            line = held[0]
        if line is not None:
            try:
                ser.write(line)
            except (serial.SerialException, OSError):
                stop.set()


def main(argv: list[str] | None = None) -> int:
    cfg = json.loads((REPO_ROOT / "config" / "gauge.json").read_text(encoding="utf-8"))["serial"]
    p = argparse.ArgumentParser(description="Serial monitor for the gauge Pico.")
    p.add_argument("--port", help="serial port (default: the first with the Pico's USB VID)")
    p.add_argument("--baud", type=int, default=int(cfg["baud"]))
    p.add_argument("--list", action="store_true", help="list serial ports and exit")
    p.add_argument("--no-hold", action="store_true", help="don't re-send the last T line")
    args = p.parse_args(argv)
    vid = parse_vid(cfg["usb_vid"])

    if args.list:
        ports = list_ports.comports()
        for info in sorted(ports, key=lambda i: i.device):
            mark = "  <- Pico" if info.vid == vid else ""
            ids = f"VID 0x{info.vid:04X} PID 0x{info.pid:04X}" if info.vid is not None else "no USB IDs"
            print(f"{info.device:8} {ids}  {info.description}{mark}")
        if not ports:
            print("No serial ports found.")
        return 0

    port = args.port
    if not port:
        found = find_ports(vid)
        if not found:
            print(f"No Pico found (USB VID 0x{vid:04X}). Is it plugged in with a data cable, and "
                  f"flashed? Try --list.", file=sys.stderr)
            return 2
        port = found[0]
        if len(found) > 1:
            print(f"Several Picos ({', '.join(found)}); using {port}. Pick one with --port.")
    try:
        ser = serial.Serial(port, args.baud, timeout=0.1, write_timeout=1.0)
    except serial.SerialException as e:
        print(f"Can't open {port}: {e}\nIs run.bat --serial or another monitor using it?", file=sys.stderr)
        return 2

    print(f"Connected to {port}. Type a line and Enter to send; 'stop' ends the T repeat; 'quit' exits.")
    stop, lock = threading.Event(), threading.Lock()
    held: list[bytes | None] = [None]
    threads = [threading.Thread(target=_reader, args=(ser, stop), daemon=True)]
    if not args.no_hold:
        threads.append(threading.Thread(target=_holder, args=(ser, stop, held, lock), daemon=True))
    for t in threads:
        t.start()
    try:
        while not stop.is_set():
            try:
                text = input().strip()
            except EOFError:
                break
            if text.lower() in ("quit", "exit"):
                break
            if text.lower() == "stop":
                with lock:
                    held[0] = None
                print("[repeat stopped; the Pico shows NO SIGNAL after 1 s]")
                continue
            if not text:
                continue
            line = (text + "\n").encode("ascii", "replace")
            hold = text.startswith("T,") and not args.no_hold
            if hold:
                with lock:
                    held[0] = line
            try:
                ser.write(line)
            except (serial.SerialException, OSError) as e:
                print(f"[write failed: {e}]")
                break
            if hold:
                print("[repeating every 100 ms; 'stop' to end]")
    except KeyboardInterrupt:
        pass
    stop.set()
    for t in threads:
        t.join(timeout=1.0)
    ser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
