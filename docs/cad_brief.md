# 3D design brief: mounting plate, faceplate, baffle, housing

**For:** the agent modelling the enclosure parts. The owner makes every design decision (in SolidWorks for Makers). Written 2026-11-16.

**Purpose: every part is 3D printed on the owner's Bambu Lab X1 Carbon** (§1b). **Design for printability first**: print orientation, no supports where avoidable, and clearances and holes that come out right on an FDM printer. A part that's elegant in CAD but needs supports or post-machining is the wrong answer.

Everything you need should be in this file. Don't search the repo for answers. **Ask the owner only about a driving dimension** (§5): anything else gets a sensible default as a named parameter.

---

## 0. Orientation (read this, skip the rest of the repo)

**The project:** a desk gauge cluster for Forza Horizon 6. A PC app sends telemetry over USB to a Raspberry Pi Pico 2, which drives two X27.168 stepper gauge needles (speedometer left, tachometer right), a 24-LED NeoPixel ring behind the tach, and a 1.3″ OLED between the gauges. The electronics work on the bench. Your job is the printed parts that hold it all.

**Rules**:
- **Work only in `cad/`**. You may also fill in measurements in `docs/enclosure.md` §3 when the owner gives them to you.
- The owner decides scope and form. Propose options with tradeoffs; don't pick where it changes the look or the build.

**Files worth opening (and nothing else needs reading):**

| File | Why |
|---|---|
| `docs/cad_brief.md` | This file: all the dimensions |
| `docs/enclosure.md` | The measurement sheet, with the owner's raw values and decisions. Same numbers as here, plus their history |
| `samples/faceplate/A_arimo/faceplate.dxf` | **The 2D master for the front.** Shaft centres, LED centres, OLED window and the dial artwork, in mm (§2) |
| `samples/faceplate_fonts.html` | Preview of the dial artwork (open in a browser) |
| `samples/cluster_demo.html` | Animated preview of the finished front |

The firmware, PC app, logos and gauge model are irrelevant to the CAD.

**Tooling:**
- Write **parametric Python CAD scripts** (CadQuery or build123d, your choice, say which) in `cad/`, and export **one STEP per part** for SolidWorks.
- Put every dimension in a named parameter at the top of the script, with its source (a measured value, or a design choice you made). The owner will tweak them without you.
- Use a separate environment, `cad/.venv`, with its own `cad/requirements.txt`, and add `cad/.venv/` to `.gitignore`. The repo's main `.venv` is Python **3.14**, which the CAD kernels may not have wheels for yet. **Python 3.13 is installed** (`py -3.13 -m venv cad\.venv`).
- Reading the DXF: `ezdxf` (already used by the repo; `pip install ezdxf`).
- Windows 11, PowerShell or Git Bash.

---

## 1. Parts and decisions

> **Updated 2026-11-16 (owner, CAD session 1): the ring loads from behind.** The plate's front is one flat plane (printed front-down); the ring sits in a keyed pocket in the plate's **back** with a per-LED cell in the plate, held by a flat **retainer ring** screwed on from behind. There is no separate front baffle, and the faceplate is a **uniform 3 mm** (no thin zone); it's located by two pins on its back into a hole and slot in the plate. Where the table and §4 below say otherwise, this note wins. Model: `cad/plate.py`. **Session 2 (owner):** artwork = flush two-colour inlay with the AMS (answers §5 D2); the face is held by **magnets** (press fit plus glue) so it can be swapped. Model: `cad/face.py`; assembly check: `cad/assembly.py`.

| Part | Holds / does | Decided (owner, 2026-11-16) |
|---|---|---|
| **1. Mounting plate** | Both X27 motors, the OLED, the LED ring | **All locating and fastening happens here.** Motors and the OLED **fasten from behind**. Wires leave through **through-holes** in the plate. |
| **2. Faceplate** | Nothing. **Cutouts only**: the two needle shaft holes, 24 LED holes (tach only), the OLED window | No mounting on the face, so a new look is a reprint of the face alone. It's **located from the plate** (e.g. dowel pins or bosses on the plate into holes or slots in the face; the 1 mm shafts are too weak to locate it). **Stepped thickness:** thin in a **~Ø 35 mm zone around each motor** so the needle clears; thicker elsewhere (the extra on the **back**) to block light. |
| **Baffle** (ring mount, option B) | Clamps the LED ring into a **keyed pocket** in the plate, with one hole per LED so each LED lights only its own hole | **Fastened by screws or heat-set inserts. No snap tabs** (the owner doubts they print reliably). |
| **3. Housing** | Holds the plate and face; contains the Pico 2, the two TB6612 driver boards and the wiring; USB cable exit | Open; see §6. |

