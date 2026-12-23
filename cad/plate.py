"""Mounting plate (part 1) + LED ring retainer + fit-test coupons.  CadQuery.

Run:   cad\\.venv\\Scripts\\python cad\\plate.py      -> STEP files in cad/out/

LAYOUT (owner, 2026-11-16: "ring from behind")
  The plate's FRONT is one flat plane; everything mounts on its BACK.
    - X27 motors: face against a shallow seat, 2 x M2 through the ears, from behind.
    - LED ring:   drops LEDs-first into a keyed pocket in the back. Each LED sits in
                  its own cell moulded into the plate (the plate is the light baffle)
                  and shines through a small aperture in the front skin. A flat
                  retainer ring screws on from behind and clamps the board.
    - OLED:       PCB front against the plate back, glass in a pocket, screen seen
                  through a window. 2 screws (top holes), 2 posts (bottom holes).
    - Faceplate:  sits on the flat front; two pins on ITS back drop into the round
                  hole + slot here.

PRINT: FRONT FACE DOWN on the bed. No supports, no bridges: every pocket, hole and
post opens or rises upward from the flat front. Layer 0.2 mm. PLA or PETG.

COORDINATES (docs/cad_brief.md section 2)
  X right, Y up, as the user sees the cluster; Z toward the viewer.
  XY origin = midpoint between the two shafts.  z = 0 = X27 motor face.
  Angles "CW" are clockwise from 12:00 in the front view.

Every dimension is a parameter below. [M] = measured part / manufacturer file,
[D] = design choice (change freely), [A] = assumption to confirm before printing.
"""
from math import sin, cos, tan, radians
from pathlib import Path

import cadquery as cq

OUT = Path(__file__).parent / "out"

# ------------------------------------------------------------------ layout [M]
FACE_X0, FACE_X1 = -125.04, 125.04      # faceplate.dxf BOUNDS
FACE_Y0, FACE_Y1 = -63.42, 71.10
SPEEDO = (-61.62, 0.0)                  # shaft centres
TACH = (61.62, 0.0)

# ------------------------------------------------------------------ Z stack
FACE_FRONT_Z = 6.0      # [M] faceplate front: 1 mm under the needle (z 7)
PLATE_FRONT_Z = 3.0     # [D] plate front = motor seat thickness. Face = 6 - 3 = 3 mm, uniform
PLATE_T = 4.0           # [D] plate thickness -> back at z = -1.0
PLATE_BACK_Z = PLATE_FRONT_Z - PLATE_T

# ------------------------------------------------------------------ outline
HOUSING_WALL = 3.0      # [A] housing wall the plate sits inside (housing not designed yet)
PLATE_FIT = 0.2         # [D] gap plate edge -> housing wall, per side
PLATE_INSET = HOUSING_WALL + PLATE_FIT
CORNER_R = 3.0          # [D]
FRONT_CHAMFER = 0.4     # [D] bed-side edge, hides elephant's foot

# ------------------------------------------------------------------ fasteners
HOLE_ALLOW = 0.25           # [D] FDM allowance added to clearance holes (dia)
# Heat-set inserts (owner 2026-11-16), McMaster-Carr brass tapered, 94180A series. From McMaster's table:
#   thread: (max hole dia at the mouth, installed length, part number). Every hole tapers 8 deg (included).
INSERTS = {
    "M2":   (3.00, 2.90, "94180A307"),      # ring retainer, OLED, Pico, and plate -> tub bosses (owner 2026-12-07)
    "M4":   (5.28, 7.90, "94180A353"),      # leg pivots in the tub walls  (0.208 in)
}
INSERT_TAPER = 8.0          # [M] included angle
INSERT_HOLE_ALLOW = 0.0     # [D] added to the mouth dia. Printed holes come out ~0.1 small, which suits heat-setting
EAR_LEN = 9.63              # [M] ears run the motor's depth (owner): M1.6 x 12 leaves 2.4 mm of thread in the plate
# The owner 2026-12-07, to buy fewer sizes: the motors' M1.6 screws cut their own thread in the plate (no insert),
# and the plate -> tub screws are the same M2 x 5 socket heads as everything else (were M3 flat heads).
MOTOR_PILOT_D = 1.4         # [D] modelled pilot for M1.6 x 0.35 in ABS; prints ~0.1 small -> ~1.3. NOT TESTED: an M2 won't pass the X27's ears
M2_HEAD_D, M2_HEAD_H = 3.8, 2.0     # [M] ISO 4762 socket head
BLIND_SKIN = 0.8            # [D] plate left in front of blind holes

