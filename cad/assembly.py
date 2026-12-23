"""Assembly check + pictures. Run after plate.py and face.py (it reads their STEP files from cad/out/).

Puts the printed parts together with simple stand-ins for the bought parts (X27 motors, needles,
LED ring, OLED, magnets), fails if any two overlap, and writes assembly.step plus PNG views.
"""
from pathlib import Path
import sys

import cadquery as cq
from cadquery.vis import show

sys.path.insert(0, str(Path(__file__).parent))
import plate as P
import face as F
import housing as H
import bezel as B
from plate import cyl, box, tube, polar, radial_box

OUT = P.OUT
load = lambda n: cq.importers.importStep(str(OUT / f"{n}.step"))

# stand-in dimensions (docs/cad_brief.md section 3)
MOTOR_BODY_D, MOTOR_DEPTH, EAR_W, EAR_T = 30.25, 9.81, 31.81, P.EAR_LEN
SHAFT_TIP_Z = 9.2
HUB_D, NEEDLE_Z0, NEEDLE_Z1, NEEDLE_TIP, NEEDLE_TAIL = 13.2, 7.0, 12.0, 30.56, 12.5
ZERO_CW = 225.0     # needle drawn at the dial's zero


def motor(c):
    body = (c[0], c[1] + P.SHAFT_BELOW_HOLES)
    m = cyl(body, MOTOR_BODY_D, -MOTOR_DEPTH, 0)
    m = m.union(box(body[0] - EAR_W / 2, body[0] + EAR_W / 2, body[1] - 3, body[1] + 3, -EAR_T, 0))
    m = m.union(cyl(c, 2.0, 0, 2.0)).union(cyl(c, P.SHAFT_D, 0, SHAFT_TIP_Z))
    return m


def needle(c):
    n = cyl(c, HUB_D, NEEDLE_Z0, NEEDLE_Z1)
    return n.union(radial_box(c, -NEEDLE_TAIL, NEEDLE_TIP, 2.0, ZERO_CW, NEEDLE_Z0, NEEDLE_Z1))


def ring():
    zb = P.ZB - P.RING_PROUD
    r = tube(P.TACH, P.RING_ID, P.RING_OD, zb, zb + P.RING_BOARD_T)
    for n in range(P.LED_N):
        a = P.LED_FIRST_CW + n * P.LED_PITCH
        r = r.union(radial_box(P.TACH, P.LED_R - 2.5, P.LED_R + 2.5, 5.0, a, zb + P.RING_BOARD_T - 0.01,
                               zb + P.RING_BOARD_T + P.RING_LED_H))
    return r


def oled():
    ox, oy = P.OLED_C
    pcb = box(ox - P.PCB_W / 2, ox + P.PCB_W / 2, oy - P.PCB_H / 2, oy + P.PCB_H / 2, P.ZB - P.PCB_T, P.ZB)
    for sx in (-1, 1):
        for sy in (-1, 1):
            pcb = pcb.cut(cyl((ox + sx * P.OLED_HOLES[0], oy + sy * P.OLED_HOLES[1]), 3.0, P.ZB - 5, P.ZB + 1))
    glass = box(ox - P.GLASS_W / 2, ox + P.GLASS_W / 2, oy + P.GLASS_Y0, oy + P.GLASS_Y1, P.ZB - 0.01, P.ZB + P.GLASS_H)
    pins = box(ox - 3.81 - 0.5, ox + 3.81 + 0.5, oy + P.HDR_Y - 0.5, oy + P.HDR_Y + 0.5, P.ZB - P.PCB_T - 8, P.ZB + 1.4)
    return pcb.union(glass).union(pins)


def magnets():
    plate_m = face_m = None
    for xy in P.MAG_XY:
        a = cyl(xy, P.MAG_D, P.MAG_PLATE_TOP - P.MAG_STACK, P.MAG_PLATE_TOP)
        top = F.FACE_Z0 + P.MAG_FACE_POCKET
        b = cyl(xy, P.MAG_D, top - P.MAG_STACK, top)
        plate_m = a if plate_m is None else plate_m.union(a)
        face_m = b if face_m is None else face_m.union(b)
    return plate_m, face_m


