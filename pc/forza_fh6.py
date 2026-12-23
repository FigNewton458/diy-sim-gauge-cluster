"""Forza Horizon 6 "Data Out" UDP packet parser (game-specific).

Field order and types come from the official FH6 Data Out documentation; see
docs/fh6_packet.md for the full offset table, sources, and open questions.
Offsets are computed from the field table below, never hand-typed.
"""

from __future__ import annotations

import math
import struct

from telemetry import GEAR_MAX, GEAR_NEUTRAL, GEAR_REVERSE, Telemetry

MPS_TO_MPH = 2.2369362920544

# (id, display name) the PC announces to the Pico (protocol G line); shown at its boot.
GAME = ("fh6", "Forza Horizon 6")

# (name, struct code) in packet order. Codes: i=S32, I=U32, f=F32, H=U16, B=U8, b=S8.
_CORNERS = ("FrontLeft", "FrontRight", "RearLeft", "RearRight")


def _per_corner(prefix: str, code: str) -> list[tuple[str, str]]:
    return [(prefix + c, code) for c in _CORNERS]


FIELDS: list[tuple[str, str]] = [
    ("IsRaceOn", "i"),
    ("TimestampMS", "I"),
    ("EngineMaxRpm", "f"),
    ("EngineIdleRpm", "f"),
    ("CurrentEngineRpm", "f"),
    ("AccelerationX", "f"), ("AccelerationY", "f"), ("AccelerationZ", "f"),
    ("VelocityX", "f"), ("VelocityY", "f"), ("VelocityZ", "f"),
    ("AngularVelocityX", "f"), ("AngularVelocityY", "f"), ("AngularVelocityZ", "f"),
    ("Yaw", "f"), ("Pitch", "f"), ("Roll", "f"),
    *_per_corner("NormalizedSuspensionTravel", "f"),
    *_per_corner("TireSlipRatio", "f"),
    *_per_corner("WheelRotationSpeed", "f"),
    *_per_corner("WheelOnRumbleStrip", "i"),
    *_per_corner("WheelInPuddle", "i"),
    *_per_corner("SurfaceRumble", "f"),
    *_per_corner("TireSlipAngle", "f"),
    *_per_corner("TireCombinedSlip", "f"),
    *_per_corner("SuspensionTravelMeters", "f"),
    ("CarOrdinal", "i"),
    ("CarClass", "i"),
    ("CarPerformanceIndex", "i"),
    ("DrivetrainType", "i"),
    ("NumCylinders", "i"),
    # FH6-only fields, inserted between NumCylinders and PositionX.
    ("CarGroup", "I"),
    ("SmashableVelDiff", "f"),
    ("SmashableMass", "f"),
    ("PositionX", "f"), ("PositionY", "f"), ("PositionZ", "f"),
    ("Speed", "f"),
    ("Power", "f"),
    ("Torque", "f"),
    *_per_corner("TireTemp", "f"),
    ("Boost", "f"),
    ("Fuel", "f"),
    ("DistanceTraveled", "f"),
    ("BestLap", "f"), ("LastLap", "f"), ("CurrentLap", "f"),
    ("CurrentRaceTime", "f"),
    ("LapNumber", "H"),
    ("RacePosition", "B"),
    ("Accel", "B"), ("Brake", "B"), ("Clutch", "B"), ("HandBrake", "B"),
    ("Gear", "B"),
    ("Steer", "b"),
    ("NormalizedDrivingLine", "b"),
    ("NormalizedAIBrakeDifference", "b"),
]

# The documented fields sum to 323 bytes, but the doc states 324. The extra byte is
# treated as trailing padding (FH5 packets had the same 1-byte tail). See docs/fh6_packet.md.
_TRAILING_PAD = 1

_STRUCT = struct.Struct("<" + "".join(code for _, code in FIELDS) + "x" * _TRAILING_PAD)
_NAMES = [name for name, _ in FIELDS]
_INDEX = {name: i for i, name in enumerate(_NAMES)}

# Total packet size in bytes, per the official doc.
PACKET_SIZE: int = _STRUCT.size  # 324


def field_offset(name: str) -> int:
    """Byte offset of a field within the packet (computed from FIELDS)."""
    if name not in _INDEX:
        raise KeyError(name)
    fmt = "<" + "".join(code for _, code in FIELDS[: _INDEX[name]])
    return struct.calcsize(fmt)


# --- Gear encoding -----------------------------------------------------------
# The official doc says only "U8 Gear; // Current gear". Confirmed on the
# 2026-11-01 validation drive: 0 = reverse, 1..10 = forward gears, 11 = neutral
# (FH6 only reports N for 10-350 ms mid-shift; it isn't selectable).
_RAW_REVERSE = 0
_RAW_NEUTRAL = 11


def normalize_gear(raw: int) -> int:
    """FH6 raw gear byte -> -1 = R, 0 = N, 1..10. Unknown values map to N."""
    if raw == _RAW_REVERSE:
        return GEAR_REVERSE
    if 1 <= raw <= GEAR_MAX:
        return raw
    return GEAR_NEUTRAL


def denormalize_gear(gear: int) -> int:
    """Inverse of normalize_gear: -1 = R, 0 = N, 1..10 -> FH6 raw gear byte."""
    if gear == GEAR_REVERSE:
        return _RAW_REVERSE
    if 1 <= gear <= GEAR_MAX:
        return gear
    return _RAW_NEUTRAL


# -----------------------------------------------------------------------------


