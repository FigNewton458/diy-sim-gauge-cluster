"""Faceplate (part 2): cutouts, flush dial artwork, locating pins, magnets.  CadQuery.

Run:   cad\\.venv\\Scripts\\python cad\\face.py      -> STEP files in cad/out/

WHAT IT IS
  A flat 3 mm sheet the size of the whole front (250.1 x 134.5 mm), z 3..6. Nothing is
  mounted on it. It lies on the mounting plate's flat front and is
    - located by two pins on its back (round hole + slot in the plate),
    - held by disc magnets pressed into its back, over matching magnets in the plate.

WINDOWS
  - 2 shaft holes (the needle hub covers them)
  - 24 LED holes over the tach ring (smaller than the plate's apertures, so this edge shows)
  - OLED window, walls opening out at OLED_VIEW_ANGLE so the screen isn't clipped off-axis

ARTWORK (owner 2026-11-16: flush inlay, AMS)
  Ticks, numerals and legends from faceplate.dxf are a SEPARATE BODY, ARTWORK_DEPTH deep,
  flush with the front. faceplate_bold.step holds both bodies: in Bambu Studio open it as one
  object with two parts and give "artwork" its own filament.

PRINT: FRONT FACE DOWN. No supports. The visible surface is the bed surface, the artwork
is the first ARTWORK_DEPTH of the print, the pins and magnet pockets point up.
"""
from pathlib import Path
import sys

import cadquery as cq
import ezdxf

sys.path.insert(0, str(Path(__file__).parent))
import plate as P
from plate import cyl, box, polar

OUT = P.OUT
DXF = Path(__file__).parent.parent / "samples" / "faceplate" / "A_arimo" / "faceplate.dxf"

# ------------------------------------------------------------------ parameters
FACE_Z0, FACE_Z1 = P.PLATE_FRONT_Z, P.FACE_FRONT_Z      # 3..6: uniform 3 mm
FACE_CORNER_R = 6.0         # [D] outline corners (the housing shares this outline)
FRONT_CHAMFER = 0.3         # [D] bed-side edge
SHAFT_HOLE_D = 3.0          # [D] clears the 1 mm shaft with room for print error; hidden by the 13.2 mm hub
LED_HOLE_D = 4.0            # [D] visible LED window
OLED_LIP = 0.2              # [D] face window this much smaller per side than the plate's, so the plate edge hides
ARTWORK_LAYERS = ("TICKS", "NUMERALS", "LEGEND")
ARTWORK_DEPTH = 0.84        # [D] 8 layers: a 0.14 first layer + 7 x 0.1 (0.2 mm nozzle; the ABS coupon's winning settings)
MAG_POCKET_EXTRA = 0.1      # [D] coupon pocket depth beyond the magnet's thickness

# Bezels (owner 2026-11-16): a ring around each gauge, pressed into the face by pins on its underside (bezel.py)
BEZEL_ID, BEZEL_OD = 108.87, 116.84     # [M] faceplate.dxf: dial face circle and bezel circle
BEZEL_PIN_D, BEZEL_PIN_LEN = 3.0, 2.6   # [D] pins on the bezel; the face is 3.0 thick
BEZEL_PIN_PRESS = 0.15      # [D] face hole dia = pin + this. Printed holes come out small: tune with coupon_bezel
BEZEL_PIN_ANGLES_CW = (0, 90, 180, 270)     # [D] 12 / 3 / 6 / 9 o'clock: clear of the OLED window and the magnets
BEZEL_PIN_R = (BEZEL_ID + BEZEL_OD) / 4     # mid-width of the ring

EPS = 0.01


# ------------------------------------------------------------------ artwork from the DXF
def _inside(pt, poly):
    x, y = pt
    c = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            c = not c
    return c


def _wire(pts):
    return cq.Wire.makePolygon([cq.Vector(x, y, 0) for x, y in pts], close=True)