# ------------------------------------------------------------------ X27 motor [M]
MOTOR_SEAT_D = 31.81 + 0.6  # [M]+[D] width across the ear flares + clearance; round recess
EAR_HOLE_PITCH = 27.0       # [M] ear holes 27 apart, on the body's horizontal centre line (ears at 3:00 / 9:00)
EAR_HOLE_D = 2.0            # [M]
SHAFT_D = 1.0               # [M]
HOLE_TOP_TO_SHAFT_BOTTOM = 7.0  # [M] the owner 2026-11-16: top edge of the ear holes -> bottom edge of the shaft
# The shaft is NOT at the body centre: it sits below the ear-hole line (flat at 12:00).
# The shaft is what's fixed (gauge centre), so the body, seat and ear holes sit ABOVE it by:
SHAFT_BELOW_HOLES = HOLE_TOP_TO_SHAFT_BOTTOM - EAR_HOLE_D / 2 - SHAFT_D / 2    # = 5.5, centre to centre
SHAFT_BOSS_HOLE_D = 2.0 + 0.6   # [M]+[D] clears the 2 mm boss (z 0..2)

# ------------------------------------------------------------------ LED ring [M]
RING_OD, RING_ID = 65.53, 52.32
RING_FIT = 0.25             # [D] pocket clearance per side
RING_BOARD_T = 1.6          # [A] board thickness (Adafruit 3.2 overall)
RING_LED_H = 1.6            # [A] LED height above the board
RING_PROUD = 0.1            # [D] board back stands this proud of the plate back, so the retainer clamps
LED_R = 29.21
LED_N, LED_FIRST_CW, LED_PITCH = 24, 7.5, 15.0
LED_BODY = 5.0
LED_CELL = LED_BODY + 1.2   # [D] square cell per LED: 0.6 per side. Was 0.3: the LEDs rubbed somewhere on the PLA coupon (owner 2026-12-04)
LED_HEADROOM = 0.25         # [D] gap LED top -> cell roof. Was 0.1, loosened with the cell: where it rubbed isn't known
LED_CELL_WALL_MIN = 0.6     # [D] least wall between two cells (at their inner corners): the light baffle
SHRINK_LEN = 140.0          # [D] coupon_shrink arm length: inside a 150 mm caliper
LED_APERTURE_D = 4.6        # [D] hole through the front skin; bigger than the face's LED hole so the face edge is the visible one
# Breakaway nubs on the ring's edge, checked against the printed coupon (owner 2026-11-17).
# (angle CW, slot width): the slot width is the finished width, clearance included.
NUB_SLOTS = ((7.5, 7.0), (187.5, 7.0),      # [M] big pair, top and bottom: 4.6 mm slots caught on both edges
             (97.5, 4.6), (277.5, 4.6))     # [M] smaller pair, 90 deg round from the big ones
NUB_PROUD = 1.7             # [A] how far a nub stands out from the ring's edge
NUB_FIT = 0.3               # [D] radial clearance beyond that
PAD_R = 31.59
PAD_ANGLES_CW = (75, 105, 225, 255, 285, 315)   # DOUT, DIN, GND, GND, +5V, +5V
PAD_RELIEF_D, PAD_RELIEF_DEPTH = 2.4, 1.0       # [D] room for a solder blob / wire stub on the LED side
DIN_ANGLE_CW = 105          # a dimple on the plate back marks Data In (the nubs alone allow 180 deg wrong)
RET_SCREW_R = 36.5          # [D] retainer screws
RET_SCREW_ANGLES_CW = (45, 135, 225, 315)
RET_ID, RET_OD, RET_T = 47.0, 79.0, 2.4         # [D] retainer ring
RET_WIRE_HOLE_D = 4.0       # [D] wire exit over each pad

