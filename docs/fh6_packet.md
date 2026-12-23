# FH6 "Data Out" packet format

**Status:** field list and total size taken from the official doc (below). Field offsets are computed from that list. *2026-11-01: confirmed live on the gaming PC:* 324-byte packets, the gear encoding below, and the end-of-packet offsets (`Steer` reaches −127..+127; speed and rpm match the HUD).

## Source

- **Official:** [Forza Horizon 6 "Data Out" Documentation](https://support.forza.net/hc/en-us/articles/51744149102611), Forza Support. Article created/updated 2026-05-15. Fetched 2026-10-31.
  - The HTML page returns 403 to automated fetchers, so it was read through the same help center's public Zendesk API: `https://support.forza.net/api/v2/help_center/en-us/articles/51744149102611.json` (same article body).
- Gear-encoding convention (not in the official doc) is the one community parsers use for earlier Forza titles (FM7 / FH4 / FH5). It is an assumption, not a source.

## Key facts from the doc

- One-way UDP, nominally one packet per rendered frame. A live capture on 2026-11-01 showed packets continuing while `IsRaceOn` was false, including multi-second stretches. Do not assume packet silence in menus or paused/no-race states; use `IsRaceOn` as state and the stale timeout only for lost packets.
- **Single fixed format**, no format selector (unlike Forza Motorsport).
- **Total packet size: 324 bytes.**
- FH6 adds `CarGroup`, `SmashableVelDiff`, `SmashableMass` after `NumCylinders` and before `PositionX`, so every offset from `PositionX` on is 12 bytes later than in Forza Motorsport.
- FH6 has no `TireWear` or `TrackOrdinal`.
- Configure in game: **Settings → HUD and Gameplay → Data Out = On, IP 127.0.0.1, port.** The doc says to **avoid ports 5200–5300** (the game binds its own outgoing socket there). Our default, 5610, is outside that range.
- Types: `S` signed int, `U` unsigned int, `F` float, followed by the bit count. Byte order isn't stated; little-endian is assumed (x86/x64 PC and all prior Forza titles).

## v1 fields

| Field | Offset | Type | Use |
|---|---|---|---|
| `IsRaceOn` | 0 | S32 | `race_on` |
| `EngineMaxRpm` | 8 | F32 | `max_rpm` (red zone) |
| `EngineIdleRpm` | 12 | F32 | `idle_rpm` |
| `CurrentEngineRpm` | 16 | F32 | `rpm` |
| `Speed` | 256 | F32 | m/s → `speed_mph` (× 2.2369362920544) |
| `Gear` | 319 | U8 | normalized → `gear` (-1 R, 0 N, 1–10) |

## Gear encoding (confirmed live 2026-11-01)

The official doc only says `U8 Gear; // Current gear`. `pc/forza_fh6.py::normalize_gear` currently assumes the convention from earlier Forza titles:

| Raw `Gear` | Normalized |
|---|---|
| 0 | -1 (R) |
| 1–10 | 1–10 |
| 11 | 0 (N); FH6 shows N only mid-shift (10–350 ms), it can't be selected |
| anything else | 0 (N) |

Seen in the 2026-11-01 validation drive with `--raw`: 0 = R, 1–8 forward, 11 = N. If it ever needs changing, change only `normalize_gear` / `denormalize_gear`. FH6 doesn't report how many gears the car has, so top gear can't be known (see the hint timeout, `docs/gauge_model.md` §3c).

## Full offset table

Generated from `pc/forza_fh6.py::FIELDS`. Little-endian.

| Offset | Type | Name | Notes |
|---|---|---|---|
| 0 | S32 | `IsRaceOn` | **v1.** 1 = race on, 0 = menus / race stopped |
| 4 | U32 | `TimestampMS` | Can overflow to 0 |
| 8 | F32 | `EngineMaxRpm` | **v1.** Redline; drives the LED red zone |
| 12 | F32 | `EngineIdleRpm` | **v1.** |
| 16 | F32 | `CurrentEngineRpm` | **v1.** |
| 20 | F32 | `AccelerationX` | Car local space: X right, Y up, Z forward |
| 24 | F32 | `AccelerationY` |  |
| 28 | F32 | `AccelerationZ` |  |
| 32 | F32 | `VelocityX` | Car local space |
| 36 | F32 | `VelocityY` |  |
| 40 | F32 | `VelocityZ` |  |
| 44 | F32 | `AngularVelocityX` | rad/s; X pitch, Y yaw, Z roll |
| 48 | F32 | `AngularVelocityY` |  |
| 52 | F32 | `AngularVelocityZ` |  |
| 56 | F32 | `Yaw` | radians |
| 60 | F32 | `Pitch` |  |
| 64 | F32 | `Roll` |  |
| 68 | F32 | `NormalizedSuspensionTravelFrontLeft` | 0.0 = max stretch, 1.0 = max compression |
| 72 | F32 | `NormalizedSuspensionTravelFrontRight` |  |
| 76 | F32 | `NormalizedSuspensionTravelRearLeft` |  |
| 80 | F32 | `NormalizedSuspensionTravelRearRight` |  |
| 84 | F32 | `TireSlipRatioFrontLeft` | 0 = full grip, |x| > 1 = loss of grip |
| 88 | F32 | `TireSlipRatioFrontRight` |  |
| 92 | F32 | `TireSlipRatioRearLeft` |  |
| 96 | F32 | `TireSlipRatioRearRight` |  |
| 100 | F32 | `WheelRotationSpeedFrontLeft` | rad/s |
| 104 | F32 | `WheelRotationSpeedFrontRight` |  |
| 108 | F32 | `WheelRotationSpeedRearLeft` |  |
| 112 | F32 | `WheelRotationSpeedRearRight` |  |
| 116 | S32 | `WheelOnRumbleStripFrontLeft` | 1 on, 0 off |
| 120 | S32 | `WheelOnRumbleStripFrontRight` |  |
| 124 | S32 | `WheelOnRumbleStripRearLeft` |  |
| 128 | S32 | `WheelOnRumbleStripRearRight` |  |
| 132 | S32 | `WheelInPuddleFrontLeft` | 1 in puddle, 0 not |
| 136 | S32 | `WheelInPuddleFrontRight` |  |
| 140 | S32 | `WheelInPuddleRearLeft` |  |
| 144 | S32 | `WheelInPuddleRearRight` |  |
| 148 | F32 | `SurfaceRumbleFrontLeft` | FFB rumble, non-dimensional |
| 152 | F32 | `SurfaceRumbleFrontRight` |  |
| 156 | F32 | `SurfaceRumbleRearLeft` |  |
| 160 | F32 | `SurfaceRumbleRearRight` |  |
| 164 | F32 | `TireSlipAngleFrontLeft` | 0 = full grip, |x| > 1 = loss of grip |
| 168 | F32 | `TireSlipAngleFrontRight` |  |
| 172 | F32 | `TireSlipAngleRearLeft` |  |
| 176 | F32 | `TireSlipAngleRearRight` |  |
| 180 | F32 | `TireCombinedSlipFrontLeft` | 0 = full grip, |x| > 1 = loss of grip |
| 184 | F32 | `TireCombinedSlipFrontRight` |  |
| 188 | F32 | `TireCombinedSlipRearLeft` |  |
| 192 | F32 | `TireCombinedSlipRearRight` |  |
| 196 | F32 | `SuspensionTravelMetersFrontLeft` | meters |
| 200 | F32 | `SuspensionTravelMetersFrontRight` |  |
| 204 | F32 | `SuspensionTravelMetersRearLeft` |  |
| 208 | F32 | `SuspensionTravelMetersRearRight` |  |
| 212 | S32 | `CarOrdinal` | Car make/model ID |
| 216 | S32 | `CarClass` | 0 (D) .. 7 (X) |
| 220 | S32 | `CarPerformanceIndex` | 100 .. 999 |
| 224 | S32 | `DrivetrainType` | 0 FWD, 1 RWD, 2 AWD |
| 228 | S32 | `NumCylinders` |  |
| 232 | U32 | `CarGroup` | **FH6-only.** Car group ID |
| 236 | F32 | `SmashableVelDiff` | **FH6-only.** m/s lost to smashable collision |
| 240 | F32 | `SmashableMass` | **FH6-only.** kg of last smashable hit |
| 244 | F32 | `PositionX` | World space, meters. 232 in Forza Motorsport; +12 here |
| 248 | F32 | `PositionY` |  |
| 252 | F32 | `PositionZ` |  |
| 256 | F32 | `Speed` | **v1.** m/s (× 2.2369362920544 → mph) |
| 260 | F32 | `Power` | watts |
| 264 | F32 | `Torque` | N·m |
| 268 | F32 | `TireTempFrontLeft` | Units not stated in doc |
| 272 | F32 | `TireTempFrontRight` |  |
| 276 | F32 | `TireTempRearLeft` |  |
| 280 | F32 | `TireTempRearRight` |  |
| 284 | F32 | `Boost` | PSI above atmospheric |
| 288 | F32 | `Fuel` | 0.0 empty .. 1.0 full |
| 292 | F32 | `DistanceTraveled` | meters |
| 296 | F32 | `BestLap` | seconds; 0.0 if n/a |
| 300 | F32 | `LastLap` |  |
| 304 | F32 | `CurrentLap` |  |
| 308 | F32 | `CurrentRaceTime` | seconds since driving started |
| 312 | U16 | `LapNumber` |  |
| 314 | U8 | `RacePosition` |  |
| 315 | U8 | `Accel` | 0..255 |
| 316 | U8 | `Brake` | 0..255 |
| 317 | U8 | `Clutch` | 0..255 |
| 318 | U8 | `HandBrake` | 0..255 |
| 319 | U8 | `Gear` | **v1.** "Current gear"; encoding not documented (see below) |
| 320 | S8 | `Steer` | -127 full left .. 127 full right |
| 321 | S8 | `NormalizedDrivingLine` | -127..127 |
| 322 | S8 | `NormalizedAIBrakeDifference` | -127..127 |
| 323 | (1 byte) | *padding* | Not in the field list; see Ambiguities |

Per-wheel groups always go FrontLeft, FrontRight, RearLeft, RearRight; only the first of each group carries a note.

## Ambiguities

1. **323 vs 324 bytes.** The documented fields add up to 323 bytes, but the doc states 324. The parser treats the last byte (offset 323) as trailing padding. FH5 packets had the same 1-byte tail, so this is most likely struct padding, but it means we can't fully rule out a missing field somewhere. If it were mid-packet, `Gear` and everything near the end would be off by one. **Verify live:** shift gears and check the raw byte at 319 changes as expected, and `Steer` (320) follows the wheel.
2. **Gear encoding** isn't documented (above).
3. **Byte order** isn't stated; assumed little-endian.
4. **`TireTemp` units** aren't stated (earlier Forza titles used °F). Not used in v1.
5. `Speed` is a scalar in m/s. The parser clamps negative, NaN, and infinite values to 0 for speed and the rpm fields; it doesn't otherwise sanity-check them.

## Live capture notes (2026-11-01)

- First packet was 324 bytes, matching the documented total. This does not independently confirm the raw gear offset or trailing byte: the capture was not made with `--raw`.
- Console packet-rate readings were about 90 packets/s (range ~60–115) whether moving or stopped with the engine on, dipping to ~30 packets/s for a second or two during menu/load transitions. The 120–140 estimate is not confirmed for this setup.
- The capture's displayed redlines ranged from 8,000 to 15,000 rpm; a high-rev car reached 14,514 rpm. The tach display now halves current RPM and redline only when raw `max_rpm > 12,500`.
- The highest displayed speed was 266.8 mph. The fixed 250 mph face intentionally pegs above that value.
- Superseded the same day: the validation drive (`--raw`) confirmed the gear mapping, steer/offset alignment, and HUD speed/rpm.