def artwork_faces():
    """Closed outlines on the artwork layers -> planar faces (even-odd: a loop inside a loop is a hole)."""
    doc = ezdxf.readfile(DXF)
    loops = [[(float(x), float(y)) for x, y in e.get_points("xy")]
             for e in doc.modelspace()
             if e.dxftype() == "LWPOLYLINE" and e.dxf.layer in ARTWORK_LAYERS]
    depth = [sum(_inside(a[0], b) for j, b in enumerate(loops) if j != i) for i, a in enumerate(loops)]
    faces = []
    for i, outer in enumerate(loops):
        if depth[i] % 2:
            continue
        holes = [h for j, h in enumerate(loops) if depth[j] == depth[i] + 1 and _inside(h[0], outer)]
        faces.append(cq.Face.makeFromWires(_wire(outer), [_wire(h) for h in holes]))
    return faces


def build_artwork():
    up = cq.Vector(0, 0, FACE_Z1 - ARTWORK_DEPTH)
    solids = [cq.Solid.extrudeLinear(f, cq.Vector(0, 0, ARTWORK_DEPTH)).translate(up) for f in artwork_faces()]
    return cq.Workplane("XY").newObject([cq.Compound.makeCompound(solids)])


# ------------------------------------------------------------------ face
def face_cutters():
    """Everything removed from the sheet (also used to check nothing cuts the artwork)."""
    cuts = []
    for c in (P.SPEEDO, P.TACH):
        cuts.append(cyl(c, SHAFT_HOLE_D, FACE_Z0 - EPS, FACE_Z1 + EPS))
    for n in range(P.LED_N):
        xy = polar(P.TACH, P.LED_R, P.LED_FIRST_CW + n * P.LED_PITCH)
        cuts.append(cyl(xy, LED_HOLE_D, FACE_Z0 - EPS, FACE_Z1 + EPS))
    cuts.append(P.oled_window(FACE_Z0 - EPS, FACE_Z1 + EPS, OLED_LIP))
    for c in (P.SPEEDO, P.TACH):            # bezel pin holes, right through so a bezel can be pushed back out
        for a in BEZEL_PIN_ANGLES_CW:
            cuts.append(cyl(polar(c, BEZEL_PIN_R, a), BEZEL_PIN_D + BEZEL_PIN_PRESS, FACE_Z0 - EPS, FACE_Z1 + EPS))
    for xy in P.MAG_XY:                     # magnet pressed to the pocket floor, stands P.MAG_PROUD out of the back
        cuts.append(cyl(xy, P.MAG_D + P.MAG_PRESS, FACE_Z0 - EPS, FACE_Z0 + P.MAG_FACE_POCKET))
    return cuts


def build_face(artwork):
    w, h = P.FACE_X1 - P.FACE_X0, P.FACE_Y1 - P.FACE_Y0
    f = (cq.Workplane("XY").workplane(offset=FACE_Z0)
         .center((P.FACE_X0 + P.FACE_X1) / 2, (P.FACE_Y0 + P.FACE_Y1) / 2).rect(w, h).extrude(FACE_Z1 - FACE_Z0)
         .edges("|Z").fillet(FACE_CORNER_R)
         .faces(">Z").edges().chamfer(FRONT_CHAMFER))
    # locating pins on the back: round hole on the speedo side, slot on the tach side (in the plate)
    fx, fy = P.FACE_PIN_XY
    for sx in (-1, 1):
        pin = cyl((sx * fx, fy), P.FACE_PIN_D, FACE_Z0 - P.FACE_PIN_LEN, FACE_Z0 + EPS).faces("<Z").chamfer(0.5)
        f = f.union(pin)
    for c in face_cutters():
        f = f.cut(c)
    if artwork is not None:
        f = f.cut(artwork)
    return f.clean()


def coupon_magnets():
    """Strip with 4 magnet pockets (dia MAG_D -0.05 / +0.05 / +0.15 / +0.25, marked by 1-4 dots) and one face pin.
    Print pockets up. Pick the pocket the magnet presses into, set MAG_PRESS to match; try the pin in the plate."""
    t, depth = 4.0, P.MAG_STACK + MAG_POCKET_EXTRA
    s = box(0, 52, 0, 14, 0, t).edges("|Z").fillet(2.0)
    for i, d in enumerate((-0.05, 0.05, 0.15, 0.25)):
        x = 7 + i * 10
        s = s.cut(cyl((x, 8), P.MAG_D + d, t - depth, t + EPS))
        for k in range(i + 1):
            s = s.cut(cyl((x - 1.5 * i / 2 + 1.5 * k, 2.2), 0.9, t - 0.4, t + EPS))
    s = s.union(cyl((46, 7), P.FACE_PIN_D, t - EPS, t + P.FACE_PIN_LEN).faces(">Z").chamfer(0.5))
    return s.clean()


