# Enclosure

The owner designs the housing (SolidWorks for Makers, STEP out) and prints it. This file has the housing layout, the dimensions already fixed by the faceplate artwork, and the measurements still needed from the real parts. Faceplate artwork: `tools/gen_faceplate.py` → `samples/faceplate/A_arimo/faceplate.dxf` (mm, origin at a needle shaft).

## 1. Housing split (owner, 2026-11-16)

| Part | Holds | Notes |
|---|---|---|
| **1. Mounting plate** | Both X27 motors, the OLED, the LED ring | Everything that has to line up with the faceplate is located here. |
| **2. Faceplate** | Nothing: cutouts only (needle shafts, LED holes, OLED window) | No mounting on it, so a different look is a reprint of this part alone. |
| **3. Housing** | The mounting plate and the faceplate; Pico, 2 × TB6612, wiring, USB exit | |

**Rule for now (owner, 2026-11-16):** only the bought parts set dimensions: the X27, its stock needle, the LED ring and the OLED. Anything we design (the plate, the face, the baffle, the face artwork) adapts to them, and none of it is treated as a constraint on another decision yet.

**Constraints this creates:**
- **The faceplate has to be located from the mounting plate**, for example with dowel pins or bosses on the plate and matching holes or slots in the face. The X27 shafts alone are too thin and too easily bent to locate it. Its position decides whether the needle sits centred on the dial and whether the LED holes line up with the LEDs.
- **The needle sets the face's front surface; the face's back is stepped (owner, 2026-11-16).** The needle's underside is ~7 mm above the motor face, across the whole blade (§3 N3). So the face's front surface has to stay below that, with ~1 mm clearance, everywhere the needle sweeps (r ≤ 30.56 mm tip, 12.5 mm tail). Light blocking wants the face thick, so it is **thin only in a ~Ø 35 mm zone around each motor** (body Ø 30.25, ears 31.81 wide, ear screw heads at r 13.5) and thicker elsewhere, with the extra thickness on the back. The thin zone has to clear the motor face and the screw heads on the ears.
- **LED light bleed.** With the ring a few mm behind the faceplate, each LED lights up its neighbours' holes too. A printed **light baffle** fixes that: a spacer between the ring and the face with one hole per LED, or tubes on the back of the face. It can be part of the ring mount (§4).
- **Ring orientation is fixed by the firmware:** the ring is mounted **7.5° clockwise (viewed from the front) of its marked orientation**. Physical LED 18 sits just right of top dead centre, so top and bottom dead centre fall in gaps and the 6 shift LEDs sit 3 + 3 about bottom centre (`led_ring.first_led_index` 9). The mount needs a clocking feature so the ring can only go in that way.
- **Needle shaft hole in the face (owner, 2026-11-16):** the needle is pressed on after the motor and face are installed, so the hole only has to clear the **Ø 2 mm shaft boss**, not the Ø 13.2 mm hub.
- **The OLED doesn't push through the face (owner, 2026-11-16):** the header solder joints stand proud of the PCB front near the top edge, so the glass sits behind the window, possibly below flush. That's fine.
- **Motors and OLED fasten to the plate from behind (owner, 2026-11-16).** All locating and fastening is done by the plate, none by the face. At each motor, the plate and the face's thin zone together stay under the needle (~7 mm above the motor face, less ~1 mm clearance). Both can be thinned locally.
- **The OLED screen sits lower on its PCB than first assumed:** its top is 6.3 mm below the PCB's top edge (measured), not 2 mm. The window in `faceplate.dxf` moves when it's regenerated (§5). If the module is ever better mounted the other way up, the image can be rotated in firmware (`U8G2_R2`).

## 2. Fixed so far (from `faceplate.dxf`, regenerated 2026-11-16 with the measured ring and OLED, and the OLED raised to fit the printer)

