"""Trivial stand-in for forza_fh6's codec, so source/bridge tests don't depend on the real parser."""

from __future__ import annotations

import struct

import forza_fh6
from telemetry import Telemetry

_FMT = struct.Struct("<ffffi?")
SIZE = 64


def encode(t: Telemetry) -> bytes:
    return _FMT.pack(t.speed_mph, t.rpm, t.max_rpm, t.idle_rpm, t.gear, t.race_on).ljust(SIZE, b"\0")


def decode(packet: bytes) -> Telemetry:
    if len(packet) != SIZE:
        raise ValueError(f"bad length {len(packet)}")
    s, r, m, i, g, on = _FMT.unpack_from(packet)
    return Telemetry(speed_mph=s, rpm=r, max_rpm=m, idle_rpm=i, gear=g, race_on=on)


def install(monkeypatch) -> None:
    monkeypatch.setattr(forza_fh6, "PACKET_SIZE", SIZE)
    monkeypatch.setattr(forza_fh6, "encode", encode)
    monkeypatch.setattr(forza_fh6, "decode", decode)