def coupon_inlay(face, artwork):
    """A piece of the real face with numerals, ticks, LED holes and a shaft hole: tests the two-colour first layers."""
    tool = box(P.TACH[0] - 6, P.TACH[0] + 58, -8, 44, FACE_Z0 - 1, FACE_Z1 + 1)
    return face.intersect(tool).clean(), artwork.intersect(tool)


DIAL_COUPON_BOX = (-115.5, -54.0, -38.0, 11.0)   # [D] x0, x1, y0, y1 around the speedo shaft


def coupon_dial(face, artwork):
    """Lower-left of the speedo, two bodies like the real face: numerals "0" and "50", the "MPH"
    legend (the smallest text), minor ticks (0.66 mm wide) and major ticks (1.46 mm), and the
    speedo's shaft hole. Lay it on coupon_motor with the X27 fitted: the shaft comes up through
    the hole exactly as on the real plate, so the hole clearance and the needle's 1 mm gap over
    the face can be checked. Print front down, like the face."""
    x0, x1, y0, y1 = DIAL_COUPON_BOX
    tool = box(x0, x1, y0, y1, FACE_Z0 - 1, FACE_Z1 + 1).edges("|Z").fillet(3.0)
    return face.intersect(tool).clean(), artwork.intersect(tool)


NOZZLE = 0.25               # [M] first-layer line width of the 0.2 mm nozzle (sliced file, 2026-12-03)
LAYER_H, FIRST_LAYER_H = 0.1, 0.14   # [M] layer height of that profile; first layer from the winning coupon print (2026-12-04)
MIN_GAP = 0.5               # [D] least face colour between two artwork pieces: two 0.25 mm lines
MIN_HOLE_CLEAR = 1.0        # [D] least face between artwork and any hole


def artwork_check():
    """2D print check of the inlay: every stroke at least a nozzle line wide, every gap between
    pieces wide enough for the face colour to print, nothing close to a hole. Fails loudly."""
    from shapely.geometry import Polygon, Point
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    def inscribed(poly):                    # widest circle that fits = stroke width
        lo, hi = 0.0, 3.0
        for _ in range(18):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if poly.buffer(-mid).is_empty else (mid, hi)
        return 2 * lo

    polys = []
    for f in artwork_faces():
        pts = lambda w: [(v.X, v.Y) for v in w.Vertices()]
        outer = cq.Wire.assembleEdges(f.outerWire().Edges())
        polys.append(Polygon(pts(outer), [pts(w) for w in f.innerWires()]).buffer(0))
    stroke = min(inscribed(p) for p in polys)
    tree = STRtree(polys)
    gap = min((p.distance(polys[j]) for i, p in enumerate(polys) for j in tree.query(p.buffer(2)) if j > i),
              default=99.0)
    counter = min((inscribed(Polygon(h)) for p in polys for h in p.interiors), default=99.0)
    holes = []
    for c in (P.SPEEDO, P.TACH):
        holes.append(Point(c).buffer(SHAFT_HOLE_D / 2))
        for a in BEZEL_PIN_ANGLES_CW:
            holes.append(Point(polar(c, BEZEL_PIN_R, a)).buffer((BEZEL_PIN_D + BEZEL_PIN_PRESS) / 2))
    for n in range(P.LED_N):
        holes.append(Point(polar(P.TACH, P.LED_R, P.LED_FIRST_CW + n * P.LED_PITCH)).buffer(LED_HOLE_D / 2))
    art = unary_union(polys)
    clear = min(art.distance(h) for h in holes)
    print(f"artwork check: {len(polys)} pieces, thinnest stroke {stroke:.2f} mm, narrowest gap {gap:.2f} mm, "
          f"narrowest counter {counter:.2f} mm, nearest hole {clear:.2f} mm")
    assert stroke >= NOZZLE, "an artwork stroke is thinner than one nozzle line"
    assert gap >= MIN_GAP and counter >= MIN_GAP, "two artwork pieces are too close for the face colour to print between"
    assert clear >= MIN_HOLE_CLEAR, "artwork too close to a hole"