# ------------------------------------------------------------------ OLED [M]
OLED_C = (0.0, 49.3)        # PCB centre
PCB_W, PCB_H, PCB_T = 35.6, 33.6, 1.2
SCREEN_W, SCREEN_H, SCREEN_CY = 34.4, 18.6, 1.2     # lit area, centre rel. PCB centre
# The glass sits 5.5 mm behind the face front, so the window walls (plate and face) open out from the
# glass, per side, by the angle off straight-on at which that edge must not hide the screen. 0 = straight.
OLED_VIEW_TOP = 25.0        # [D] looking down from above: the top edge is the one that hides the screen
OLED_VIEW_SIDE = 15.0       # [D] left / right. More than ~17 would run the window into the gauge bezels
OLED_VIEW_BOTTOM = 0.0      # [D] nobody looks up at it from below the desk; also keeps clear of the bezels
GLASS_Y0, GLASS_Y1 = -12.42, 10.5                   # screen + lower frame, rel. PCB centre
GLASS_W, GLASS_H = 34.4, 1.5
GLASS_FIT = 0.4             # [D] per side. Was 0.3: the printed coupon just barely didn't take the glass (owner 2026-11-16)
GLASS_HEADROOM = 0.2        # [D] glass front -> pocket floor
HDR_W, HDR_Y = 7.62 + 3.4, 13.8                     # [M]+[D] header solder joints (front side), relief width
OLED_HOLES = (15.25, 14.25)                         # +-x, +-y
OLED_POST_D, OLED_POST_H = 2.6, 3.0                 # [D] posts through the two bottom holes (Ø3.0). Was 2.8: only 0.1/side, the tightest fit on the OLED
OLED_CLAMP_X, OLED_CLAMP_DROP = 9.0, 1.75           # [D] optional screw+washer clamps below the PCB edge

# ------------------------------------------------------------------ face + housing interface [D]
FACE_PIN_D = 4.0
FACE_PIN_FIT = 0.15         # per side
FACE_PIN_XY = (105.0, -48.0)    # round hole at (-x, y), slot at (+x, y)
FACE_SLOT_EXTRA = 2.0       # slot length beyond the pin, along X (takes up print shrinkage)
FACE_PIN_LEN = 3.5          # pin length on the face's back (plate is 4 thick)
# Magnets hold the face on (owner 2026-11-16): press fit + a drop of glue. One in the face, one in the plate, per spot.
MAG_D, MAG_T = 6.35, 2.54   # [M] McMaster neodymium disc, 1/4" OD x 0.1" thick (owner 2026-11-17)
MAG_ADHESIVE_T = 0.0        # [A] set to the adhesive layer's thickness if adhesive-backed magnets are used
MAG_STACK = MAG_T + MAG_ADHESIVE_T
MAG_PRESS = 0.05            # [D] pocket dia = MAG_D + this. Tune with coupon_magnets (press fit)
MAG_PLATE_SKIN = 0.6        # [D] plate left in front of its magnet (pocket is blind, from the back: can't pull out)
MAG_FACE_SKIN = 0.8         # [D] face left in front of its magnet (4 layers: the magnet doesn't show)
# The 3 mm face can't hold a 2.54 mm magnet under 0.8 mm of skin, so the face magnet stands a little
# proud of the face's back and drops into a shallow clearance recess in the plate's front.
MAG_FACE_POCKET = min(MAG_STACK + 0.1, (FACE_FRONT_Z - PLATE_FRONT_Z) - MAG_FACE_SKIN)
MAG_PROUD = max(0.0, MAG_STACK - MAG_FACE_POCKET)   # face magnet out of the face's back
MAG_RECESS_D = MAG_D + 0.6  # [D] plate-front recess that takes the proud face magnet
MAG_RECESS = MAG_PROUD + 0.15 if MAG_PROUD > 0 else 0.0
MAG_PLATE_TOP = PLATE_FRONT_Z - MAG_RECESS - MAG_PLATE_SKIN     # bottom of the plate's pocket (toward the front)
assert MAG_PLATE_TOP - PLATE_BACK_Z >= MAG_STACK + 0.05, "plate too thin for the magnet"
MAG_GAP = (PLATE_FRONT_Z - MAG_PROUD) - MAG_PLATE_TOP          # magnet to magnet, through plastic and air
MAG_XY = [(-100.0, 60.0), (100.0, 60.0), (-88.0, -54.0), (88.0, -54.0), (0.0, 28.0), (0.0, -40.0)]
MOUNT_D = 2.0 + HOLE_ALLOW + 0.15   # M2 clearance
MOUNT_CBORE_D = M2_HEAD_D + 0.5     # [D] counterbore on the FRONT for the M2 socket head...
MOUNT_CBORE_DEPTH = M2_HEAD_H + 0.2 # [D] ...deep enough that the face lies flat over it
MOUNT_UNDER_HEAD = PLATE_T - MOUNT_CBORE_DEPTH      # plate left under the screw head
assert MOUNT_UNDER_HEAD >= 1.6, "too little plate under the tub screws' heads"
MOUNT_EDGE = 6.0            # [D] hole centres from the plate edge; the tub's bosses follow (housing.py)
MOUNT_TOP_X = 34.0


