"""Housing (part 3): one-piece tub + two identical U-shaped legs.  CadQuery.

Run:   cad\\.venv\\Scripts\\python cad\\housing.py      -> STEP files in cad/out/

TUB
  An open-fronted box with the faceplate's outline. The mounting plate drops into its mouth
  (0.2 mm gap all round), rests on seven bosses and is held by M2 socket head screws (sunk in counterbores) from the
  FRONT into heat-set inserts in the bosses. The plate's front ends up flush with the tub's rim,
  so the faceplate lies on both and hides the screws. Closed everywhere except one cable hole in
  the back. Inside, on the back wall: posts for the Pico 2, a cable-tie anchor by the hole, and
  free wall for the breadboard (its adhesive backing).
  PRINT: back wall down, mouth up. No supports (the four side holes are 5.6 mm, horizontal).

LEGS (owner 2026-11-16: front and rear U legs, M4 thumb screws)
  Each leg is a U: two arms outside the tub's side walls joined by a bar that rests on the desk.
  Each arm pivots on an M4 thumb screw into a heat-set insert in the side wall. Front and rear
  legs are the same part. Set the two leg angles to choose height and tilt, then tighten.
  PRINT: lying flat (the U in the bed plane), turned ~45 deg on the bed: it is 261 mm wide.
"""
from math import sin, cos, acos, radians, degrees
from pathlib import Path
import sys

import cadquery as cq

sys.path.insert(0, str(Path(__file__).parent))
import plate as P
from plate import cyl, box

OUT = P.OUT
EPS = 0.01

# ------------------------------------------------------------------ tub
WALL = P.HOUSING_WALL       # 3.0 side walls (the plate was sized for this)
BACK_T = 3.0                # [D] back wall
INTERIOR_DEPTH = 50.0       # [A] clear depth behind the plate: breadboard + boards + jumper plugs. Change freely
CORNER_R = 6.0              # [D] same as the faceplate
RIM_CHAMFER = 0.4           # [D] front outer edge: a fine shadow line where the face meets the tub
BACK_CHAMFER = 1.0          # [D] back outer edge (bed side)
BOSS_D = 9.0                # [D] plate bosses
BOSS_WEB_REACH = 9.0        # [D] bosses this close to a wall are tied to it
# Heat-set inserts: sizes and part numbers are in plate.INSERTS (McMaster 94180A307 for M2: plate bosses and Pico;
# 94180A353 for M4). Holes are tapered 8 deg, mouth where the insert goes in.
BOSS_HOLE_DEPTH = P.INSERTS["M2"][1] + 1.0  # [D] insert length + room for displaced plastic and the screw's tip
CABLE_HOLE = (14.0, 9.0)    # [A] obround, passes a micro-USB plug. Measure your plug's moulding
CABLE_XY = (0.0, -42.0)
PRY_NOTCH_W, PRY_NOTCH_DEPTH = 16.0, 1.2    # [D] fingernail notch under the face, top centre

# Pico 2 on the back wall (datasheet: 51 x 21, holes 47.0 x 11.4, dia 2.1): USB end toward the cable hole
PICO_C = (-72.0, -40.0)
PICO_HOLES = (47.0, 11.4)
PICO_POST_D, PICO_POST_H = 6.5, 4.0         # [D] posts take the same M2 insert as the plate (M2 x 5 screws)

# ------------------------------------------------------------------ legs
PIVOT_Y = -38.0             # [D] pivots this high on the side walls (bottom wall is at y -63.42)
PIVOT_Z_FRONT = -9.0        # [D]
PIVOT_Z_REAR = -45.0        # [D]
PILASTER = (14.0, 6.0)      # [D] thickening inside the side wall at each pivot: along y, inward
LEG_L = 48.0                # [D] pivot to the centre of the desk bar
ARM_T, ARM_W = 5.0, 12.0    # [D] arm: thickness beside the tub, width in the swing plane
ARM_GAP = 0.4               # [D] arm to side wall, per side (the thumb screws pull it in)
ARM_TOP = 8.0               # [D] arm above the pivot
BAR = 12.0                  # [D] desk bar, octagonal section
BAR_CHAMFER = 3.5
M4_CLEAR_D = 4.0 + 0.5        # leg arm hole for the M4 x 12 thumb screw (5.0 arm + 0.4 gap -> 6.6 mm in the insert)