def standing(parts, shot):
    """The cluster on its legs at a few tilts: collision check, balance check, pictures."""
    from math import sin, cos, radians
    heavy = ("mounting_plate", "face", "housing_tub", "motor_speedo", "motor_tach")
    vol = sum(parts[n][0].val().Volume() for n in heavy)
    com = sum((parts[n][0].val().Center() * parts[n][0].val().Volume() for n in heavy), cq.Vector()) / vol
    body = [n for n in parts if not n.startswith("leg_")]
    for tilt in (0, 20, 40):
        af, ar = H.stance(tilt)
        legs = {"leg_front": H.pose_leg(parts["leg_front"][0], H.PIVOT_Z_FRONT, af),
                "leg_rear": H.pose_leg(parts["leg_rear"][0], H.PIVOT_Z_REAR, ar)}
        for n, leg in legs.items():
            for other in ("housing_tub", "face"):
                v = leg.val().intersect(parts[other][0].val()).Volume()
                assert v < 0.05, f"tilt {tilt}: {n} hits {other} ({v:.1f} mm3)"
        assert legs["leg_front"].val().intersect(legs["leg_rear"].val()).Volume() < 0.05, f"tilt {tilt}: legs collide"
        # world frame: everything turned back by the tilt about X; z_w = fore-aft, y_w = up
        t = radians(-tilt)
        fore = lambda v: v.y * sin(t) + v.z * cos(t)
        up = lambda v: v.y * cos(t) - v.z * sin(t)
        zf, zr = (fore(l.val().Center()) for l in legs.values())        # bar centres ~ contact lines
        desk = min(up(cq.Vector(0, bb.ymin, 0)) for bb in [l.rotate((0, 0, 0), (1, 0, 0), -tilt).val().BoundingBox() for l in legs.values()])
        low = parts["housing_tub"][0].rotate((0, 0, 0), (1, 0, 0), -tilt).val().BoundingBox().ymin
        zc = fore(com)
        assert zr + 5 < zc < zf - 5, f"tilt {tilt}: centre of mass outside the feet"
        print(f"tilt {tilt:2d}: feet {zf - zr:.0f} mm apart, centre of mass {zf - zc:.0f} mm behind the front foot, "
              f"housing {low - legs['leg_front'].rotate((0, 0, 0), (1, 0, 0), -tilt).val().BoundingBox().ymin:.0f} mm above the desk")
        if tilt == 20:
            a = cq.Assembly(name="standing")
            for n in body:
                a.add(parts[n][0].rotate((0, 0, 0), (1, 0, 0), -tilt), name=n, color=cq.Color(*parts[n][1]))
            for n, leg in legs.items():
                a.add(leg.rotate((0, 0, 0), (1, 0, 0), -tilt), name=n, color=cq.Color(*parts[n][1]))
            a.export(str(OUT / "assembly_standing.step"))
            show(a, screenshot=str(OUT / "standing_front.png"), roll=0, elevation=-20, zoom=1.3, **shot)
            side = cq.Assembly(name="side")
            for ch in a.children:
                side.add(ch.obj.rotate((0, 0, 0), (0, 1, 0), 90), name=ch.name, color=ch.color)
            show(side, screenshot=str(OUT / "standing_side.png"), roll=0, elevation=0, zoom=1.0, **shot)
            back = cq.Assembly(name="back")
            for ch in a.children:
                back.add(ch.obj.rotate((0, 0, 0), (0, 1, 0), 145), name=ch.name, color=ch.color)
            show(back, screenshot=str(OUT / "standing_back.png"), roll=0, elevation=-15, zoom=1.2, **shot)