# ================================================================== helpers
def insert_hole(entry, direction, thread, depth):
    """Tapered hole for a heat-set insert: widest at `entry` (x, y, z), narrowing along `direction`."""
    d = INSERTS[thread][0] + INSERT_HOLE_ALLOW
    e, n = cq.Vector(*entry), cq.Vector(*direction)
    k = tan(radians(INSERT_TAPER / 2))
    back = 0.05                             # start just outside the surface so the cut is clean
    return cq.Workplane("XY").newObject([cq.Solid.makeCone(
        d / 2 + back * k, d / 2 - depth * k, depth + back, e - n * back, n)])


def polar(c, r, a_cw):
    a = radians(a_cw)
    return (c[0] + r * sin(a), c[1] + r * cos(a))


def cyl(xy, d, z0, z1):
    return cq.Workplane("XY").workplane(offset=z0).center(*xy).circle(d / 2).extrude(z1 - z0)


def tube(xy, d_in, d_out, z0, z1):
    return (cq.Workplane("XY").workplane(offset=z0).center(*xy)
            .circle(d_out / 2).circle(d_in / 2).extrude(z1 - z0))


def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def radial_box(c, r0, r1, w, a_cw, z0, z1):
    """Box spanning r0..r1 radially, w wide tangentially, at a_cw about c."""
    b = box(-w / 2, w / 2, r0, r1, z0, z1).rotate((0, 0, 0), (0, 0, 1), -a_cw)
    return b.translate((c[0], c[1], 0))


def frustum(x0, x1, y0, y1, z0, z1, m0, m1):
    """Rectangular hole x0..x1, y0..y1 grown per side by m0 = (left, right, bottom, top) at z0 and m1 at z1."""
    def wire(z, m):
        pts = [(x0 - m[0], y0 - m[2]), (x1 + m[1], y0 - m[2]), (x1 + m[1], y1 + m[3]), (x0 - m[0], y1 + m[3])]
        return cq.Wire.makePolygon([cq.Vector(x, y, z) for x, y in pts], close=True)
    return cq.Workplane("XY").newObject([cq.Solid.makeLoft([wire(z0, m0), wire(z1, m1)])])


def oled_margin(z):
    """Window margins (left, right, bottom, top) around the lit area at height z."""
    h = max(0.0, z - GLASS_FLOOR_Z)
    side = GLASS_FIT + h * tan(radians(OLED_VIEW_SIDE))
    return (side, side, GLASS_FIT + h * tan(radians(OLED_VIEW_BOTTOM)), GLASS_FIT + h * tan(radians(OLED_VIEW_TOP)))


