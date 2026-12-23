"""Tests for the FH6 Data Out parser. Expected offsets come from docs/fh6_packet.md."""

from __future__ import annotations

import struct

import pytest

import forza_fh6
from forza_fh6 import PACKET_SIZE, decode, denormalize_gear, encode, field_offset, normalize_gear
from telemetry import GEAR_REVERSE, Telemetry

DOCUMENTED_SIZE = 324

# Offsets derived by hand from the official field list (see docs/fh6_packet.md).
DOCUMENTED_OFFSETS = {
    "IsRaceOn": 0,
    "TimestampMS": 4,
    "EngineMaxRpm": 8,
    "EngineIdleRpm": 12,
    "CurrentEngineRpm": 16,
    "NumCylinders": 228,
    "CarGroup": 232,
    "SmashableVelDiff": 236,
    "SmashableMass": 240,
    "PositionX": 244,  # 232 in Forza Motorsport; +12 for the FH6-only fields
    "Speed": 256,
    "CurrentRaceTime": 308,
    "LapNumber": 312,
    "Gear": 319,
    "NormalizedAIBrakeDifference": 322,
}


def test_packet_size_matches_doc_and_struct():
    assert PACKET_SIZE == DOCUMENTED_SIZE
    assert forza_fh6._STRUCT.size == DOCUMENTED_SIZE
    assert len(encode(Telemetry(0, 0, 0, 0, 0, False))) == DOCUMENTED_SIZE


@pytest.mark.parametrize("name,offset", DOCUMENTED_OFFSETS.items())
def test_documented_offsets(name, offset):
    assert field_offset(name) == offset


def test_unknown_field_offset_raises():
    with pytest.raises(KeyError):
        field_offset("TireWearFrontLeft")  # in FM, not in FH6


@pytest.mark.parametrize(
    "t",
    [
        Telemetry(speed_mph=0.0, rpm=800.0, max_rpm=7500.0, idle_rpm=800.0, gear=0, race_on=True),
        Telemetry(speed_mph=5.5, rpm=2500.0, max_rpm=7500.0, idle_rpm=800.0, gear=-1, race_on=True),
        Telemetry(speed_mph=30.0, rpm=6000.0, max_rpm=8500.0, idle_rpm=900.0, gear=1, race_on=True),
        Telemetry(speed_mph=123.4, rpm=6850.0, max_rpm=8500.0, idle_rpm=1000.0, gear=4, race_on=True),
        Telemetry(speed_mph=250.0, rpm=9900.0, max_rpm=10000.0, idle_rpm=1100.0, gear=10, race_on=True),
        Telemetry(speed_mph=0.0, rpm=0.0, max_rpm=0.0, idle_rpm=0.0, gear=0, race_on=False),
    ],
)
def test_round_trip(t):
    d = decode(encode(t))
    assert d.speed_mph == pytest.approx(t.speed_mph, abs=1e-3)
    assert d.rpm == pytest.approx(t.rpm, abs=1e-3)
    assert d.max_rpm == pytest.approx(t.max_rpm, abs=1e-3)
    assert d.idle_rpm == pytest.approx(t.idle_rpm, abs=1e-3)
    assert d.gear == t.gear
    assert d.race_on == t.race_on


@pytest.mark.parametrize("length", [0, 232, 311, 323, 325, 331])
def test_wrong_length_raises(length):
    with pytest.raises(ValueError, match=rf"{DOCUMENTED_SIZE}.*{length}"):
        decode(bytes(length))


def _raw_packet(**fields) -> bytes:
    """Build a packet by writing values at hard-coded documented offsets (not via encode)."""
    buf = bytearray(DOCUMENTED_SIZE)
    layout = {
        "IsRaceOn": ("<i", 0),
        "EngineMaxRpm": ("<f", 8),
        "EngineIdleRpm": ("<f", 12),
        "CurrentEngineRpm": ("<f", 16),
        "PositionX": ("<f", 244),
        "Speed": ("<f", 256),
        "Gear": ("<B", 319),
    }
    for name, value in fields.items():
        fmt, off = layout[name]
        struct.pack_into(fmt, buf, off, value)
    return bytes(buf)


def test_decode_raw_bytes_at_documented_offsets():
    pkt = _raw_packet(
        IsRaceOn=1,
        EngineMaxRpm=8500.0,
        EngineIdleRpm=900.0,
        CurrentEngineRpm=6850.0,
        PositionX=-1234.5,  # must not leak into Speed
        Speed=50.0,  # m/s
        Gear=4,
    )
    t = decode(pkt)
    assert t.race_on is True
    assert t.max_rpm == 8500.0
    assert t.idle_rpm == 900.0
    assert t.rpm == 6850.0
    assert t.speed_mph == pytest.approx(50.0 * 2.2369362920544)
    assert t.gear == 4


def test_encode_writes_documented_offsets():
    pkt = encode(Telemetry(speed_mph=100.0, rpm=7000.0, max_rpm=8000.0, idle_rpm=850.0, gear=3, race_on=True))
    assert struct.unpack_from("<i", pkt, 0)[0] == 1
    assert struct.unpack_from("<f", pkt, 16)[0] == 7000.0
    assert struct.unpack_from("<f", pkt, 256)[0] == pytest.approx(100.0 / 2.2369362920544)
    assert pkt[319] == 3


def test_decode_clamps_bad_values():
    pkt = _raw_packet(IsRaceOn=1, CurrentEngineRpm=float("nan"), Speed=-3.0, EngineMaxRpm=float("inf"), Gear=200)
    t = decode(pkt)
    assert t.rpm == 0.0
    assert t.speed_mph == 0.0
    assert t.max_rpm == 0.0
    assert t.gear == 0  # unknown raw gear -> N


def test_gear_mapping():
    # UNVERIFIED raw encoding; this test pins the current assumption.
    assert normalize_gear(0) == -1
    assert normalize_gear(11) == 0
    for g in range(1, 11):
        assert normalize_gear(g) == g
        assert denormalize_gear(g) == g
    assert denormalize_gear(-1) == 0
    assert denormalize_gear(0) == 11
    for g in range(-1, 11):
        assert normalize_gear(denormalize_gear(g)) == g


def test_raw_fields_reports_undecoded_gear_byte():
    packet = forza_fh6.encode(Telemetry(50.0, 4000.0, 8000.0, 900.0, GEAR_REVERSE, True))
    assert forza_fh6.raw_fields(packet, ("Gear",)) == {"Gear": 0}
    with pytest.raises(ValueError):
        forza_fh6.raw_fields(packet[:-1], ("Gear",))