def main():
    printed = {
        "mounting_plate": (load("mounting_plate"), (0.85, 0.65, 0.1)),
        "ring_retainer": (load("ring_retainer"), (0.2, 0.5, 0.9)),
        "face": (load("faceplate_body"), (0.1, 0.1, 0.1)),
        "artwork": (load("faceplate_artwork"), (0.95, 0.95, 0.95)),
        "housing_tub": (load("housing_tub"), (0.25, 0.27, 0.3)),
        "bezel_speedo": (B.build_bezel(P.SPEEDO), (0.55, 0.57, 0.6)),
        "bezel_tach": (B.build_bezel(P.TACH), (0.55, 0.57, 0.6)),
        "leg_front": (H.build_leg(H.PIVOT_Z_FRONT), (0.75, 0.75, 0.78)),
        "leg_rear": (H.build_leg(H.PIVOT_Z_REAR), (0.75, 0.75, 0.78)),
    }
    mp, mf = magnets()
    bought = {
        "motor_speedo": (motor(P.SPEEDO), (0.9, 0.9, 0.85)),
        "motor_tach": (motor(P.TACH), (0.9, 0.9, 0.85)),
        "needle_speedo": (needle(P.SPEEDO), (0.9, 0.2, 0.1)),
        "needle_tach": (needle(P.TACH), (0.9, 0.2, 0.1)),
        "led_ring": (ring(), (0.1, 0.5, 0.2)),
        "oled": (oled(), (0.2, 0.3, 0.6)),
        "magnets_plate": (mp, (0.7, 0.7, 0.75)),
        "magnets_face": (mf, (0.7, 0.7, 0.75)),
    }
    parts = {**printed, **bought}

    # ---- interference: every pair must be clear (press-fit magnets and the glued-in artwork excepted)
    skip = {frozenset(p) for p in (("face", "artwork"), ("magnets_plate", "mounting_plate"), ("magnets_face", "face"),
                                      ("ring_retainer", "led_ring"),
                                      ("motor_speedo", "needle_speedo"), ("motor_tach", "needle_tach"))}   # needle pressed on the shaft;    # the ring stands RING_PROUD proud so the retainer clamps it
    names = list(parts)
    worst = 0.0
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if frozenset((a, b)) in skip:
                continue
            v = parts[a][0].val().intersect(parts[b][0].val()).Volume()
            worst = max(worst, v)
            assert v < 0.05, f"{a} overlaps {b}: {v:.2f} mm3"
    print(f"interference check passed ({len(names)} parts, worst overlap {worst:.3f} mm3)")
    print(f"needle underside z {NEEDLE_Z0} vs face front z {F.FACE_Z1}: {NEEDLE_Z0 - F.FACE_Z1:.1f} mm clear")

    # ---- exploded offsets along Z, for the picture only
    lift = {"needle_speedo": 95, "needle_tach": 95, "face": 60, "artwork": 60, "magnets_face": 35,
            "mounting_plate": 0, "magnets_plate": -20, "led_ring": -35, "oled": -35, "ring_retainer": -60,
            "motor_speedo": -45, "motor_tach": -90,
            "bezel_speedo": 80, "bezel_tach": 80, "housing_tub": -150, "leg_front": -150, "leg_rear": -150}

    def assy(exploded, cut=None):
        a = cq.Assembly(name="cluster_front")
        for n, (obj, col) in parts.items():
            o = obj if cut is None else obj.cut(cut)
            a.add(o, name=n, color=cq.Color(*col), loc=cq.Location((0, 0, lift[n] if exploded else 0)))
        return a

    assy(False).export(str(OUT / "assembly.step"))
    shot = dict(width=1600, height=900, interact=False)
    show(assy(False), screenshot=str(OUT / "assembly_front.png"), roll=0, elevation=0, zoom=1.6, **shot)
    # exploded, seen from behind and above (the side everything is assembled from)
    show(assy(True), screenshot=str(OUT / "assembly_exploded.png"), roll=180, elevation=125, zoom=1.15, **shot)
    # section through the tach shaft: everything below y = 0 removed, looking up at the cut
    keep = box(P.TACH[0] - 42, P.TACH[0] + 42, 0.0, 45, -30, 30)
    remove = box(-300, 300, -300, 300, -80, 80).cut(keep)
    a = cq.Assembly(name="tach_section")
    for n in ("mounting_plate", "ring_retainer", "face", "artwork", "motor_tach", "needle_tach", "led_ring"):
        obj, col = parts[n]
        a.add(obj.cut(remove), name=n, color=cq.Color(*col))
    show(a, screenshot=str(OUT / "assembly_section_tach.png"), roll=0, elevation=-80, zoom=1.9, **shot)
    standing(parts, shot)
    print("wrote assembly.step and assembly_*.png")


if __name__ == "__main__":
    main()