ZF, ZB = P.ZF, P.ZB
Z_FLOOR = ZB - INTERIOR_DEPTH       # inside of the back wall
Z_BACK = Z_FLOOR - BACK_T
X0, X1, Y0, Y1 = P.FACE_X0, P.FACE_X1, P.FACE_Y0, P.FACE_Y1
PIVOTS = {"front": PIVOT_Z_FRONT, "rear": PIVOT_Z_REAR}


def xcyl(x0, x1, y, z, d):
    """Cylinder along X."""
    return cq.Workplane("YZ").workplane(offset=x0).center(y, z).circle(d / 2).extrude(x1 - x0)


def _block(inset, z0, z1, r):
    return (cq.Workplane("XY").workplane(offset=z0).center((X0 + X1) / 2, (Y0 + Y1) / 2)
            .rect(X1 - X0 - 2 * inset, Y1 - Y0 - 2 * inset).extrude(z1 - z0).edges("|Z").fillet(r))


def build_tub():
    tub = _block(0, Z_BACK, ZF, CORNER_R)
    tub = tub.faces(">Z").edges().chamfer(RIM_CHAMFER).faces("<Z").edges().chamfer(BACK_CHAMFER)
    cavity = _block(WALL, Z_FLOOR, ZF + 1, CORNER_R - WALL)
    tub = tub.cut(cavity)

    xi0, xi1, yi0, yi1 = X0 + WALL, X1 - WALL, Y0 + WALL, Y1 - WALL
    add = None

    def plus(s):
        nonlocal add
        add = s if add is None else add.union(s)

    # ---- plate bosses, tied to the nearest wall(s); tops at the plate's back
    r = BOSS_D / 2
    for x, y in P.mount_points():
        plus(cyl((x, y), BOSS_D, Z_FLOOR - EPS, ZB))
        if x - xi0 < BOSS_WEB_REACH:
            plus(box(xi0 - EPS, x, y - r, y + r, Z_FLOOR - EPS, ZB))
        if xi1 - x < BOSS_WEB_REACH:
            plus(box(x, xi1 + EPS, y - r, y + r, Z_FLOOR - EPS, ZB))
        if y - yi0 < BOSS_WEB_REACH:
            plus(box(x - r, x + r, yi0 - EPS, y, Z_FLOOR - EPS, ZB))
        if yi1 - y < BOSS_WEB_REACH:
            plus(box(x - r, x + r, y, yi1 + EPS, Z_FLOOR - EPS, ZB))
    # ---- pivot pilasters on the side walls
    for zp in PIVOTS.values():
        for x0, x1 in ((xi0 - EPS, xi0 + PILASTER[1]), (xi1 - PILASTER[1], xi1 + EPS)):
            plus(box(x0, x1, PIVOT_Y - PILASTER[0] / 2, PIVOT_Y + PILASTER[0] / 2, Z_FLOOR - EPS, zp + PILASTER[0] / 2))
    # ---- Pico posts and the cable-tie anchor on the back wall
    for sx in (-1, 1):
        for sy in (-1, 1):
            plus(cyl((PICO_C[0] + sx * PICO_HOLES[0] / 2, PICO_C[1] + sy * PICO_HOLES[1] / 2),
                     PICO_POST_D, Z_FLOOR - EPS, Z_FLOOR + PICO_POST_H))
    ax, ay = CABLE_XY[0] - 16.0, CABLE_XY[1]
    plus(box(ax - 5.5, ax + 5.5, ay - 4, ay + 4, Z_FLOOR - EPS, Z_FLOOR + 5.5)
         .cut(box(ax - 3.0, ax + 3.0, ay - 5, ay + 5, Z_FLOOR - 1, Z_FLOOR + 3.5)))     # 6 mm bridge: fine

    tub = tub.union(add.intersect(cavity))

    # ---- holes
    for x, y in P.mount_points():
        tub = tub.cut(P.insert_hole((x, y, ZB), (0, 0, -1), "M2", BOSS_HOLE_DEPTH))
    for zp in PIVOTS.values():
        thru = WALL + PILASTER[1] + 0.5     # right through wall + pad: the insert is 7.9 of the 9.0
        tub = tub.cut(P.insert_hole((X0, PIVOT_Y, zp), (1, 0, 0), "M4", thru))
        tub = tub.cut(P.insert_hole((X1, PIVOT_Y, zp), (-1, 0, 0), "M4", thru))
    for sx in (-1, 1):
        for sy in (-1, 1):
            tub = tub.cut(P.insert_hole((PICO_C[0] + sx * PICO_HOLES[0] / 2, PICO_C[1] + sy * PICO_HOLES[1] / 2,
                                         Z_FLOOR + PICO_POST_H), (0, 0, -1), "M2", PICO_POST_H + 0.5))
    tub = tub.cut(cq.Workplane("XY").workplane(offset=Z_BACK - EPS).center(*CABLE_XY)
                  .slot2D(*CABLE_HOLE).extrude(BACK_T + 2 * EPS))
    tub = tub.cut(box(-PRY_NOTCH_W / 2, PRY_NOTCH_W / 2, Y1 - WALL - EPS, Y1 + EPS, ZF - PRY_NOTCH_DEPTH, ZF + EPS))
    return tub.clean()