def assembly(face, artwork, name, print_ready=False):
    """Two named parts in one STEP. print_ready turns it front-down with the front on z = 0, as it prints."""
    if print_ready:
        flip = lambda o: o.rotate((0, 0, 0), (1, 0, 0), 180).translate((0, 0, FACE_Z1))
        face, artwork = flip(face), flip(artwork)
    a = cq.Assembly(name=name)
    a.add(face, name=f"{name}_body", color=cq.Color(0.08, 0.08, 0.08))
    a.add(artwork, name=f"{name}_artwork", color=cq.Color(0.95, 0.95, 0.95))
    return a


def main():
    OUT.mkdir(exist_ok=True)
    artwork_check()
    artwork = build_artwork()
    art = artwork.val()
    for c in face_cutters():        # nothing we cut may touch the artwork
        v = art.intersect(c.val()).Volume()
        assert v < 1e-3, f"a cutout overlaps the artwork ({v:.3f} mm3)"
    face = build_face(artwork)
    assert face.val().isValid() and len(face.solids().vals()) == 1
    cq.exporters.export(face, str(OUT / "faceplate_body.step"))
    cq.exporters.export(artwork, str(OUT / "faceplate_artwork.step"))
    # the two bodies must tile the sheet exactly: no overlap, no gap
    over = face.val().intersect(art).Volume()
    assert over < 1e-3, f"body and artwork overlap ({over:.3f} mm3)"
    abb = art.BoundingBox()
    assert abs(abb.zmax - FACE_Z1) < 1e-6 and abs(abb.zlen - ARTWORK_DEPTH) < 1e-6, "artwork not flush / wrong depth"
    n = (ARTWORK_DEPTH - FIRST_LAYER_H) / LAYER_H
    assert abs(n - round(n)) < 1e-9, "artwork depth is not a whole number of layers"
    # faceplate_bold.step is the file to print: both parts, front down on z = 0. ("_bold": the artwork
    # made heavier for ABS, the owner 2026-12-04. The older faceplate.step had the thin artwork that failed.)
    assembly(face, artwork, "faceplate", print_ready=True).export(str(OUT / "faceplate_bold.step"))
    cf, ca = coupon_inlay(face, artwork)
    assembly(cf, ca, "coupon_inlay", print_ready=True).export(str(OUT / "coupon_inlay.step"))
    cq.exporters.export(coupon_magnets(), str(OUT / "coupon_magnets.step"))
    df, da = coupon_dial(face, artwork)
    assert len(df.solids().vals()) == 1
    assembly(df, da, "coupon_dial", print_ready=True).export(str(OUT / "coupon_dial.step"))
    bb = df.val().BoundingBox()
    print(f"coupon_dial {bb.xlen:.1f} x {bb.ylen:.1f} mm: {len(da.val().Solids())} artwork pieces, "
          f"shaft hole dia {SHAFT_HOLE_D}")
    bb = face.val().BoundingBox()
    m0 = [m - OLED_LIP for m in P.oled_margin(FACE_Z0)]
    m1 = [m - OLED_LIP for m in P.oled_margin(FACE_Z1)]
    size = lambda m: f"{P.SCREEN_W + m[0] + m[1]:.1f} x {P.SCREEN_H + m[2] + m[3]:.1f}"
    print(f"OLED window: {size(m1)} at the front, {size(m0)} at the back (lit area {P.SCREEN_W} x {P.SCREEN_H})")
    # the window must stay clear of both bezels
    ox, oy = P.OLED_C
    corner = (ox + P.SCREEN_W / 2 + m1[1], oy + P.SCREEN_CY - P.SCREEN_H / 2 - m1[2])
    gap = ((corner[0] - P.TACH[0]) ** 2 + (corner[1] - P.TACH[1]) ** 2) ** 0.5 - BEZEL_OD / 2
    assert gap > 0.5, f"OLED window runs under the bezel ({gap:.2f} mm)"
    print(f"OLED window corner to bezel: {gap:.2f} mm")
    return {"face": face, "artwork": artwork}


if __name__ == "__main__":
    main()
