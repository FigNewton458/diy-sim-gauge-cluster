# Shopping list (v1 breadboard prototype)

**Bought for the first build** (November 2026). Reviewed 2026-11-01 against the listings the owner sent. Prices and stock change; check before ordering. Order by store: **SparkFun**: Pico, TB6612, cable, capacitor kit, solder. **Adafruit**: motors, LED ring. **Amazon**: L293D, breadboard kit, OLED, resistor kit. Level shifter, multimeter, iron and solder ended up on Amazon too. Plus the multimeter and iron.

## Approved

| # | Part | Qty | Status | Link | Notes |
|---|---|---|---|---|---|
| 1 | Raspberry Pi Pico 2 with headers (RP2350) | 2 (1 spare) | In hand 11/07 | [SparkFun DEV-29127](https://www.sparkfun.com/raspberry-pi-pico-2-with-headers.html), $6.60 | Replaces the Pico H (sold out). Genuine board, headers pre-soldered. The firmware builds for it (`pio run -e pico2`). |
| 2 | X27.168 gauge stepper | 4–6 | In hand (Adafruit) | [Adafruit 2424](https://www.adafruit.com/product/2424), $9.95 | A red-line needle comes with each motor. Adafruit says about 600 steps over 315°; our config assumes 945. M2 measures it. May need wires soldered to its pins if they don't fit the breadboard. |
| 3 | L293D, DIP-16 (bare chips) | 1 pack of 6 | In hand 11/07 | [Virello 6 pcs (Amazon)](https://www.amazon.com/dp/B0GGRMCV9N) | Optional: an untested fallback for the TB6612, not needed for the build. When they arrive, check that the chips are marked **L293D**, not plain L293. The D has the built-in diodes the motor coils need. |
| 4 | TB6612FNG dual motor driver, headers soldered | 2 | In hand 11/07 | [SparkFun ROB-14450](https://www.sparkfun.com/sparkfun-motor-driver-dual-tb6612fng-with-headers.html), $14.50 | **The motor driver used:** one per motor. Headers come soldered, so no soldering needed. |
| 5 | Breadboards + jumper wires | 1 kit | In hand 11/07 | [HUAREW 830 + 400 kit (Amazon)](https://www.amazon.com/dp/B09VKYLYN7) | Enough for M2. Full v1 (2 drivers + Pico + OLED) may want a second 830-point board. |
| 6 | 1.3" I2C OLED, SH1106, 128×64 | 1 pack of 3 | In hand 11/07 | [3-pack (Amazon)](https://www.amazon.com/dp/B0FC1CNYRX) | Choose a **single-colour** (white or blue) option, not yellow/blue. The firmware defaults to SH1106. The pack also includes M/F jumpers. |
| 7 | 74AHCT125 quad level shifter (DIP-14) | 5 | In hand 11/04 | SN74AHCT125N 5-pack with sockets (Amazon), $11.29. Alt: [DigiKey SN74AHCT125N (TI)](https://www.digikey.com/en/products/detail/texas-instruments/SN74AHCT125N/375798), ~$0.76 | Adafruit 1787 was out of stock (2026-11-01). Make sure it says AHCT. **SN74HCT125N** (HCT) also works for this if AHCT is out. Only needed if the LEDs misbehave on 3.3 V data. If DigiKey shipping isn't worth it for one fallback part, skip it and order only if the ring test fails. |
| 8 | Micro-USB **data** cable, 6 ft | 1 | In hand 11/07 | [SparkFun CAB-10215](https://www.sparkfun.com/usb-micro-b-cable-6-foot.html), $6.50 | USB 2.0 A to micro-B. The Pico 2 doesn't come with a cable. Many old phone cables are charge-only, so use this one. |
| 9 | Resistor kit, 1/4 W metal film (525 pcs) | 1 | In hand 11/07 | [ELEGOO 17-value kit (Amazon)](https://www.amazon.com/dp/B072BL2VX1), ~$9 | SparkFun's kit was backordered (2026-11-01). Needed: one resistor for the LED ring's data line, anything from 300 to 500 Ω. Check that the listing's value chart has 330 Ω; if not, any kit with 330 or 470 Ω works. |
| 10 | Capacitor kit | 1 | In hand 11/07 | [SparkFun KIT-13698](https://www.sparkfun.com/products/13698), $11.50 | Includes 10 × 1000 µF (the LED ring's power capacitor; don't go bigger, since it charges from USB at plug-in) plus 0.1 µF decoupling caps. |
| 11 | WS2812B ring, 24 LEDs, 65.5 mm | 1 | In hand (Adafruit) | [Adafruit 1586](https://www.adafruit.com/product/1586), $16.95 | **Decided 2026-11-01: the ring for now.** Individual LEDs may come later, with the faceplate (M5). Comes with no wires attached: solder 3 wires (5 V, GND, data in) to its pads. That's a good first soldering job. |
| 12 | Multimeter with continuity beep | 1 | In hand 11/07 | AstroAI 2000-count manual-range (Amazon), $14.99. Alt: [AstroAI DM130B](https://www.astroai.com/digital-multimeter-4000-counts-dm130b/ap/1000857) | Used for every "check before powering" step in the wiring guides. |
| 13 | Soldering iron | 1 | In hand 11/04 | Pinecil (Amazon), $39.99. Alt: [Pinecil V2 (Ameridroid)](https://ameridroid.com/products/pinecil-v2-soldering-iron) | Needs a **USB-C PD charger with 20 V output** (a 45 W+ laptop charger works), which isn't included. Check that the listing includes a tip. Pine64's official US seller is its Amazon store; avoid third-party "V1" units, which are likely counterfeit. |
| 14 | Solder, 63/37 leaded, 0.031", 100 g | 1 | In hand 11/07 | Bought on Amazon instead (SparkFun's was $24.95). | Leaded is much easier for a beginner. Solder in a ventilated space and wash your hands afterward. |

## Not recommended

- **[Pico 2 W 2-pack (Amazon)](https://www.amazon.com/dp/B0DYD1YX8B)**: an unbranded "compatible" Pico 2 W clone. The listing doesn't state the USB connector, whether a cable is included, or who makes it, and the Wi-Fi isn't needed. The genuine board above costs about the same.
- **[HiLetgo L293D motor shield (Amazon)](https://www.amazon.com/dp/B01DG61YRM)**: an Arduino Uno-format shield. It doesn't plug into a Pico, and it routes the L293D inputs through a shift register, so the wiring and code would both be non-standard. The bare chips above are what the plan uses.

## Later (not now)

- **Individual LEDs instead of the ring** (the owner is considering this for the faceplate, M5): 24 × WS2812D-F5 5 mm through-hole addressable LEDs, placed in holes printed into the faceplate.

---

## Enclosure hardware: McMaster-Carr order (2026-11-16)


For the printed enclosure in `cad/`. The models are built around these exact inserts (`INSERTS` in `cad/plate.py`); `cad/housing.py` checks every screw length against its joint.

**Part numbers marked "McMaster table" were read from McMaster's own pages. The ones marked "check" come from third-party cross-reference listings or have no number yet: confirm the description on mcmaster.com before adding to the cart.**

### Fewer sizes (owner, 2026-12-07)

To cut the overbuy, two joints changed in the models:

- **Plate → tub is now M2:** the same insert and the same M2 × 5 socket head screw as the retainer, OLED and Pico, each sunk in a counterbore in the plate's front. **No M3 inserts or screws.**
- **The motors' M1.6 × 12 screws thread straight into the plate** (a Ø 1.4 pilot hole, about 2.4 mm of thread in ABS). **No M1.6 inserts.** Fit each motor once and leave it: the thread won't survive repeated removal. This hole has not been test-printed.

The order is now **two insert sizes (M2, M4) and three screws (M1.6 × 12, M2 × 5, M4 thumb screw)**, plus the M2 washers and the magnets.

### Pre-order check (2026-12-07)

The owner's ABS fit coupons (ring, OLED, motor, bezel) all fit and the full faceplate is printed, so this order is the next step.

- **Checked against the CAD:** every quantity below matches the models (4 motor screws, 19 M2 joints, 4 leg screws, 12 magnets), and `cad/housing.py` confirms every screw length reaches its insert without bottoming.
- **Not confirmed: the part numbers themselves.** McMaster's pages can't be read by an automated tool, and a search on 2026-12-07 found a third-party listing only for 94180A307 (it matched). **Read each description on mcmaster.com as it goes into the cart**; the "Use" and "Item" columns say what it must be.
- **Magnet picked 2026-12-10:** 5862K406 (see the Magnets table).
- **Not from McMaster, also needed:** thin CA glue for the magnets.
- **When it arrives, before the mounting plate is printed:** print `coupon_inserts` and `coupon_magnets` in ABS and try the real hardware in them. Those two fits are the only ones not yet tested.

### Prices and the Amazon option (2026-12-10)

Read from McMaster's pages on 2026-12-10, before shipping:

| Part | Pack | Price |
|---|---|---|
| M2 inserts 94180A307 | 100 | $22.63 |
| Magnets 5862K406 | 12 × $1.71 | $20.52 |
| M1.6 × 12 screws 91292A266 | 50 | $15.39 |
| M2 × 5 screws 91292A005 | 100 | $13.90 |
| M4 inserts 94180A353 | 50 | $12.79 |
| M4 × 12 thumb screws 96016A561 | 10 | $6.30 |
| M2 washers 93475A195 | 100 | $2.92 |
| **Total** | | **$94.45** |

To cut the cost (Amazon couldn't be read by an automated tool, so these are leads with **no price or count checked**):

- **Plug-in swaps, no CAD change:** M2 × 5 socket head (e.g. uxcell 100 pcs, B00XP4UXAU) and M1.6 × 12 socket head (e.g. DIN 912 A2 50 pcs, B00BNCN858). Check: 304/A2 stainless, hex socket cap head (not Torx, not flat/countersunk), length in the specs, not just the title.
- **Inserts from elsewhere:** possible, but generic M2 inserts are ~3.5 mm OD (McMaster's hole is 3.0), so `INSERTS` in `cad/plate.py` gets the real insert's hole size before `coupon_inserts` is printed.
- **Keep the magnets at McMaster:** Amazon has no 1/4″ × 0.1″ disc found, and a metric 6 × 2 / 6 × 3 changes the tight magnet stack (`MAG_D`, `MAG_T`) and needs `coupon_magnets` reprinted.
- **Washers are optional:** the Ø 3.8 socket head is fine on the OLED board without one.

### Heat-set inserts (brass, tapered, 8°)

| Use | Thread | Installed length | Hole (mouth) | Need | Pack | Part no. | Source |
|---|---|---|---|---|---|---|---|
| Ring retainer (4), OLED (4), Pico (4), plate → tub bosses (7) | M2 × 0.4 | 2.9 mm | 3 mm | 19 | 100 | **[94180A307](https://www.mcmaster.com/94180A307/)** | McMaster table |
| Leg pivots in the tub walls | M4 × 0.7 | 7.9 mm | 0.208″ (5.28 mm) | 4 | 50 | **[94180A353](https://www.mcmaster.com/94180A353/)** | McMaster table |

### Screws and washers

| Use | Item | Need | Part no. | Source |
|---|---|---|---|---|
| Motors (through the 9.63 mm ears, threading straight into the plate: no insert) | M1.6 × 0.35, **12 mm**, socket head, 18-8 stainless (head Ø 3, 1.5 mm hex) | 4 | [91292A266](https://www.mcmaster.com/91292A266/) | check (third-party listing) |
| Ring retainer (4), OLED (4), Pico (4), plate → tub (7) | M2 × 0.4, **5 mm**, **socket head** (head Ø 3.8 × 2.0 high: the plate's counterbores are cut for it), 18-8 stainless | 19 | [91292A005](https://www.mcmaster.com/91292A005/) | check (third-party cross-reference; head Ø 3.8) |
| OLED (under the screw heads) | M2 flat washer, 18-8, 2.2 ID × 5 OD | 4 | **[93475A195](https://www.mcmaster.com/93475A195/)** (pack of 100) | McMaster table |
| Legs | M4 × 0.7, **12 mm** thread, knurled thumb screw: 18-8 stainless shank, **acetal (plastic) head** Ø 13 × 5.5 mm; pick a head colour when ordering | 4 | **[96016A561](https://www.mcmaster.com/96016A561/)** (pack of 10) | McMaster page (2026-12-10) |

### Magnets (faceplate)

| Use | Item | Need | Part no. | Source |
|---|---|---|---|---|
| Faceplate ↔ mounting plate | Neodymium disc, **1/4″ OD × 0.1″ thick** (6.35 × 2.54 mm), N52, nickel plated, magnetised through the thickness, **plain back (no adhesive)**, 2.1 lbf | 12 | **[5862K406](https://www.mcmaster.com/5862K406/)** (sold each) | McMaster page (2026-12-10): the cheapest and strongest plain row in [the 1/4″ × 0.1″ list](https://www.mcmaster.com/products/magnets/neodymium-disc-magnets-2~~/od~1-4-1/thickness~0-1/) |

**Recommendation: plain, not adhesive-backed.** The pockets are press fits with a drop of CA glue, so the adhesive does nothing the glue doesn't. It also adds a layer of unknown thickness under each magnet: the face magnet already stands 0.34 mm proud of the face's back, so a thicker stack needs a deeper recess in the plate. And a soft adhesive layer lets the magnet rock in its pocket, which loosens how the face sits.

The one thing adhesive-backed ones would give you: McMaster sells them with the adhesive on a chosen pole. If all 12 had it on the same pole and every one went adhesive-first into its pocket, every pair would attract with no thought. The plain ones get the same result for free: glue the plate's six first, then set each face magnet on top of its partner (it flips itself the right way), dab glue in the face's pocket and press the face down over them.

If you do buy adhesive-backed ones, measure the adhesive layer and set `MAG_ADHESIVE_T` in `cad/plate.py` before printing.

**How they fit the 3 mm face** (`cad/plate.py`, 2026-11-17): the face pocket is 2.2 mm deep, leaving 0.8 mm of face in front of the magnet so it doesn't show. The magnet stands 0.34 mm out of the face's back, into a Ø 6.95 × 0.49 mm recess in the plate's front. The plate's magnet sits in a 2.9 mm blind pocket from the back, with 0.6 mm of plate in front. Magnet to magnet: 0.75 mm. Pockets are Ø 6.40 (magnet + 0.05); check the press fit with `coupon_magnets.step` first.

### Optional

- M4 flat washers under the thumb screws (4).
- Thin rubber strip or bumpers for the two leg bars.

### Not ordering

McMaster's heat-set installation tips (92160A…) are made for other irons; the Pinecil's own tip is enough.

