"""Deterministic synthetic drive: idle, 0->200 mph through 6 gears, brake, menu, loop.

Used by MockSource, the synthetic recording, samples, and tests, so every one of
them shows the same drive. The timeline is integrated once at import time with a
fixed dt; profile_at() is then a cheap, exactly repeatable lookup.
"""

from __future__ import annotations

from telemetry import GEAR_NEUTRAL, Telemetry

MAX_RPM = 8500.0
IDLE_RPM = 900.0
MPH_PER_1000_RPM = [5.0, 8.0, 11.0, 14.5, 19.0, 24.5]  # gears 1..6

IDLE_S = 1.5
UPSHIFT_RPM = 8200.0  # also the profile's shift_rpm, so the ring flashes just before each upshift
SHIFT_S = 0.25
TOP_SPEED_MPH = 200.0
HOLD_S = 1.0
BRAKE_MPH_PER_S = 40.0
DOWNSHIFT_RPM = 3000.0
MENU_S = 1.0

DT = 1.0 / 480.0  # integration step; also the lookup resolution

PEAK_POWER_W = 400_000.0  # mock power rises linearly with rpm, so the learner settles on UPSHIFT_RPM
CAR_ID = 1
MPH_TO_WHEEL_RAD_S = 0.44704 / 0.33  # 0.33 m tyre radius

# (speed_mph, rpm, gear, race_on, full_throttle) at t = i * DT
_Sample = tuple[float, float, int, bool, bool]


def _gear_rpm(speed: float, gear: int) -> float:
    rpm = speed / MPH_PER_1000_RPM[gear - 1] * 1000.0
    return min(MAX_RPM, max(IDLE_RPM, rpm))


def _build() -> list[_Sample]:
    out: list[_Sample] = []

    def hold(seconds: float, speed: float, rpm: float, gear: int, race_on: bool = True) -> None:
        for _ in range(round(seconds / DT)):
            out.append((speed, rpm, gear, race_on, False))

    hold(IDLE_S, 0.0, IDLE_RPM, GEAR_NEUTRAL)

    # Accelerate, upshifting at UPSHIFT_RPM.
    v, gear = 0.0, 1
    while v < TOP_SPEED_MPH:
        rpm = _gear_rpm(v, gear)
        if rpm >= UPSHIFT_RPM and gear < len(MPH_PER_1000_RPM):
            gear += 1
            new_rpm = _gear_rpm(v, gear)
            n = round(SHIFT_S / DT)
            for i in range(n):  # rpm falls linearly to the new gear's value; speed held
                out.append((v, rpm + (new_rpm - rpm) * (i + 1) / n, gear, True, False))
            continue
        out.append((v, rpm, gear, True, True))
        v = min(TOP_SPEED_MPH, v + 18.0 * (1.0 - v / 215.0) * DT)

    hold(HOLD_S, TOP_SPEED_MPH, _gear_rpm(TOP_SPEED_MPH, gear), gear)

    # Brake, downshifting below DOWNSHIFT_RPM.
    while v > 0.0:
        if gear > 1 and _gear_rpm(v, gear) < DOWNSHIFT_RPM:
            gear -= 1
        out.append((v, _gear_rpm(v, gear), gear, True, False))
        v = max(0.0, v - BRAKE_MPH_PER_S * DT)

    hold(IDLE_S, 0.0, IDLE_RPM, GEAR_NEUTRAL)
    hold(MENU_S, 0.0, 0.0, GEAR_NEUTRAL, race_on=False)
    return out


_TIMELINE = _build()
LOOP_SECONDS: float = len(_TIMELINE) * DT


def profile_at(t_seconds: float) -> Telemetry:
    """Telemetry at time t (seconds) in the looping drive. Any t >= 0 is valid."""
    i = int((t_seconds % LOOP_SECONDS) / DT) % len(_TIMELINE)
    speed, rpm, gear, race_on, full = _TIMELINE[i]
    return Telemetry(
        speed_mph=speed, rpm=rpm, max_rpm=MAX_RPM, idle_rpm=IDLE_RPM, gear=gear, race_on=race_on,
        car_id=CAR_ID, power_w=PEAK_POWER_W * rpm / MAX_RPM if full else 0.0,
        throttle=1.0 if full else 0.0, drive_wheel_rad_s=speed * MPH_TO_WHEEL_RAD_S, shift_rpm=UPSHIFT_RPM,
    )
