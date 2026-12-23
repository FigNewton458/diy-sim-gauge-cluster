"""Gauge bezel: a raised ring around each dial, pressed into the faceplate.  CadQuery.

Run:   cad\\.venv\\Scripts\\python cad\\bezel.py      -> cad/out/bezel.step (print 2), coupon_bezel.step

The ring covers the band between the dial face (dia 108.87) and the bezel circle (dia 116.84) from
faceplate.dxf. Four pins on its underside press into holes in the faceplate (face.py), so the bezels
belong to a face and swap with it.

Section (underside on the face, top toward the viewer):
        ____          top flat
       /    |         inner wall leans in toward the dial at 45 deg; outer wall is straight
      /     |
     |      |
     |______|         underside, with the pins

PRINT: UPSIDE DOWN, the top flat on the bed and the pins pointing up. No supports: the lean and the
top chamfer are 45 deg, and the pins are plain vertical cylinders. The visible top is then the bed
surface. Both bezels fit on the bed together.
"""
from pathlib import Path
import sys

import cadquery as cq

sys.path.insert(0, str(Path(__file__).parent))
import plate as P
import face as F
from plate import cyl, box, polar

OUT = P.OUT

HEIGHT = 5.0            # [D] above the face. The needle (z 7-12, tip r 30.6) is nowhere near
TOP_FLAT = 1.6          # [D] width of the flat top (this is what sits on the bed)
OUTER_CHAMFER = 0.6     # [D] top outer edge
INNER_WALL = None       # derived: straight part of the inner wall below the lean
PIN_CHAMFER = 0.4       # [D] lead-in on the pin tips

Z0 = F.FACE_Z1          # underside = face front
R_IN, R_OUT = F.BEZEL_ID / 2, F.BEZEL_OD / 2


def build_bezel(centre=(0.0, 0.0)):
    lean = (R_OUT - OUTER_CHAMFER - TOP_FLAT) - R_IN        # radial run of the 45 deg inner lean
    assert 0 < lean < HEIGHT, "bezel too low for a 45 deg inner lean"
    prof = [(R_IN, 0), (R_OUT, 0), (R_OUT, HEIGHT - OUTER_CHAMFER), (R_OUT - OUTER_CHAMFER, HEIGHT),
            (R_OUT - OUTER_CHAMFER - TOP_FLAT, HEIGHT), (R_IN, HEIGHT - lean)]
    ring = cq.Workplane("XZ").polyline(prof).close().revolve(360, (0, 0, 0), (0, 1, 0))
    ring = ring.translate((centre[0], centre[1], Z0))
    for a in F.BEZEL_PIN_ANGLES_CW:
        pin = cyl(polar(centre, F.BEZEL_PIN_R, a), F.BEZEL_PIN_D, Z0 - F.BEZEL_PIN_LEN, Z0 + 0.01)
        ring = ring.union(pin.faces("<Z").chamfer(PIN_CHAMFER))
    return ring.clean()


def coupon_bezel(bezel):
    """A 40 deg piece of the bezel with one pin: try it in the hole of coupon_inlay (or the face)."""
    keep = box(R_IN - 2, R_OUT + 2, -20, 20, Z0 - 5, Z0 + HEIGHT + 1)      # around the 3 o'clock pin
    return bezel.intersect(keep).clean()


def main():
    OUT.mkdir(exist_ok=True)
    bezel = build_bezel()
    s = bezel.val()
    assert s.isValid() and len(bezel.solids().vals()) == 1
    cq.exporters.export(bezel, str(OUT / "bezel.step"))
    cq.exporters.export(coupon_bezel(bezel), str(OUT / "coupon_bezel.step"))
    bb = s.BoundingBox()
    print(f"bezel  dia {bb.xlen:.2f} x {HEIGHT:.1f} high (+{F.BEZEL_PIN_LEN} pins), ring {R_OUT - R_IN:.2f} wide, "
          f"{s.Volume() / 1000:.1f} cm3; pins dia {F.BEZEL_PIN_D} into holes dia {F.BEZEL_PIN_D + F.BEZEL_PIN_PRESS:.2f}")
    return bezel


if __name__ == "__main__":
    main()