| Item | Value | Source |
|---|---|---|
| Whole faceplate | **250.1 × 134.5 mm** (9.85″ × 5.30″), 5 mm border; fits the Bambu X1C's 256 mm bed in one piece | generated |
| Gauge centres (shaft to shaft) | **123.2 mm** apart, on one horizontal axis, at x ±61.62 from the DXF origin (midway between them) | generated |
| Dial face / bezel diameter | 108.9 / 116.8 mm | generated |
| Needle sweep | 270°, symmetric about straight up | `config/gauge.json` |
| LED ring | OD 65.53, ID 52.32, thickness 3.2 mm; LED centre circle r = 29.21 mm | Adafruit's board files (§3) |
| OLED module | PCB 35.6 × 33.6 mm; window 34.4 × 18.6 mm, centred at (0, +1.2) from the PCB centre | measured (§3) |
| OLED position | Between the gauges, **window centre 50.5 mm above the gauge axis** (in the notch between the dial tops), so the gauges pull in and the plate fits the printer; PCB centre at +49.3 | The owner, 2026-11-16, **approved** (was on the axis, 2026-11-07) |

The face size scales with the ring's LED radius. The 3D design brief, with every dimension in one place, is `docs/cad_brief.md`.

## 3. Measurements to take

Calipers. One motor is enough for the motor dimensions (same part); note which one you measured.

**X27.168 motor** (owner, 2026-11-16). Heights are measured from the **motor face**: the flat front face the shaft comes out of.