def build_leg(zp=PIVOT_Z_FRONT):
    """U leg hanging straight down from the pivots at z = zp (housing coordinates)."""
    xa0 = X1 + ARM_GAP                       # inner face of the right arm
    yb = PIVOT_Y - LEG_L                     # bar centre
    bar = (box(-xa0 - ARM_T, xa0 + ARM_T, yb - BAR / 2, yb + BAR / 2, zp - BAR / 2, zp + BAR / 2)
           .edges("|X").chamfer(BAR_CHAMFER))
    leg = bar
    for x0 in (xa0, -xa0 - ARM_T):
        arm = box(x0, x0 + ARM_T, yb, PIVOT_Y + ARM_TOP, zp - ARM_W / 2, zp + ARM_W / 2)
        arm = arm.edges("|X").edges(">Y").chamfer(ARM_W / 2 - 2.5)
        leg = leg.union(arm)
    leg = leg.cut(xcyl(-xa0 - ARM_T - 1, xa0 + ARM_T + 1, PIVOT_Y, zp, M4_CLEAR_D))
    return leg.clean()


def stance(tilt_deg, front_deg=25.0):
    """Leg angles for a face tilted back by tilt_deg with the front leg front_deg forward of vertical.
    Returns (front, rear) rotations about +X in housing coordinates (positive swings the bar rearward)."""
    t = radians(tilt_deg)
    drop = (PIVOT_Z_FRONT - PIVOT_Z_REAR) * sin(t)          # the rear pivot sits this much lower
    c = cos(radians(front_deg)) - drop / LEG_L
    assert -1 < c <= 1, "tilt out of range for this leg length"
    return -front_deg + tilt_deg, degrees(acos(c)) + tilt_deg


def pose_leg(leg, zp, angle):
    return leg.rotate((0, PIVOT_Y, zp), (1, PIVOT_Y, zp), angle)


MAX_BRIDGE = 10.0           # flat spans up to this bridge without support (the cable-tie anchor is 6)


