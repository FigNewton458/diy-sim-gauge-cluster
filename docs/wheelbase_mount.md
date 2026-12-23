# Wheelbase mount: Fanatec GT DD Pro (started 2026-12-09)

The owner (2026-12-09): design a second set of legs that mounts the cluster on a **Fanatec Gran Turismo DD Pro** wheel base, using the base's rails. The desk legs stay as they are. This doc collects what is known and what still has to be measured before any CAD.

## 1. The base, from Fanatec's Hard-Mount Planner

Source: **Fanatec "CSL DD Hard-Mount Planner" v01**, [on Fanatec's site](https://fanatec.com/media/pdf/ca/d7/fc/CSL-DD_Hard-Mount-Planner_01.pdf). It is Fanatec's document, so it isn't included in public copies. It is drawn for the CSL DD; Fanatec says the GT DD Pro has the same "T-nut rail system on sides and bottom" and ships with 4 T-nuts for it ([GT DD Pro listing](https://fanatec.com/us-en/detail/index/sArticle/1466)).

**How the numbers were read (2026-12-09):** page 2 is drawn 1:1, and its vector lines were read directly. Page 1 isn't to scale, so its views were calibrated against their own labels: the front view measures 160.0 × 160.0 mm, and the side view's two rails come out 70 mm apart, both matching Fanatec's labels. **Labelled** = printed on the drawing; **scaled** = read from the geometry, good to about ±1 mm.

Axes: **x** across the base (0 = centreline), **y** up from the bottom face, **z** back from the quick-release tip.

| Item | Value | How |
|---|---|---|
| Body cross-section | **160 × 160 mm**, 45° chamfered corners | Labelled; page 2 underside measures 159.2 wide |
| Overall length including the quick release | **169 mm** | Labelled (the side view scales to 167.9) |
| Body length without the quick release | ~145 mm (the front face is ~23 mm behind the QR tip) | Scaled; **measure (A1)** |
| Shaft centre | **x = 0, y = 85.0 mm** (5.0 mm above the body's centre) | Scaled, front view |
| Front-face accessory holes ("not for hard-mounting") | 4 holes, 55.9 mm across × 100.5 mm high, centred on the shaft height | Scaled |
| Corner screws on the front face | 108.9 × 110.0 mm pattern, centred on the body | Scaled |
| Top face | Cooling fins across it: **nothing to clamp to on top** | Front view |
| **Side rails** | **Two per side, 70 mm apart:** upper at y ≈ 118 mm (33 mm above the shaft, 42 mm below the top), lower at y ≈ 47.5 mm | Labelled spacing; heights scaled |
| Side rail lengths | Upper **79 mm**, starting ~20 mm behind the front face; lower **63 mm**, starting ~19 mm further back | Labelled lengths; positions scaled |
| **Underside rails** | **Three, 40 mm apart** (x = −40, 0, +40), **79 mm** long | Labelled; page 2 measures 79.99 between the outer two |
| Underside suggested T-nut positions | 63.9 mm apart along the rail, ~7.8 mm in from each end of the rail section | Page 2, 1:1 |
| Slot opening at the surface | About 7–7.6 mm (lines at 11.2 mm may be an edge chamfer) | Scaled, both pages; **measure (B2)**, likely an 8 mm slot |
| Hard-mount bolts | M6, 10 mm + the thickness clamped | Planner page 1 and [Fanatec](https://fanatec.com//eu/en/explorer/products/pedals/bolts-to-mount-csl-dd-gt-dd-pro-csl-pedals/) |
| Included T-nuts | 4 × M6 | [Fanatec CSL DD page](https://fanatec.com/au-en/csl-dd-5-nm) |
| T-nut size | **18 × 18 × 8 mm**, M6 | Two independent but unverified sources: a Fanatec forum post and a printable copy ([MakerWorld 186227](https://makerworld.com/models/186227)), both search snippets only; **measure (C)** |
| Underside centre channel | Reported deeper than the outer two | Forum, snippet only |

**What this means for the mount:**
- The **upper side rails** are the obvious anchors: one each side, 33 mm above the shaft, so the bracket rises from them past the top fins.
- The **front face is off limits** by Fanatec's own warning, and the wheel turns in front of it.
- **Your "rails on each corner":** the drawing shows the 45° corners as chamfers with screw-capped ends, and the rails on the flat sides and bottom. Check that against the base (B1).

**Prior work by others:** nobody we found has published a dash, screen or gauge mount that clamps to these rails with dimensions. Close relatives: a VoCore 5″ dash for the CSL DD / GT DD Pro on Thingiverse ("adjustable magnet bracket", [mirror](https://3dgo.app/models/thingiverse/5429126)), VoCore 6.8″ mounts on MakerWorld, and a Playseat adapter that bolts M6 into the rails ([MakerWorld 3472447](https://makerworld.com/en/models/3472447)). The model sites refused automated downloads, so none of their files were measured. A paid, caliper-measured STEP of the GT DD Pro is on [CGTrader](https://www.cgtrader.com/3d-models/electronics/other/fanatec-gt-dd-pro-wheelbase) (not bought).

## 2. Measurements still needed (owner, calipers)

Use calipers to 0.1 mm. "Front" is the quick-release end. Section 1 already covers the outer size, the rail positions and the shaft height; these check them and add what the drawing can't show.

### A. Body
1. Front face of the body to its rear face, without the quick release (drawing: ~145 mm).
2. Shaft centre above the bottom face (drawing: 85 mm). A quick check that the drawing applies to your GT DD Pro.
3. Height of the top fins above the flat they stand on, and what sits on the **top and rear faces** (power and USB connectors, cables), with their distance from the front face.

### B. Upper side rails (one side is enough if both look alike; photograph one end-on with the calipers in the shot)
1. Confirm: two rails on each side, three underneath, none on the 45° corners.
2. **Profile:** slot opening at the surface; width inside, under the lips; lip thickness; total depth; any chamfer at the mouth.
3. Is the inside a T (square) or a dovetail (angled)? The angle if angled.
4. Rail centre below the top face (drawing: ~42 mm).
5. Where the upper rail starts and ends, measured from the front face (drawing: ~20 mm to ~99 mm). Is each end open (a T-nut slides in) or closed (it has to drop or turn in from the face)?
6. Is anything already in the upper side rails (the table clamp, the cockpit mount)?

### C. One of the included T-nuts
Length, width, thickness and thread (expected 18 × 18 × 8, M6). Can it twist into the slot from the face, or only slide in from an end?

### D. Wheel and sightline (sets where the cluster can sit)
1. Which wheel you'll use, and its rim outside diameter.
2. Front face of the base to the front plane of the rim, with the wheel on.
3. Shaft centre up to the inside edge of the rim at 12 o'clock, and to the top of the rim.
4. From your seat: should the cluster sit **above** the rim, or be **seen through** the wheel's upper opening? If through it, that opening's height and width.

### E. How the base is mounted now
Table clamp, cockpit plate or bolted down; which rails it uses; how much room is above the base (desk shelf, monitor).

## 3. Proposed approach (to confirm once measured)

- **The tub stays the same.** It already has four M4 heat-set inserts in its side walls (the desk-leg pivots, `cad/housing.py`). The wheelbase bracket screws to those, so swapping between desk legs and the wheelbase mount is four thumb screws.
- **On the base side:** two uprights, one on each **upper side rail**, each held by two M6 screws into T-nuts. The 4 included T-nuts are probably taken by the hard mount, so spare M6 slot nuts go on the McMaster order once the profile is known (C).
- **Force feedback shakes the base**, so the bracket must hold the cluster without rattling or creeping. That means a clamp that bears on the rail faces, plus the tub tilt locked by a screw, not by friction like the desk legs. Whether FFB vibration makes the X27s skip steps is untested; a skipped step shifts the needle until the next homing.
- **Printing:** ABS like everything else; the bracket must fit the 256 mm bed. The tub is 250.1 mm wide and the base 160 mm, so each upright steps outward about 45 mm from the base side to the tub wall.