**Design rule (owner):** only the bought parts are fixed: the X27, its stock needle, the LED ring and the OLED. Everything we design adapts to them. If a fit looks tight, change our geometry (pockets, steps, local thinning) before calling it a constraint.

**Needles:** the **stock X27 needles stay** for now. No redesign around them, and no custom needle yet (owner). The dial artwork was drawn for a longer needle (designed tip r 50.5 mm); the stock tip reaches r 30.56, just past the LEDs. That's accepted.

## 1b. Printer: Bambu Lab X1 Carbon

> **Updated 2026-12-03 (owner):** every part is **ABS**, printed with a **0.2 mm nozzle**. Where this section differs, this note wins.

| Item | Value / rule |
|---|---|
| Build volume | **256 × 256 × 256 mm.** The faceplate was laid out to fit: **250.1 × 134.5 mm** (OLED raised, owner 2026-11-16), so it prints in one piece with ~3 mm to spare each side. **Keep every part within ~250 mm.** So the housing can't wrap around the face's edges: **the faceplate is the housing's front, and the housing behind it shares its outline** (no lip around the face). The plate sits inside. |
| Nozzle | 0.4 mm (stock). Thinnest artwork line in the DXF is 0.45 mm; walls ≥ 0.8 mm (2 perimeters), ≥ 1.2 mm where it carries load. |
| Process | Enclosed and heated, so PLA, PETG, ABS and ASA all work. Assume **PLA or PETG** unless the owner says otherwise. Don't depend on a material for a dimension. |
| Orientation | Choose one per part, and say it in the script header. **Faceplate: front face down on the bed** (its front is one flat plane, and its steps are on the back, so it needs no supports). Plate and baffle: largest flat face down. |
| Supports | Avoid. Overhangs ≤ 45°; bridges short (≲ 10 mm); horizontal holes ≤ Ø 6 mm or teardrop / flat-topped. Flag any part that still needs supports, and why. |
| Holes and fits | FDM holes print slightly small: make clearance holes **+0.2–0.3 mm** over the nominal size, and expose the allowance as a parameter. Sliding or locating fits: 0.15–0.2 mm clearance per side. Press fits: tune by test print, so keep them parametric. |
| Fasteners | Screws into **heat-set inserts** (size per the insert maker's hole spec), or self-tapping into printed bosses. **No snap tabs or flexures** (owner). |
| Small features | Nothing finer than ~0.4 mm in XY. Detail in Z goes in 0.2 mm layer steps (0.12 mm if the owner prints fine), so put steps on layer multiples where you can. |
| Test prints | For any critical fit (motor pocket, OLED posts, ring pocket and baffle, the faceplate's locating features), also provide a **small coupon** script that prints just that feature in minutes, so the owner can check the fit before a long print. |

---

## 2. Coordinate system and the 2D master

**Front view:** X to the right, Y up, as the user sees the cluster. **Z toward the viewer.**

**XY origin = `faceplate.dxf` origin:** the midpoint between the two shafts, on the gauge axis. The plate's outline isn't centred on it (it reaches higher above the axis than below, for the OLED).

**Z datum: z = 0 is the X27 motor face** (the flat front face the shaft comes out of). Both motors' faces are in this plane.

| Feature (from `faceplate.dxf`, regenerated 2026-11-16) | Value |
|---|---|
| Whole faceplate outline (layer `BOUNDS`) | **250.08 × 134.52 mm**: x ±125.04, y −63.42 to +71.10 |
| Speedo shaft | **(−61.62, 0)** |
| Tach shaft | **(+61.62, 0)**; gauge centres **123.24 mm** apart (the bezels are 6.4 mm apart at the axis) |
| Dial face / bezel diameter (layers `FACE`, `REF`) | 108.87 / 116.84 mm |
| Needle sweep | **270°**, symmetric about straight up: 0 at 225° clockwise from 12:00 (≈ 7:30), full scale at 135° (≈ 4:30) |
| OLED window (layer `CUTOUT`) | **34.4 × 18.6 mm**, centred at **(0, +50.5)**: in the notch between the tops of the two dials |
| OLED PCB outline (layer `BEHIND`) | 35.6 × 33.6 mm, centred at **(0, +49.3)**. It runs behind both bezels' upper edges |
| LED ring outline (layer `BEHIND`) | circles Ø 65.53 and Ø 52.32 about the tach shaft |
| LED centres (layer `LED_CENTERS`, small crosses) | 24, tach only, r **29.21 mm** about the tach shaft (§3c) |
| Artwork layers | `TICKS`, `NUMERALS`, `LEGEND` (closed outlines). `REF` = construction (bezel, hub, designed needle tip, sweep limits) |

The OLED PCB is 21.8 mm clear of the ring. Other layers: `FACE` (dial circles), `BOUNDS`. Regenerating the DXF is done with a script (`tools/gen_faceplate.py`); ask the owner if it needs to change. **How the dial artwork gets onto the print** (inlay, multi-colour, a separate printed or film layer) **is the owner's call.** Model the cutouts and mating features first and leave the artwork as 2D. Ask (§5 D2) only when the faceplate's design actually depends on the answer.

---

## 3. Bought parts (measured or from manufacturer files)

### 3a. X27.168 motor (×2; measured by owner)

| Item | Value |
|---|---|
| Body | Mostly round, **Ø 30.25 mm**, centred on the ear-hole line (not on the shaft, see Orientation), with a **flat on top** (~10 mm wide; flat-to-bottom **29.25 mm**, so the flat is 1.0 mm deep, 10.8 mm chord) |
| Depth | **9.81 mm**, from the motor face (z 0) back to z −9.81 |
| Mount ears | Flush with the motor face; **holes Ø 2.0 mm, 27.0 mm apart** (29 outer to outer, ~25 inner to inner), side by side, shaft midway between them left to right but 5.5 mm below their line. Width across the ear flares **31.81 mm**. Ear thickness: **the ears run the motor's full depth**, flush with the shaft side and slightly proud of the back (owner, 2026-11-16; **9.63 mm** through the hole, measured). The Juken datasheet drawing gives the holes as **Ø 1.85**, not 2.0; a 1.5 mm hex key doesn't fit, so they're under ~1.7 mm and **M2 won't pass without opening them up** |
| Orientation | **Flat at 12:00**, ears at 3:00 and 9:00 (holes at (±13.5, +5.5) from the shaft, see below). **Corrected 2026-11-16 (owner): the shaft is not at the body centre.** The ear holes are on the body's horizontal centre line; the shaft is below it: **7 mm from the top edge of the holes to the bottom edge of the shaft**, i.e. shaft centre **5.5 mm below the hole line** (taking the Ø 1 shaft; 5.0 if it was the Ø 2 boss). The shaft stays at the gauge centre, so the body and ear holes sit 5.5 mm above it: holes at (±13.5, +5.5) from the shaft. Either motor may be rotated if it helps packaging: the needle is pressed on at whatever angle puts it on the dial's 0. Ear thickness: a parameter (§5) |
| Shaft | **Ø 1 mm**, from a **Ø 2 × 2 mm boss** (z 0 to 2) at the face centre; **tip at z ≈ 9.2** |
| Leads | 4 pins out of the **back face**, on a **23 × 8.2 mm rectangle** (long side horizontal), centred on the shaft. Wires are soldered on and bend; route them through holes in the plate, no extra room reserved |

### 3b. Stock needle (×2; measured by owner)

| Item | Value |
|---|---|
| Hub | **Ø 13.2 mm, 5 mm thick** |
| Fitted height | Pressed on as far as it goes: hub underside at **z ≈ 7**, top at **z ≈ 12** (~5 mm of bare shaft above the boss). It won't press further |
| Blade | Tip and tail flush with the hub's top and bottom (so the whole needle spans z 7–12). **Tip 30.56 mm** from the shaft centre, tapering to a point; **tail 12.5 mm**, constant width, square end; overall ~42 mm |
| Fitting order | The needle goes on **after** the plate and face are assembled. The face's shaft hole only has to clear the **Ø 2 mm boss**, not the hub |

### 3c. LED ring: Adafruit NeoPixel Ring 24 (×1, tach only)

Source: Adafruit's Eagle board files (`github.com/adafruit/Adafruit-NeoPixel-Ring`, the `24 B` and `24 rev C` boards, which have identical LEDs and pads), plus the owner's observations.

| Item | Value |
|---|---|
| Outline | **OD 65.53, ID 52.32 mm** (the ID clears the motor easily), concentric with the tach shaft |
| Thickness | **3.2 mm overall** (Adafruit), expected 1.6 board + 1.6 LED. Not measured: a parameter (§5) |
| LEDs | WS2812B, **5.0 × 5.0 mm** body, on the LED (front) side. **24 at r 29.21 mm, 15° apart** |
| Orientation (fixed by the firmware) | LED centres at **7.5° + 15°·n clockwise from 12:00** (front view): no LED at 12:00 or 6:00. These are the DXF's `LED_CENTERS`. The 18 dial (arc) LEDs run from 232.5° (lower left) clockwise to 127.5° (lower right); the **6 shift LEDs** sit at 142.5°–217.5°, 3 either side of 6:00 |
| Edge nubs | *Corrected 2026-11-17 from the printed coupon: there are **four** sets of nubs. The big pair (near 12:00 and 6:00) needs 7 mm slots; a smaller pair sits 90° round from them (4.6 mm slots).* The owner's ring has **two small sets of breakaway-tab nubs**, near **12:00 and 6:00** (from the board file, most likely at 7.5° and 187.5°, just outside an LED), **less than 1.7 mm proud** of the OD. The owner is keeping them as an **orientation key**: let the pocket's notches take them so the ring only fits one way. Exact size: a parameter (§5) |
| Pads | Six through-hole pads, **Ø 1.73 mm, 1.0 mm drill, at r 31.59 mm**, each midway between two LEDs. As mounted, clockwise from 12:00: **Data In 105°**, Data Out 75°, GND 225° and 255°, +5V 285° and 315°. Three get wires (DIN, one GND, one +5V; relieve all six, §5). Wires enter from the **back** and are soldered on the **front**, so the baffle needs a small relief over each used pad (or all six) and the plate a hole behind each |

### 3d. OLED: 1.3″ SH1106 I2C module (×1; measured by owner)

All positions below are **relative to the PCB centre**, which sits at **(0, +49.3)** in plate coordinates (front view).

| Item | Value |
|---|---|
| PCB | **35.6 × 33.6 × 1.2 mm**, long side horizontal |
| Screen (taken as the lit area) | **34.4 × 18.6 mm**, centred left to right, **top edge 6.3 mm below the PCB's top edge** → spans y +10.5 to −8.1 from the PCB centre, centre +1.2 (= the DXF window at plate y +50.5) |
| Lower frame | Pixel-free glass continuing below the screen, flush with it: screen + frame = 34.4 × 22.92 mm → down to y −12.42 |
| Glass height | Front **1.5 mm** proud of the PCB front. The header solder joints on the front are about as tall, so treat the PCB front as flat at 1.5 mm |
| Mounting holes | **Ø 3.0 mm, one per corner, centres at (±15.25, ±14.25)**, i.e. 2.55 mm in from each edge. The bottom holes come within ~0.3 mm of the frame and every hole sits inside the glass's width, so **fasten from behind** (posts through the holes, screws from the back, or heat-staked pegs). Nothing on the front |
| Header | 4 pins out of the **back**, row **3 mm below the top edge** (y +13.8), centred left to right (2.54 mm pitch assumed, span 7.62), **8 mm long** behind the PCB. Female jumper housings go on these, so leave room or a slot. Nothing else on the back |
| Depth placement | The glass may sit **behind** the window, below flush with the face's front (owner: fine). The module doesn't push through the face |

---

## 4. The height budget (Z)

| Z (mm) | What |
|---|---|
| 12 | Needle top |
| **7** | **Needle underside**, across the whole blade (the lowest moving part) |
| ≤ 6 | **Faceplate front surface**: one plane, ~1 mm below the needle, wherever the needle sweeps (at least r ≤ 31 mm around each shaft) |
| 2 | Top of the shaft boss (Ø 2) |
| 0 | Motor face = ear front faces |
| −9.81 | Motor back face; the leads come out here |

What this forces, in short:
- **Around each motor**, the face's thin zone and any plate material in front of z 0 together fit under z ≈ 6. With the motor's face against the back of the plate, that's plate + face ≤ ~6 mm there.
- **The LED ring has to sit low enough that the baffle and the thick part of the face fit above its LEDs and under z ≈ 6.** For example, a ring pocket in the plate that puts the LED tops near or behind z 0. The ring's ID (Ø 52.32) clears the motor body (31.81 wide), so the ring can sit beside the motor, recessed into the plate, rather than in front of it.
- The plate itself can be thick and stepped behind z 0. It's our part.

These are consequences, not a design: the shape of the plate is yours to propose.

---

## 5. Questions for the owner: only driving dimensions

**Before you ask anything, check that the answer is actually critical to the 3D design.** Ask only if all three hold:
1. it sets a **driving dimension or a layout choice** (it moves or resizes other features, or changes the look);
2. there's **no credible value** in this file, from a datasheet, or from a sensible default;
3. it **can't simply be a parameter** that the owner changes after a test print.

Everything else: choose a sensible default, make it a named parameter with a comment, and **list it in your HANDOFF entry** ("assumed, change here"). Don't ask about nice-to-haves, cosmetic preferences you could offer as options, or values a coupon print would settle. Batch real questions into one message, and say for each one why it drives the design.

**Driving: ask when you reach the part that needs it**

| # | Question | Why it drives |
|---|---|---|
| D1 | Only if a part **can't** be kept within ~250 mm (§1b): where it splits. Bring 2–3 options with sketches | Changes the look and the part's outline |
| D2 | **How the dial artwork is applied** (multi-colour print, inlay, separate film or print layer), if your faceplate design depends on it | Decides whether the face carries pockets for the artwork or is plain |
| D3 | Housing (part 3), only when you start it: what goes inside (breadboard or not) and how it sits on the desk | Sets the housing's size and shape |

**Not driving: default it, don't ask**

| Item | Default (make it a parameter) |
|---|---|
| X27 ear thickness | 1.5 mm; set the real value before printing |
| Ring board + LED height | 1.6 + 1.6 mm (Adafruit's 3.2 overall); a pocket-depth parameter |
| Ring nubs | 4 mm wide (board-file tabs), up to 1.7 mm proud, at 7.5° and 187.5°; notches with clearance |
| Which ring pads get wires | Relieve all six pads in the baffle, with a plate hole behind each |
| LED hole size and shape in the face | Round, ~Ø 4 mm, a parameter |
| Fasteners | M2 for the X27 ears (Ø 2 holes), M2.5 for the OLED (Ø 3 holes), M3 for the plate/face/housing joints; heat-set inserts sized per the maker's spec |
| TB6612 board footprint, USB plug size | Leave space with parameters; only the housing (part 3) needs them |
| Speedo lighting | None (the ring is tach only) |

## 6. Housing and electronics (part 3; least defined)

- **Pico 2** (Raspberry Pi; datasheet values, *verify on the board*): 51 × 21 mm, 4 mounting holes Ø 2.1 mm on 47.0 × 11.4 mm centres, micro-USB on one short end. It connects by **female jumper wires** (its pin 40 won't seat in a breadboard).
- **2 × TB6612FNG** (SparkFun ROB-14450, headers soldered): footprint and height not measured: parameters, to be measured only when the housing is designed. One per motor, currently on a breadboard with a 330 Ω resistor and a 1000 µF capacitor for the ring.
- **USB:** one micro-USB data cable to the PC; the housing needs an exit for the plug or cable (size not measured).
- **Not decided:** whether the breadboard goes inside or the electronics move to something smaller; how the cluster sits on the desk (stand, angle). A wheelbase mount is a far-future idea; don't design for it.