def oled_window(z0, z1, lip):
    """Cutter for the OLED window between z0 and z1 (plate and face share it). lip shrinks it per side."""
    ox, oy = OLED_C
    return frustum(ox - SCREEN_W / 2, ox + SCREEN_W / 2,
                   oy + SCREEN_CY - SCREEN_H / 2, oy + SCREEN_CY + SCREEN_H / 2,
                   z0, z1, [m - lip for m in oled_margin(z0)], [m - lip for m in oled_margin(z1)])


# ================================================================== plate
X0, X1 = FACE_X0 + PLATE_INSET, FACE_X1 - PLATE_INSET
Y0, Y1 = FACE_Y0 + PLATE_INSET, FACE_Y1 - PLATE_INSET
ZB, ZF = PLATE_BACK_Z, PLATE_FRONT_Z
BLIND_Z = ZF - BLIND_SKIN
EPS = 0.01

RING_FLOOR_Z = ZB + RING_BOARD_T - RING_PROUD          # board's LED side lands here
CELL_ROOF_Z = RING_FLOOR_Z + RING_LED_H + LED_HEADROOM
GLASS_FLOOR_Z = ZB + GLASS_H + GLASS_HEADROOM
assert ZF - CELL_ROOF_Z >= 0.6, "front skin over the LED cells is too thin"
_cell_wall = 2 * (LED_R - LED_CELL / 2) * tan(radians(LED_PITCH / 2)) - LED_CELL
assert _cell_wall >= LED_CELL_WALL_MIN, f"wall between LED cells is {_cell_wall:.2f} mm"
assert LED_R - LED_CELL / 2 >= RING_ID / 2 - RING_FIT and LED_R + LED_CELL / 2 <= RING_OD / 2 + RING_FIT, "LED cells wider than the ring pocket"
assert ZF - GLASS_FLOOR_Z >= 0.8, "front skin at the OLED is too thin"
assert ZB <= 0 < ZF, "motor seat (z=0) must lie inside the plate"
assert FACE_FRONT_Z - ZF >= 1.2, "no room left for the faceplate"
assert SHAFT_BELOW_HOLES + MOTOR_SEAT_D / 2 + 1.2 <= RING_ID / 2 - RING_FIT, "motor seat runs into the ring pocket"
assert SHAFT_BELOW_HOLES + MOTOR_SEAT_D / 2 <= RET_ID / 2, "retainer ring overlaps the motor"


