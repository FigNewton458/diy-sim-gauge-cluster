# Serial protocol: PC → Pico (v1)

Plain ASCII lines over USB serial (CDC), terminated by `\n`. It's human-readable, so you can type lines by hand in a serial monitor to test the firmware.

## Lines the PC sends

| Line | Meaning |
|---|---|
| `H,<version>` | Hello. Sent once each time the port opens (including reconnects). Current version: `1`. The Pico answers `# hello <version> ok`. |
| `G,<id>,<name>` | Game. Sent right after the hello. `id`: 1–8 characters of `a-z 0-9 _` (`fh6`); `name`: 1–20 printable ASCII characters, no comma (`Forza Horizon 6`). The Pico saves it in flash, only when it differs from the saved one, shows the name at its next boot (docs/gauge_model.md §5d), and answers `# game <id> ok`. *(Added 2026-11-07; older firmware ignores it as an unknown line.)* |
| `T,<speed_mph_x10>,<rpm>,<max_rpm>,<gear>[,<shift_rpm>[,<shift_hint>[,<shift_gear>[,<steady_hint>,<steady_gear>[,<up_rpm>,<down_rpm>]]]]]` | Telemetry frame. Sent at a steady ~60 Hz. The PC always sends all eleven fields; the Pico also accepts the older four-, five-, six-, seven- and nine-field forms. Older firmware rejects eleven-field lines and would sit at NO SIGNAL, so update it together with the PC app. |
| `B,<w>,<h>,<hex>` | The current car's logo for the OLED (docs/gauge_model.md §5f). `w`, `h`: 1–44; `hex`: the bitmap row by row, MSB left, each row padded to whole bytes, so exactly `ceil(w/8) * h` bytes. `B,0,0,` means no logo. Sent when the car changes and after each hello, and never dropped the way late `T` lines are. A bad line means no logo. The Pico answers `# logo <w>x<h> ok`. *(Added 2026-11-08; older firmware ignores it as an unknown line.)* |

Fields of `T`:

| Field | Type | Notes |
|---|---|---|
| `speed_mph_x10` | int ≥ 0 | 1234 = 123.4 mph |
| `rpm` | int ≥ 0 | current engine rpm |
| `max_rpm` | int ≥ 0 | the game's max engine rpm. Picks the tach's half scale (above 12,500); 0 = no car (ring off). |
| `gear` | int | `-1` = R, `0` = N, `1`–`10`. Already normalized; the firmware never sees game-specific encodings. |
| `shift_rpm` | int ≥ 0, optional | the car's shift rpm (learned per car on the PC, `docs/gauge_model.md` §3g); the LED arc's red zone starts here. Missing or `0`: the Pico uses `shift_light.fallback_frac * max_rpm`. *(Added 2026-11-01; backward compatible.)* |
| `shift_hint` | int, optional | `1` = upshift now (shift LEDs flash red), `-1` = a lower gear makes more power (blue), `0` = neither, or the 2 s timeout has darkened the LEDs. Clamped to −1..1. Missing: the Pico flashes red from `shift_flash_pct * shift_rpm` and never blue. *(Added 2026-11-01.)* |
| `shift_gear` | int ≥ 0, optional | with `shift_hint = -1`: the gear to shift down to; otherwise `0`. Clamped to 0..10. Missing: `0`. *(Added 2026-11-01.)* |
| `steady_hint` | int, optional | the OLED's shift arrow (`docs/gauge_model.md` §5c): the same as `shift_hint` but without the timeout. Sent together with `steady_gear`. Clamped to −1..1. Missing: the OLED follows `shift_hint`. *(Added 2026-11-08.)* |
| `steady_gear` | int ≥ 0, optional | with `steady_hint = -1`: the gear to shift down to, shown on the OLED; otherwise `0`. Clamped to 0..10. Missing: the OLED follows `shift_gear`. *(Added 2026-11-08.)* |
| `up_rpm` | int ≥ 0, optional | the OLED's upshift number for the current gear, raw rpm (`docs/gauge_model.md` §5e); `0` = don't show one. Sent together with `down_rpm`. *(Added 2026-11-08.)* |
| `down_rpm` | int ≥ 0, optional | the OLED's downshift number for the current gear, raw rpm; `0` = don't show one. *(Added 2026-11-08.)* |

On connect the PC sends, for example:

```
H,1
G,fh6,Forza Horizon 6
T,1234,6850,8500,4,7450,0,0,0,0,0,0
```

Example: `T,1234,6850,8500,4,7450,0,0,0,0,0,0` = 123.4 mph, 6850 rpm, max 8500, 4th gear, shift rpm 7450, no hint. `T,600,3000,8500,5,8300,-1,3,-1,3,8250,4700` = 5th gear, blue hint, shift down to 3rd, OLED numbers 8.3k and 4.7k. `T,600,3000,8500,5,8300,0,0,-1,3,8250,4700` = the same after the LEDs' timeout: LEDs dark, OLED still shows it.

## Pico behavior

- If no valid `T` line arrives for **1 s** (`serial.no_signal_timeout_s`), the Pico shows no signal: needles return to zero and the OLED shows "NO SIGNAL".
- The Pico ignores malformed lines and lines with an unknown prefix. Future line types can be added without breaking v1 firmware.
- The PC **does not send `T` frames while `race_on` is false** (paused, menu, or another no-race state), so the Pico goes idle after the same 1 s timeout. FH6 may continue sending UDP packets in these states; the PC must use the field value, not packet presence, to decide whether to forward live frames. The browser view treats `race_on: false` as no signal immediately. *(Implemented in `pc/serial_output.py`, 2026-11-01.)*
- Tach scaling is display-only and is performed by the firmware/browser: raw normalized `rpm` and `max_rpm` remain in this protocol. For raw `max_rpm > 12,500`, both are displayed at 0.5 scale; speed and OLED values remain unchanged.

## Pico → PC (optional, debugging)

The Pico may print `#`-prefixed log lines (for example `# sim-gauge fw <version>`). The PC app echoes the version banner, the hello and game replies, and every `#` line with `--serial --verbose`; it ignores everything else.

PC-side details (`pc/serial_output.py`): the port is found by USB VID (`serial.usb_vid`), or set with `--serial-port`. Writes run on their own thread with a 0.5 s timeout; if the Pico falls behind, older frames are dropped and only the newest is sent.

This protocol is also meant for later readers (Assetto Corsa, iRacing) and possibly SimHub's custom serial device feature. Keep it backward compatible.