def print_check(part, name, max_hole=6.0):
    """Support-free check for a part printed with +z up and its lowest face on the bed:
    no flat face may point down more steeply than 45 deg (except on the bed), and holes lying
    on their side must be small enough to bridge. Returns the list of problems (empty = printable)."""
    s = part.val()
    zmin = s.BoundingBox().zmin
    bad = []
    for f in s.Faces():
        bb = f.BoundingBox()
        kind = f.geomType()
        if kind == "PLANE":
            n = f.normalAt()
            if n.z < -0.7072 - 1e-3 and bb.zmin > zmin + 0.01 and min(bb.xlen, bb.ylen) > MAX_BRIDGE:
                bad.append(f"flat overhang at z {bb.zmin - zmin:.1f} ({bb.xlen:.1f} x {bb.ylen:.1f} mm)")
        elif kind in ("CYLINDER", "CONE"):
            axis_up = bb.zlen > max(bb.xlen, bb.ylen) - 1e-6 or abs(bb.xlen - bb.ylen) < 1e-3
            if not axis_up and bb.zlen > max_hole + 0.01 and bb.zmin > zmin + 0.01:
                bad.append(f"side hole or round underside {bb.zlen:.1f} mm tall at z {bb.zmin - zmin:.1f}")
    print(f"print check {name}: " + ("no supports needed" if not bad else "; ".join(sorted(set(bad)))))
    return bad


def fastener_check():
    """The bought screws against the printed joints: thread engaged, and nothing bottoming out or poking through."""
    ins = dict(P.INSERTS, plastic=(None, 99.0, None))    # "plastic": the screw cuts its own thread in the print
    rows = [
        # joint, screw length under head, stack before the insert, insert thread, room behind the insert mouth
        ("motor ear -> plate (M1.6, no insert)", 12, P.EAR_LEN, "plastic", P.ZF),
        ("ring retainer -> plate", 5, RET_T_, "M2", P.PLATE_T),
        ("OLED -> plate (with washer)", 5, P.PCB_T + 0.4, "M2", P.PLATE_T),
        ("Pico -> tub post", 5, 1.0, "M2", PICO_POST_H + 0.5),
        ("plate -> tub boss", 5, P.MOUNT_UNDER_HEAD, "M2", BOSS_HOLE_DEPTH),
        ("leg -> tub wall (thumb screw)", 12, ARM_T + ARM_GAP, "M4", WALL + PILASTER[1] + 50),
    ]
    for joint, length, stack, thread, room in rows:
        into = length - stack
        engaged = min(into, ins[thread][1])
        assert engaged >= 2.0, f"{joint}: only {engaged:.1f} mm of thread"
        assert into <= room + 1e-6, f"{joint}: screw is {into - room:.1f} mm too long"
        where = "the printed plate" if thread == "plastic" else f"a {ins[thread][1]} mm {thread} insert"
        print(f"  {joint:38s} x {length:<2d}  {engaged:.1f} mm of thread in {where}, {room - into:.1f} mm to spare")


RET_T_ = P.RET_T


def main():
    OUT.mkdir(exist_ok=True)
    tub, leg = build_tub(), build_leg()
    for name, part in (("housing_tub", tub), ("housing_leg", leg)):
        s = part.val()
        assert s.isValid() and len(part.solids().vals()) == 1, name
        cq.exporters.export(part, str(OUT / f"{name}.step"))
        bb = s.BoundingBox()
        print(f"{name:12s} {bb.xlen:7.2f} x {bb.ylen:7.2f} x {bb.zlen:6.2f} mm   {s.Volume() / 1000:6.1f} cm3")
    print(f"tub z {Z_BACK:+.1f}..{ZF:+.1f} (with face: {P.FACE_FRONT_Z - Z_BACK:.0f} mm deep); "
          f"leg needs the bed diagonal: {(2 * (X1 + ARM_GAP + ARM_T) + LEG_L + ARM_TOP + BAR / 2) * 0.7072:.0f} mm of 256")
    assert not print_check(tub, "tub (back wall on the bed)")
    assert not print_check(leg, "leg (lying flat)")
    fastener_check()
    for tilt in (0, 15, 30, 40):
        f, r = stance(tilt)
        print(f"tilt {tilt:2d} deg: front leg {f - tilt:+.0f} deg, rear leg {r - tilt:+.0f} deg from vertical")
    return {"tub": tub, "leg": leg}


if __name__ == "__main__":
    main()
