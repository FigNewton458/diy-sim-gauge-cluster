"""Game-agnostic telemetry object.

Every source (FH6 UDP, replay, mock, and later Assetto Corsa / iRacing) produces
this; every output (serial to the Pico, WebSocket to the browser) consumes it.
Game-specific encodings (e.g. FH6's gear values) are normalized before they get here.
"""

from __future__ import annotations

from dataclasses import dataclass

GEAR_REVERSE = -1
GEAR_NEUTRAL = 0
GEAR_MAX = 10


@dataclass(frozen=True)
class Telemetry:
    speed_mph: float
    rpm: float
    max_rpm: float
    idle_rpm: float
    gear: int  # -1 = R, 0 = N, 1..10
    race_on: bool
    # Inputs for the shift-point learner (pc/shift_point.py); 0 when a source lacks them.
    car_id: int = 0
    power_w: float = 0.0  # engine power; <= 0 during fuel cuts (limiter, shifts)
    throttle: float = 0.0  # 0..1
    clutch: float = 0.0  # 0..1
    drive_wheel_rad_s: float = 0.0  # mean |rotation speed| of the driven wheels
    tire_slip: float = 0.0  # largest |slip ratio| of the four tires
    # For the gear map page's banner; empty / 0 when a source lacks them.
    car_class: str = ""
    car_pi: int = 0
    # Filled in by ShiftPointLearner; 0 = not set (outputs then use the fallback fraction).
    shift_rpm: float = 0.0  # car-level: the LED arc's red zone starts here
    upshift_rpm: float = 0.0  # for the current gear (console readout)
    shift_hint: int = 0  # 1 = upshift now, -1 = a lower gear makes more power, 0 = neither (LEDs)
    shift_gear: int = 0  # with shift_hint -1: the gear to shift down to; else 0
    steady_hint: int = 0  # shift_hint before the LEDs' timeout (OLED)
    steady_gear: int = 0  # shift_gear before the LEDs' timeout (OLED)
    oled_up_rpm: float = 0.0  # the OLED's upshift number for the current gear; 0 = don't show one
    oled_down_rpm: float = 0.0  # the OLED's downshift number for the current gear; 0 = don't show one

    def gear_label(self) -> str:
        if self.gear == GEAR_REVERSE:
            return "R"
        if self.gear == GEAR_NEUTRAL:
            return "N"
        return str(self.gear)


IDLE = Telemetry(speed_mph=0.0, rpm=0.0, max_rpm=0.0, idle_rpm=0.0, gear=GEAR_NEUTRAL, race_on=False)