def build_plate():
    p = (cq.Workplane("XY").workplane(offset=ZB)
         .center((X0 + X1) / 2, (Y0 + Y1) / 2).rect(X1 - X0, Y1 - Y0).extrude(PLATE_T)
         .edges("|Z").fillet(CORNER_R)
         .faces(">Z").edges().chamfer(FRONT_CHAMFER))

    ox, oy = OLED_C
    # OLED posts (bottom holes), rising from the back
    for sx in (-1, 1):
        p = p.union(cyl((ox + sx * OLED_HOLES[0], oy - OLED_HOLES[1]), OLED_POST_D, ZB - OLED_POST_H, ZB + EPS))

    cuts = []

    # ---- motors: seat recess (z=0), shaft-boss hole, two ear screws
    for c in (SPEEDO, TACH):
        body = (c[0], c[1] + SHAFT_BELOW_HOLES)      # body centre = midpoint of the ear holes
        if ZB < 0:
            cuts.append(cyl(body, MOTOR_SEAT_D, ZB - EPS, 0))
        cuts.append(cyl(c, SHAFT_BOSS_HOLE_D, ZB - EPS, ZF + EPS))
        for sx in (-1, 1):
            cuts.append(cyl((body[0] + sx * EAR_HOLE_PITCH / 2, body[1]), MOTOR_PILOT_D, -EPS, ZF + EPS))

    # ---- LED ring: board pocket, nub notches, LED cells, apertures, pad reliefs
    cuts.append(tube(TACH, RING_ID - 2 * RING_FIT, RING_OD + 2 * RING_FIT, ZB - EPS, RING_FLOOR_Z))
    for a, w in NUB_SLOTS:
        cuts.append(radial_box(TACH, RING_OD / 2 - 0.5, RING_OD / 2 + NUB_PROUD + NUB_FIT,
                               w, a, ZB - EPS, RING_FLOOR_Z))
    for n in range(LED_N):
        a = LED_FIRST_CW + n * LED_PITCH
        cuts.append(radial_box(TACH, LED_R - LED_CELL / 2, LED_R + LED_CELL / 2, LED_CELL, a,
                               RING_FLOOR_Z - EPS, CELL_ROOF_Z))
        cuts.append(cyl(polar(TACH, LED_R, a), LED_APERTURE_D, CELL_ROOF_Z - EPS, ZF + EPS))
    for a in PAD_ANGLES_CW:
        cuts.append(cyl(polar(TACH, PAD_R, a), PAD_RELIEF_D, RING_FLOOR_Z - EPS, RING_FLOOR_Z + PAD_RELIEF_DEPTH))
    for a in RET_SCREW_ANGLES_CW:
        cuts.append(insert_hole((*polar(TACH, RET_SCREW_R, a), ZB), (0, 0, 1), "M2", PLATE_T + EPS))
    cuts.append(cyl(polar(TACH, RET_OD / 2 + 3.0, DIN_ANGLE_CW), 2.0, ZB - EPS, ZB + 0.6))   # "Data In" mark

    # ---- OLED: window, glass pocket, header-joint relief, top screws, clamp screws
    cuts.append(oled_window(GLASS_FLOOR_Z - EPS, ZF + EPS, 0.0))
    cuts.append(box(ox - GLASS_W / 2 - GLASS_FIT, ox + GLASS_W / 2 + GLASS_FIT,
                    oy + GLASS_Y0 - GLASS_FIT, oy + GLASS_Y1 + GLASS_FIT, ZB - EPS, GLASS_FLOOR_Z))
    cuts.append(box(ox - HDR_W / 2, ox + HDR_W / 2, oy + GLASS_Y1, oy + HDR_Y + 2.5, ZB - EPS, GLASS_FLOOR_Z))
    for sx in (-1, 1):
        cuts.append(insert_hole((ox + sx * OLED_HOLES[0], oy + OLED_HOLES[1], ZB), (0, 0, 1), "M2", PLATE_T + EPS))
        cuts.append(insert_hole((ox + sx * OLED_CLAMP_X, oy - PCB_H / 2 - OLED_CLAMP_DROP, ZB), (0, 0, 1), "M2", PLATE_T + EPS))

    # ---- faceplate locating: round hole (speedo side) + slot (tach side)
    d = FACE_PIN_D + 2 * FACE_PIN_FIT
    fx, fy = FACE_PIN_XY
    cuts.append(cyl((-fx, fy), d, ZB - EPS, ZF + EPS))
    cuts.append(cq.Workplane("XY").workplane(offset=ZB - EPS).center(fx, fy)
                .slot2D(d + FACE_SLOT_EXTRA, d).extrude(PLATE_T + 2 * EPS))

    # ---- magnets for the faceplate: blind pockets from the back, magnet pressed to the bottom
    for xy in MAG_XY:
        cuts.append(cyl(xy, MAG_D + MAG_PRESS, ZB - EPS, MAG_PLATE_TOP))
        if MAG_RECESS > 0:
            cuts.append(cyl(xy, MAG_RECESS_D, ZF - MAG_RECESS, ZF + EPS))

    # ---- screws into the tub's bosses, from the front: M2 socket heads sunk in counterbores
    # (bed side; the counterbore's roof is a 1 mm wide ring around the screw hole, which bridges)
    for xy in mount_points():
        cuts.append(cyl(xy, MOUNT_D, ZB - EPS, ZF + EPS))
        cuts.append(cyl(xy, MOUNT_CBORE_D, ZF - MOUNT_CBORE_DEPTH, ZF + EPS))

    for c in cuts:
        p = p.cut(c)
    return p.clean()


def mount_points():
    e = MOUNT_EDGE
    return [(X0 + e, Y0 + e), (X1 - e, Y0 + e), (X0 + e, Y1 - e), (X1 - e, Y1 - e),
            (0.0, Y0 + e), (-MOUNT_TOP_X, Y1 - e), (MOUNT_TOP_X, Y1 - e)]