| # | Measurement | Value |
|---|---|---|
| M1 | Mount hole diameter | **2.0 mm** |
| M2 | Mount hole spacing, and the shaft's position | **27 mm** centres (29 outer to outer, ~25 inner to inner), holes side by side; **shaft exactly midway between them** |
| M3 | Shaft | **Ø 1 mm**, rising from a **Ø 2 × ~2 mm** boss at the centre of the face; **shaft tip ~9.2 mm** above the face. The face is flat apart from the boss |
| M4 | Mount ears | **Flush with the motor face** |
| M5 | Body | Mostly round, **Ø 30.25 mm**, with a ~10 mm flat on top (**not centred on the shaft**, corrected 2026-11-16, owner: the shaft is 7 mm below the top edge of the ear holes, measured to the shaft's bottom edge, so its centre is 5.5 mm below the hole line); **29.25 mm** flat to bottom; **31.81 mm** across the ear flares; **9.81 mm** thick. Cross-check: a Ø 30.25 circle cut to 29.25 has a 1.0 mm deep flat, 10.8 mm wide, so the shaft is at the round's centre |
| M5b | Pins and wires | Out of the **back** face. The 4 leads sit on an **23 × 8.2 mm** rectangle (long side horizontal), centred on the shaft. Wires go out through **through-holes in the plate**; the soldered wires bend, so no extra room is reserved |
| M6 | Orientation | **Flat at 12:00** (top). The needle is pressed on at whatever angle puts it at the dial's 0 against the stop, so this only sets packaging, not calibration |

**Needle** (owner, 2026-11-16)

| # | Measurement | Value |
|---|---|---|
| N1 | Shaft centre to tip | **30.56 mm** |
| N2 | Shaft centre to tail | **12.5 mm** (use for sweep clearance; with N0 it's nearer 11.4) |
| N0 | Overall length | **42 mm** (measured 41.78; the owner: use 42) |
| N3 | Hub and blade | Hub **Ø 13.2 × 5 mm** thick. Tip and tail are flush with the hub's top and bottom, so the whole needle spans **~7 to ~12 mm** above the motor face. The tip tapers continuously to a point; the tail is constant width and ends square |
| N4 | Fitted height | Hub pushed on as far as it goes: **~5 mm of bare shaft** above the boss, so the **hub's underside is ~7 mm above the motor face**. It won't press on further |

**OLED**

| # | Measurement | Value |
|---|---|---|
| O1 | PCB W × H × thickness | **35.6 × 33.6 × 1.2 mm** (owner, 2026-11-16) |
| O2 | Glass W × H, and its position on the PCB (distance from each PCB edge) | Screen **34.4 × 18.6 mm**; with the pixel-free lower frame (flush with the screen) **34.4 × 22.92 mm**; front **1.5 mm** proud of the PCB. Screen top **6.3 mm** below the PCB's top edge, **centred** left to right. So the screen spans 6.3–24.9 mm from the top edge (centre 15.6 mm, 1.2 mm above the PCB centre), and the frame runs on to 29.22 mm |
| O3 | Lit area W × H | Taken as the screen, **34.4 × 18.6 mm** (owner, 2026-11-16) |
| O4 | Mount hole diameter, spacing, and distance from the PCB edges | **Ø 3 mm**, one per corner; inner edge to inner edge **27.5 × 25.5 mm** → centres **30.5 × 28.5 mm**, each **2.55 mm** from the two nearest PCB edges, symmetric on the PCB |
| O5 | Total depth: glass front to the back of the header pins / jumper housings | 4 header pins out of the **back**, along the **top** edge, centred between the holes; solder joints proud on the front. Joints on the front: about the glass's 1.5 mm, so the front is effectively flat at 1.5 mm. Pins stand **8 mm** behind the PCB, row **3 mm** below the top edge; **nothing else** on the back. The plate needs a pin slot there |

**LED ring**

| # | Measurement | Value |
|---|---|---|
| R1 | OD, ID, PCB thickness | **OD 65.53, ID 52.32 mm** (board outline r 32.766 / 26.162). Rev C adds four breakaway-tab stubs, 4 mm wide and up to 1.7 mm proud of the OD (r 34.5), at the board's 0/90/180/270° (radially outside LED1, 7, 13, 19). **The owner's ring has two small sets of nubs, near 12:00 and 6:00 as mounted** (most likely the stubs at 7.5° and 187.5°), less than 1.7 mm proud. They stay as an **orientation key** (2026-11-16). PCB thickness isn't in the file: *measure* (expected 1.6) |
| R2 | LED height above the PCB, and LED footprint | WS2812B, **5.0 × 5.0 mm** body. Height isn't in the file: *measure* (WS2812B is nominally 1.6 mm; Adafruit's 3.2 mm overall = 1.6 board + 1.6 LED) |
| R3 | Radius of the LED centres | **r 29.21 mm** (the 29.45 assumed so far was the band's middle), 24 LEDs at exactly 15°. In the board file LED1 (firmware LED 0) is at 0° and the count runs clockwise viewed from the LED side, matching what the owner saw |
| R4 | Pads | Six through-hole pads, **Ø 1.73 mm, 1.0 mm drill, all at r 31.59 mm**, each midway between two LEDs. Data flows DIN pad → R1 → LED1 … LED24 → DOUT pad. **As mounted** (firmware LED 18 at 7.5° right of top; clockwise from 12:00, viewed from the front): **Data Input 105°** (~3:30), Data Output 75° (~2:30), **GND 225° / 255°** (~7:30 / 8:30), **+5V 285° / 315°** (~9:30 / 10:30). *Which three get wires: The owner, when soldered* |

**Electronics bay (for part 3)**

| # | Measurement | Value |
|---|---|---|
| E1 | Pico 2 board, TB6612 boards: footprint and height with headers | |
| E2 | USB cable plug: length and width it needs to exit the housing | |

Ring source: Adafruit's Eagle board files, https://github.com/adafruit/Adafruit-NeoPixel-Ring (`Adafruit NeoPixel Ring 24 B.brd` and `rev C.brd`: same LEDs and pads, rev C adds the tab stubs). Read 2026-11-16.

## 4. LED ring mount

**Changed (owner, 2026-11-16, CAD session): the ring loads from behind.** It sits LEDs-first in a keyed pocket in the plate's **back**; each LED has its own cell in the plate (the plate is the baffle), and a flat retainer ring screws on from behind. Reason: with the pocket and baffle on the front and the motors and OLED on the back, the plate couldn't print without a ~32 mm bridge or supports. The plate's front is now one flat plane, printed front-down, and the faceplate is a uniform 3 mm (no thin zone). `cad/plate.py`.

**Housing (owner, 2026-11-16, CAD session 3):** a one-piece tub with the face's outline; the plate screws into it from the front (7 × M2 socket head in counterbores since 2026-12-07, was M3 countersunk; hidden under the magnetic face). It stands on **two U-shaped legs, front and rear**, clamped to the side walls with **M4 thumb screws**; the leg angles set height and tilt (checked to 40°). One cable hole in the back. `cad/housing.py`.

**Faceplate (owner, 2026-11-16, CAD session 2):** uniform 3 mm, printed front down; dial artwork is a **flush two-colour inlay (AMS)**, 0.8 mm deep; the face is **held by six pairs of disc magnets** (press fit plus glue; 6 × 2 mm assumed) and located by two pins on its back, so faces can be swapped. The OLED window's walls open out at 25° so the recessed screen isn't clipped off-axis. `cad/face.py`.

**For v2 (owner, 2026-12-23; a note only, on hold):** rethink how the retainer holds the ring, so the **leads don't pass through it**. In v1 each lead exits through a 4 mm hole in the retainer over its pad (`RET_WIRE_HOLE_D` in `cad/plate.py`), so the retainer has to be threaded over the ring's leads. That makes assembly very awkward, and it knocked an LED ring connector loose (the intermittent ring of 2026-12-22).

*Earlier the same day (2026-11-16):* **B, clamped by the baffle.** Snap tabs (A) were dropped because printing them reliably is a worry. The baffle has one hole per LED, clamps the ring into a keyed pocket in the plate, and fastens to the plate with screws or heat-set inserts. That leaves no flexing features.

The Adafruit 24-ring has no mounting holes, so it needs to be held by its edges or faces. The options considered:

- **A. Pocket with snap tabs.** A shallow pocket on the mounting plate, ring OD + ~0.3 mm, with 3 flexible tabs that snap over the ring's front edge between LEDs. A key or a flat in the pocket at the pad location clocks it (§1). A notch or hole under the pads lets the wires out the back.
- **B. Clamped by the baffle.** The ring sits in a pocket and the light baffle (§1) screws or snaps down over it, holding it against the plate. It handles the bleed and the mount in one part, but it's one more printed part.
- **C. Adhesive.** Double-sided foam tape in a clocked pocket. Simplest; removable only with effort.

In every option, the ring sits concentric with its motor shaft. The X27 body has to fit inside the ring's ID or behind the plate; check M5 against R1.

## 5. Before the plate is designed

- [ ] **Solder the LED ring leads** (now pushed into the through-holes): `docs/wiring.md` M2.6 has the pad check and which three pads to use. Wires in from the **back**, so they leave through holes in the plate, soldered on the LED side; the baffle then needs a small relief at each soldered pad (r 31.59, §3 R4). Choose the pads to suit the mount, then re-run `ring red` / `chase` to confirm.
- [ ] Take the measurements in §3 and record them in this file.
- [x] Pick a ring mount (§4): B, clamped by the baffle (owner, 2026-11-16).
- [x] **Needle: the stock needles stay (owner, 2026-11-16).** No redesign to fit them; a longer needle is a later question. The earlier idea was a custom, longer needle. The stock needle's tip (r 30.56) only just passes the LED centres (r 29.21). It could stay if the LEDs and the needle sweep are properly in sync (see the HANDOFF entry for 2026-11-16).
- [x] `tools/gen_faceplate.py` updated with the measured ring and OLED values and regenerates the DXF (2026-11-16).
- [ ] 3D parts (plate, face, baffle, housing): `docs/cad_brief.md`, scripts in `cad/`.
