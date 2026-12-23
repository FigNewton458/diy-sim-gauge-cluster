"""Serial protocol PC -> Pico, v1 (docs/protocol.md). Game-agnostic: formats lines from Telemetry.

    H,<version>
    G,<game id>,<game name>
    T,<speed_mph_x10>,<rpm>,<max_rpm>,<gear>,<shift_rpm>,<shift_hint>,<shift_gear>,<steady_hint>,<steady_gear>,<up_rpm>,<down_rpm>
    B,<width>,<height>,<hex>       the car's logo; B,0,0, for none

The PC always sends all eleven T fields. Values are rounded and clamped to what the
firmware parser accepts (non-negative ints; gear -1..10; hints -1..1; target gears 0..10), so a bad
reading can't produce a line the Pico would reject.
"""

from __future__ import annotations

import math

from telemetry import GEAR_MAX, GEAR_REVERSE, Telemetry

PROTOCOL_VERSION = 1
MAX_LOGO_PX = 44  # the OLED's logo zone
NO_LOGO_LINE = "B,0,0,\n"
_INT32_MAX = 2**31 - 1


def _uint(x: float) -> int:
    """Rounded, >= 0, fits the firmware's int32; NaN/inf -> 0."""
    if not math.isfinite(x) or x <= 0:
        return 0
    return min(int(round(x)), _INT32_MAX)


def hello_line(version: int = PROTOCOL_VERSION) -> str:
    return f"H,{version}\n"


def game_line(game_id: str, name: str) -> str:
    """The game the PC is reading; the Pico saves it and shows it at boot (docs/gauge_model.md 5d).
    id: 1-8 of [a-z0-9_]; name: 1-20 printable ASCII characters, no comma (the firmware's rules)."""
    if not (1 <= len(game_id) <= 8 and all(c.islower() or c.isdigit() or c == "_" for c in game_id)
            and game_id.isascii()):
        raise ValueError(f"bad game id {game_id!r}")
    if not (1 <= len(name) <= 20 and all(" " <= c <= "~" and c != "," for c in name)):
        raise ValueError(f"bad game name {name!r}")
    return f"G,{game_id},{name}\n"


def logo_bytes(rows: list[str]) -> bytes:
    """Rows of '0'/'1' packed MSB-left, each row padded to whole bytes (U8g2 drawBitmap's order)."""
    out = bytearray()
    for row in rows:
        padded = row + "0" * (-len(row) % 8)
        out += bytes(int(padded[i:i + 8], 2) for i in range(0, len(padded), 8))
    return bytes(out)


def logo_line(width: int, height: int, data: bytes) -> str:
    """The bitmap as the firmware accepts it: 1..MAX_LOGO_PX each way and the exact byte count."""
    if not (1 <= width <= MAX_LOGO_PX and 1 <= height <= MAX_LOGO_PX):
        raise ValueError(f"bad logo size {width} x {height}")
    if len(data) != (width + 7) // 8 * height:
        raise ValueError(f"expected {(width + 7) // 8 * height} logo bytes, got {len(data)}")
    return f"B,{width},{height},{data.hex()}\n"


def frame_line(t: Telemetry) -> str:
    gear = max(GEAR_REVERSE, min(GEAR_MAX, int(t.gear)))
    hint = max(-1, min(1, int(t.shift_hint)))
    target = max(0, min(GEAR_MAX, int(t.shift_gear)))
    steady = max(-1, min(1, int(t.steady_hint)))
    steady_target = max(0, min(GEAR_MAX, int(t.steady_gear)))
    return (f"T,{_uint(t.speed_mph * 10)},{_uint(t.rpm)},{_uint(t.max_rpm)},{gear},"
            f"{_uint(t.shift_rpm)},{hint},{target},{steady},{steady_target},"
            f"{_uint(t.oled_up_rpm)},{_uint(t.oled_down_rpm)}\n")