def build_retainer():
    """Flat ring, screws on from behind and clamps the LED ring. Print flat, either face down."""
    z1 = ZB
    z0 = ZB - RET_T
    r = tube(TACH, RET_ID, RET_OD, z0, z1)
    for a in RET_SCREW_ANGLES_CW:
        r = r.cut(cyl(polar(TACH, RET_SCREW_R, a), 2.0 + HOLE_ALLOW + 0.15, z0 - EPS, z1 + EPS))
    for a in PAD_ANGLES_CW:
        r = r.cut(cyl(polar(TACH, PAD_R, a), RET_WIRE_HOLE_D, z0 - EPS, z1 + EPS))
    return r.clean()


def coupon(plate, kind):
    """Small cut-outs of the real plate, for fit checks before the long print."""
    z0, z1 = ZB - OLED_POST_H - 1, ZF + 1
    if kind == "motor":     # motor seat + ear screws (speedo side)
        tool = cyl((SPEEDO[0], SPEEDO[1] + SHAFT_BELOW_HOLES), 38.0, z0, z1)
    elif kind == "ring":    # ring pocket, cells, retainer screws, and the tach motor seat
        tool = cyl(TACH, RET_OD + 4.0, z0, z1)
    elif kind == "oled":
        ox, oy = OLED_C
        tool = box(ox - PCB_W / 2 - 4, ox + PCB_W / 2 + 4, oy - PCB_H / 2 - 6, Y1, z0, z1)
    elif kind == "inserts":
        # practice piece for heat-setting: two M2 holes in 3 mm (like the motor seat), two in 4 mm (everything else)
        c = box(0, 36, 0, 12, 0, 4).cut(box(-1, 18, -1, 13, 3, 5))
        for x in (5, 13, 23, 31):
            c = c.cut(insert_hole((x, 6, 3.0 if x < 18 else 4.0), (0, 0, -1), "M2", 4.5))   # mouth on the top face
        return c.clean()
    elif kind == "shrink":
        # L-shaped ruler for the slicer's shrinkage setting: both arms are SHRINK_LEN long, outside to outside.
        # Lay it with the arms along the bed's X and Y. The notch marks the X arm's end.
        c = box(0, SHRINK_LEN, 0, 10, 0, 3).union(box(0, 10, 0, SHRINK_LEN, 0, 3))
        return c.cut(cyl((SHRINK_LEN - 5, 10), 3.0, -1, 4)).clean()
    else:
        raise ValueError(kind)
    return plate.intersect(tool).clean()


def main():
    OUT.mkdir(exist_ok=True)
    plate = build_plate()
    parts = {
        "mounting_plate": plate,
        "ring_retainer": build_retainer(),
        "coupon_motor": coupon(plate, "motor"),
        "coupon_ring": coupon(plate, "ring"),
        "coupon_oled": coupon(plate, "oled"),
        "coupon_inserts": coupon(plate, "inserts"),
        "coupon_shrink": coupon(plate, "shrink"),
    }
    for name, part in parts.items():
        solid = part.val()
        assert solid.isValid(), name
        cq.exporters.export(part, str(OUT / f"{name}.step"))
        bb = solid.BoundingBox()
        print(f"{name:16s} {bb.xlen:7.2f} x {bb.ylen:7.2f} x {bb.zlen:5.2f} mm   "
              f"{solid.Volume() / 1000:6.1f} cm3   solids={len(part.solids().vals())}")
    print(f"plate z {ZB:+.2f}..{ZF:+.2f} | ring floor {RING_FLOOR_Z:+.2f} | cell roof {CELL_ROOF_Z:+.2f} "
          f"(skin {ZF - CELL_ROOF_Z:.2f}) | OLED glass front {GLASS_FLOOR_Z - GLASS_HEADROOM:+.2f} "
          f"({FACE_FRONT_Z - GLASS_FLOOR_Z + GLASS_HEADROOM:.1f} mm behind the face front)")
    return parts


if __name__ == "__main__":
    main()