def _non_negative(x: float) -> float:
    """Replace NaN/inf/negative values with 0 (a broken frame should not move a needle)."""
    return x if math.isfinite(x) and x > 0.0 else 0.0


# DrivetrainType (0 = FWD, 1 = RWD, 2 = AWD; RWD confirmed on the 2026-11-01 drives)
# -> the WheelRotationSpeed fields (rad/s) of the driven wheels.
_ALL_WHEELS = tuple(f"WheelRotationSpeed{c}" for c in _CORNERS)
_DRIVEN_WHEELS = {0: _ALL_WHEELS[:2], 1: _ALL_WHEELS[2:]}


_SLIP_FIELDS = tuple(f"TireSlipRatio{c}" for c in _CORNERS)
# CarClass: the official doc gives only 0 (D) .. 7 (X). The recordings show 3 = A (PI 698), 4 = S1 (778,
# 800), 5 = S2 (870). R comes from FH6's published class list; 6 = R is inferred from that order.
_CAR_CLASSES = ("D", "C", "B", "A", "S1", "S2", "R", "X")


def _car_class(raw: int) -> str:
    return _CAR_CLASSES[raw] if 0 <= raw < len(_CAR_CLASSES) else ""


def _tire_slip(v: tuple) -> float:
    s = max(abs(v[_INDEX[name]]) for name in _SLIP_FIELDS)
    return s if math.isfinite(s) else 1.0  # a broken frame doesn't count as grip


def _drive_wheel_rad_s(v: tuple) -> float:
    wheels = _DRIVEN_WHEELS.get(v[_INDEX["DrivetrainType"]], _ALL_WHEELS)
    w = sum(abs(v[_INDEX[name]]) for name in wheels) / len(wheels)
    return w if math.isfinite(w) else 0.0


def decode(packet: bytes) -> Telemetry:
    """Decode one raw FH6 packet into normalized Telemetry.

    Raises ValueError if len(packet) != PACKET_SIZE.
    Speed is converted m/s -> mph; gear is normalized to -1=R, 0=N, 1..10.
    """
    if len(packet) != PACKET_SIZE:
        raise ValueError(f"FH6 packet must be {PACKET_SIZE} bytes, got {len(packet)}")
    v = _STRUCT.unpack(packet)
    power = v[_INDEX["Power"]]  # keeps its sign: <= 0 marks a fuel cut (shift_point.py)
    return Telemetry(
        speed_mph=_non_negative(v[_INDEX["Speed"]]) * MPS_TO_MPH,
        rpm=_non_negative(v[_INDEX["CurrentEngineRpm"]]),
        max_rpm=_non_negative(v[_INDEX["EngineMaxRpm"]]),
        idle_rpm=_non_negative(v[_INDEX["EngineIdleRpm"]]),
        gear=normalize_gear(v[_INDEX["Gear"]]),
        race_on=v[_INDEX["IsRaceOn"]] != 0,
        car_id=v[_INDEX["CarOrdinal"]],
        power_w=power if math.isfinite(power) else 0.0,
        throttle=v[_INDEX["Accel"]] / 255.0,
        clutch=v[_INDEX["Clutch"]] / 255.0,
        drive_wheel_rad_s=_drive_wheel_rad_s(v),
        tire_slip=_tire_slip(v),
        car_class=_car_class(v[_INDEX["CarClass"]]),
        car_pi=v[_INDEX["CarPerformanceIndex"]],
    )


def raw_fields(packet: bytes, names: tuple[str, ...]) -> dict[str, int | float]:
    """Undecoded values of the named fields (for --raw verification). Raises ValueError on bad length."""
    if len(packet) != PACKET_SIZE:
        raise ValueError(f"FH6 packet must be {PACKET_SIZE} bytes, got {len(packet)}")
    v = _STRUCT.unpack(packet)
    return {name: v[_INDEX[name]] for name in names}


def encode(t: Telemetry) -> bytes:
    """Build a full-size FH6 packet carrying t's values (inverse of decode).

    Used by MockSource and tests. Fields we don't use are zero.
    """
    values: list[int | float] = [0] * len(FIELDS)
    values[_INDEX["IsRaceOn"]] = 1 if t.race_on else 0
    values[_INDEX["EngineMaxRpm"]] = float(t.max_rpm)
    values[_INDEX["EngineIdleRpm"]] = float(t.idle_rpm)
    values[_INDEX["CurrentEngineRpm"]] = float(t.rpm)
    values[_INDEX["Speed"]] = float(t.speed_mph) / MPS_TO_MPH
    values[_INDEX["Gear"]] = denormalize_gear(t.gear)
    values[_INDEX["CarOrdinal"]] = int(t.car_id)
    values[_INDEX["Power"]] = float(t.power_w)
    values[_INDEX["Accel"]] = round(min(1.0, max(0.0, t.throttle)) * 255)
    values[_INDEX["Clutch"]] = round(min(1.0, max(0.0, t.clutch)) * 255)
    values[_INDEX["CarClass"]] = _CAR_CLASSES.index(t.car_class) if t.car_class in _CAR_CLASSES else 0
    values[_INDEX["CarPerformanceIndex"]] = int(t.car_pi)
    for name in _SLIP_FIELDS:
        values[_INDEX[name]] = float(t.tire_slip)
    values[_INDEX["DrivetrainType"]] = 2  # AWD: all four wheels carry drive_wheel_rad_s
    for name in _ALL_WHEELS:
        values[_INDEX[name]] = float(t.drive_wheel_rad_s)
    return _STRUCT.pack(*values)
