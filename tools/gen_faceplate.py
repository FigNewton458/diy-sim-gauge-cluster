"""Faceplate artwork as DXF (for SolidWorks) plus a typeface comparison page.

Geometry comes from config/gauge.json (ranges, sweep, ticks, labels, LED ring) and the
approved phone view (pc/web/gauge.js: radii and sizes in its 200-unit viewBox). The
LED ring sits inside the numerals (owner, 2026-11-07: its holes go within the needle's
arc, nearer the centre than the numbers), at V_LED_R in those units. The whole dial is
scaled so that circle lands on --led-radius, since the ring is the one part whose size
the face can't choose.

Numerals and legends are converted to closed outlines, so the typeface survives the
import (DXF TEXT would fall back to whatever font the CAD program has).

  .venv\\Scripts\\pip install -r tools\\requirements-faceplate.txt
  .venv\\Scripts\\python.exe tools\\gen_faceplate.py [--led-radius MM] [--all]

Writes samples/faceplate/<option>/{speedo,tach}.dxf for the chosen typeface (CHOSEN;
--all for every option) and the preview samples/faceplate_fonts.html.
DXF units are mm; origin = needle shaft centre; the sweep is symmetric about straight up.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import ezdxf
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from shapely.geometry import Polygon

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "tools" / "faceplate_fonts"

# Typeface options: (folder, name, file, why). The owner chose A (2026-11-07).
CHOSEN = "A_arimo"
OPTIONS = [
    ("A_arimo", "Arimo Medium", FONT_DIR / "Arimo-Medium.ttf",
     "Helvetica/Arial look: what the approved phone view uses."),
    ("B_barlow", "Barlow Semi Condensed Medium", FONT_DIR / "BarlowSemiCondensed-Medium.ttf",
     "DIN-style, like German OEM clusters. Narrow, so numerals can be larger."),
    ("C_b612", "B612", FONT_DIR / "B612-Regular.ttf",
     "Designed by Airbus for cockpit displays: very open, legible at small sizes."),
    ("D_rajdhani", "Rajdhani SemiBold", FONT_DIR / "Rajdhani-SemiBold.ttf",
     "Squared, technical; a 90s Japanese-cluster feel."),
    ("E_michroma", "Michroma", ROOT / "pc" / "web" / "fonts" / "Michroma-Regular.ttf",
     "Wide motorsport face; the gear map page's car-name font."),
]

# Phone-view geometry (pc/web/gauge.js), in its viewBox units.
V_LED_R = 44.0       # LED centre circle: inside the numerals (the phone view has it outside, at 93.5)
V_BEZEL_R = 88.0
V_FACE_R = 82.0
V_TICK_OUT = 78.0
V_MAJOR_LEN, V_MINOR_LEN = 10.0, 5.0
V_LABEL_R = {"tach": 58.0, "speedo": 57.0}
V_LABEL_SIZE = {"tach": 12.0, "speedo": 10.5}  # font-size (em); speedo 9.5 on the phone, +10% (owner, 2026-11-07)
V_LEGEND_Y, V_LEGEND_SIZE = 30.0, 6.5
# Extra letter spacing on the legends, mm. The "1,000" digits sat 0.34 mm apart, less than a 0.4 mm
# nozzle line, so the face colour couldn't print between them (2026-11-30, for the AMS inlay).
LEGEND_TRACKING_MM = 0.3
# Bolder artwork for the ABS inlay (owner 2026-12-04, after the ABS coupon's "bold" band printed cleanly). Same typeface and layout. All mm.
TICK_W_MM = {"major": 1.50, "minor": 0.75}   # 6 and 3 first-layer lines of 0.25 (were 1.46 and 0.66)
NUMERAL_GROW_MM = 0.075   # numeral strokes heavier by this much per side; digits spaced 2x this further apart
LEGEND_SCALE = 1.20       # legends this much taller (letter spacing scales with them)...
LEGEND_GROW_MM = 0.06     # ...and heavier by this much per side
TACH_LEGEND_SHIFT_MM = 2.0  # tach legend this much nearer the shaft, so the larger text clears the LED holes
V_HUB_R = 8.5
V_NEEDLE_TIP = 76.0
CAP = 0.717  # Helvetica's digit height per em: turns the phone's font-size into a digit height

LABEL_GAP = 0.6       # mm; minimum clearance between a numeral and the tick ring
LED_MARK = 0.8        # mm half-length of the LED centre crosses
LEGENDS = {"tach": "× 1,000 rpm", "speedo": "MPH"}   # tach text: The owner 2026-11-16 (was "×1000 r/min")

# Parts behind the face, mm (docs/enclosure.md section 3). Ring: Adafruit's Eagle board
# files (github.com/adafruit/Adafruit-NeoPixel-Ring, 24 B / rev C): outline r 32.766 and
# 26.162, LED centres r 29.21. Thickness 3.2 = Adafruit's overall figure (1.6 board + 1.6 LED
# expected; not in the board file). OLED: The owner's SH1106 module, measured 2026-11-16: PCB
# 35.6 x 33.6, screen 34.4 x 18.6 (taken as the lit area, owner), centred left to right, its
# top 6.3 mm below the PCB's top edge.
RING_OD, RING_ID, RING_T = 65.53, 52.32, 3.2
RING_LED_R = 29.21
OLED_PCB = (35.6, 33.6)
OLED_VIEW = (34.4, 18.6)
OLED_ACTIVE = OLED_VIEW  # no separate pixel-area figure: the screen is taken as lit (owner)
# Layout: the OLED between the gauges (owner, 2026-11-07). Window raised so its centre is
# OLED_WINDOW_Y above the gauge axis (owner, 2026-11-16): the bezels curve apart up there, so
# the gauges pull in and the plate fits the 256 mm bed of the owner's Bambu X1 Carbon (250 mm wide).
# The window sits where the measured screen is on the PCB.
OLED_WINDOW_TOP_INSET = 6.3
OLED_WINDOW_OFFSET = (0.0, OLED_PCB[1] / 2 - OLED_WINDOW_TOP_INSET - OLED_VIEW[1] / 2)  # window centre vs PCB centre
OLED_WINDOW_Y = 50.5
WINDOW_MARGIN = 3.0   # OLED window edge to a gauge bezel
RING_CLEAR = 1.0      # OLED PCB to the ring's outside edge, minimum
PLATE_MARGIN = 5.0    # plate edge beyond the outermost bezel or the OLED PCB
# Michroma's lowercase m has overlapping contours, which a SolidWorks extrude rejects;
# its capitals are clean (and suit the face better anyway).
LEGEND_OVERRIDES = {"E_michroma": {"tach": "× 1,000 RPM"}}


def _crossing(contours):
    """True if any two edges of the outline properly cross (overlapping contours)."""
    edges = [(c[i], c[(i + 1) % len(c)]) for c in contours for i in range(len(c))]
    o = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    for k, (a, b) in enumerate(edges):
        for c, d in edges[k + 1:]:
            if len({a, b, c, d}) == 4 and o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0:
                return True
    return False


# ------------------------------------------------------------------ text -> outlines
class _FlattenPen(BasePen):
    """Collects glyph contours as point lists, curves flattened to short segments."""

    def __init__(self, glyphset, segs=10):
        super().__init__(glyphset)
        self.contours, self.cur, self.segs = [], [], segs

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        for i in range(1, self.segs + 1):
            t = i / self.segs
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                             a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        for i in range(1, self.segs + 1):
            t = i / self.segs
            a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))

    def _closePath(self):
        if len(self.cur) > 2:
            if self.cur[0] == self.cur[-1]:
                self.cur.pop()
            self.contours.append(self.cur)
        self.cur = []

    _endPath = _closePath


class Face:
    def __init__(self, path: Path):
        self.font = TTFont(path)
        self.cmap = self.font.getBestCmap()
        self.glyphs = self.font.getGlyphSet()
        self.hmtx = self.font["hmtx"]
        lo, hi = self._bounds("0")[1::2]
        self.digit_h = hi - lo  # font units

    def _bounds(self, s, tracking=0.0):
        pts = [p for c in self.outline(s, tracking) for p in c]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def outline(self, s, tracking=0.0):
        """Contours of string s in font units, baseline at y = 0. tracking = extra advance per glyph."""
        out, x = [], 0.0
        for ch in s:
            name = self.cmap.get(ord(ch)) or self.cmap[ord("x")]
            pen = _FlattenPen(self.glyphs)
            self.glyphs[name].draw(pen)
            if _crossing(pen.contours):
                raise ValueError(f"glyph {ch!r} has overlapping contours; it won't extrude in CAD")
            out +=[[(px + x, py) for px, py in c] for c in pen.contours]
            x += self.hmtx[name][0] + tracking
        return out

    def place(self, s, digit_h_mm, cx, cy, tracking_mm=0.0):
        """Contours of s in mm, scaled to the digit height, bbox centred on (cx, cy)."""
        k = digit_h_mm / self.digit_h
        t = tracking_mm / k
        x0, y0, x1, y1 = self._bounds(s, t)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        return [[((px - mx) * k + cx, (py - my) * k + cy) for px, py in c] for c in self.outline(s, t)]


def grow(contours, g):
    """Outlines made heavier by g mm per side (round corners). Contours in, contours out."""
    if g <= 0:
        return contours
    shape = None
    for c in contours:      # even-odd: a contour inside another is a counter
        p = Polygon(c)
        shape = p if shape is None else shape.symmetric_difference(p)
    shape = shape.buffer(g, join_style=1, resolution=8).simplify(0.005)
    polys = list(shape.geoms) if hasattr(shape, "geoms") else [shape]
    return [list(r.coords)[:-1] for p in polys for r in (p.exterior, *p.interiors)]


def bbox(contours):
    pts = [p for c in contours for p in c]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


# ------------------------------------------------------------------ dial geometry
def pt(a_deg, r):
    """Dial angle (0 = straight up, clockwise) and radius -> DXF x, y (y up)."""
    a = math.radians(a_deg)
    return r * math.sin(a), r * math.cos(a)


def build(cfg, kind, face: Face, led_radius, legend):
    """Everything on one dial, by layer: {layer: [contour or ('circle', x, y, r) or ('line', p, q)]}."""
    u = led_radius / V_LED_R  # mm per phone-view unit
    g = cfg[kind]
    lo, hi, sweep = g["min_value"], g["max_value"], g["sweep_deg"]
    ang = lambda v: (v - lo) / (hi - lo) * sweep - sweep / 2
    L = {"FACE": [], "TICKS": [], "NUMERALS": [], "LEGEND": [], "LED_CENTERS": [], "REF": [], "BEHIND": []}
    info = {"mm_per_unit": u}

    L["FACE"].append(("circle", 0, 0, V_FACE_R * u))
    L["REF"] += [("circle", 0, 0, V_BEZEL_R * u), ("circle", 0, 0, V_HUB_R * u),
                 ("circle", 0, 0, V_NEEDLE_TIP * u),
                 ("line", (-1.5, 0), (1.5, 0)), ("line", (0, -1.5), (0, 1.5))]
    for a in (-sweep / 2, sweep / 2):  # sweep limits
        L["REF"].append(("line", pt(a, V_HUB_R * u), pt(a, V_FACE_R * u)))

    # Ticks as closed rectangles (a sketch needs areas, not line widths).
    major, n_minor = g["major_tick_every"], g.get("minor_ticks_per_major", 0)
    step = major / (n_minor + 1)
    widths = {}
    for i in range(round((hi - lo) / step) + 1):
        is_major = i % (n_minor + 1) == 0
        a = ang(lo + i * step)
        length = (V_MAJOR_LEN if is_major else V_MINOR_LEN) * u
        w = TICK_W_MM["major" if is_major else "minor"]
        widths["major" if is_major else "minor"] = (w, length)
        r0, r1 = V_TICK_OUT * u - length, V_TICK_OUT * u
        s, c = math.sin(math.radians(a)), math.cos(math.radians(a))
        nx, ny = c * w / 2, -s * w / 2  # perpendicular to the radius
        L["TICKS"].append([(r0 * s + nx, r0 * c + ny), (r1 * s + nx, r1 * c + ny),
                           (r1 * s - nx, r1 * c - ny), (r0 * s - nx, r0 * c - ny)])
    info["ticks"] = widths

    # Numerals: phone-view size; pulled inward along the radius if a corner would come
    # within LABEL_GAP of the tick ring (wide faces need it near 3 and 9 o'clock).
    digit_h = V_LABEL_SIZE[kind] * CAP * u
    limit = (V_TICK_OUT - V_MAJOR_LEN) * u - LABEL_GAP
    div, every = g.get("label_divisor", 1), g.get("label_every", major)
    v, pulled = lo, 0.0
    while v <= hi + 1e-9:
        text, a, r = str(round(v / div)), ang(v), V_LABEL_R[kind] * u
        while True:
            cs = grow(face.place(text, digit_h, *pt(a, r), 2 * NUMERAL_GROW_MM), NUMERAL_GROW_MM)
            x0, y0, x1, y1 = bbox(cs)
            if max(math.hypot(x, y) for x in (x0, x1) for y in (y0, y1)) <= limit or r < 5:
                break
            r -= 0.05
        pulled = max(pulled, V_LABEL_R[kind] * u - r)
        L["NUMERALS"] += cs
        v += every
    info["digit_h"], info["pulled"] = digit_h, pulled

    legend_h = V_LEGEND_SIZE * CAP * u * LEGEND_SCALE
    legend_y = -V_LEGEND_Y * u + (TACH_LEGEND_SHIFT_MM if kind == "tach" else 0.0)
    L["LEGEND"] += grow(face.place(legend, legend_h, 0, legend_y, LEGEND_TRACKING_MM * LEGEND_SCALE), LEGEND_GROW_MM)
    info["legend_h"] = legend_h

    if kind == "tach":  # LED centres: the phone view's angles (docs/gauge_model.md 3), radius V_LED_R
        R = cfg["led_ring"]
        count, arc = R["count"], R["arc_led_count"]
        pitch = 360 / count
        L["REF"].append(("circle", 0, 0, led_radius))
        L["BEHIND"] += [("circle", 0, 0, RING_OD / 2), ("circle", 0, 0, RING_ID / 2)]
        for k in range(count):
            x, y = pt(-(arc - 1) * pitch / 2 + k * pitch, led_radius)
            L["LED_CENTERS"] += [("line", (x - LED_MARK, y), (x + LED_MARK, y)),
                                 ("line", (x, y - LED_MARK), (x, y + LED_MARK))]
        # Clearance from each LED centre to the nearest numeral or legend outline point.
        pts = [q for c in L["NUMERALS"] + L["LEGEND"] for q in c]
        info["led_clear"] = min(math.hypot(px - x, py - y)
                                for x, y in (pt(-(arc - 1) * pitch / 2 + k * pitch, led_radius) for k in range(count))
                                for px, py in pts)
    info["face_d"] = 2 * V_FACE_R * u
    info["bezel_d"] = 2 * V_BEZEL_R * u
    return L, info


# ------------------------------------------------------------------ whole faceplate
def rect(cx, cy, w, h):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def shifted(layers, dx):
    out = {}
    for k, items in layers.items():
        out[k] = []
        for it in items:
            if isinstance(it, tuple) and it[0] == "circle":
                out[k].append(("circle", it[1] + dx, it[2], it[3]))
            elif isinstance(it, tuple) and it[0] == "line":
                out[k].append(("line", (it[1][0] + dx, it[1][1]), (it[2][0] + dx, it[2][1])))
            else:
                out[k].append([(x + dx, y) for x, y in it])
    return out


def rect_to_point(cx, cy, w, h, px, py):
    """Distance from point (px, py) to the nearest point of a w x h rectangle centred on (cx, cy)."""
    dx = max(abs(px - cx) - w / 2, 0.0)
    dy = max(abs(py - cy) - h / 2, 0.0)
    return math.hypot(dx, dy)


def build_plate(speedo, tach, bezel_r):
    """Speedo left, tach right, centres on y = 0 (origin midway between the shafts), the OLED
    window centred between them OLED_WINDOW_Y above the axis, its PCB offset by
    OLED_WINDOW_OFFSET. The gauges sit just far enough apart that the window keeps
    WINDOW_MARGIN from both bezels. The PCB may sit behind a dial face; it must clear the ring.
    """
    vw, vh = OLED_VIEW
    pcx, pcy = 0.0, OLED_WINDOW_Y - OLED_WINDOW_OFFSET[1]
    wx, wy = pcx + OLED_WINDOW_OFFSET[0], pcy + OLED_WINDOW_OFFSET[1]
    # The bezels come closest to the window on its row nearest the gauge axis.
    y_near = 0.0 if wy - vh / 2 <= 0 <= wy + vh / 2 else min(abs(wy - vh / 2), abs(wy + vh / 2))
    half = math.sqrt(bezel_r ** 2 - y_near ** 2) + abs(wx) + vw / 2 + WINDOW_MARGIN

    L = {}
    for part in (shifted(speedo, -half), shifted(tach, half)):
        for k, items in part.items():
            L.setdefault(k, []).extend(items)
    L.setdefault("CUTOUT", []).append(rect(wx, wy, vw, vh))
    L["REF"].append(rect(wx, wy, *OLED_ACTIVE))
    L["BEHIND"].append(rect(pcx, pcy, *OLED_PCB))

    ring_clear = rect_to_point(pcx, pcy, *OLED_PCB, half, 0) - RING_OD / 2
    if half < bezel_r:
        raise ValueError(f"the bezels overlap: gauge centres {2 * half:.1f} mm apart")
    if ring_clear < RING_CLEAR:
        raise ValueError(f"OLED PCB is {ring_clear:.1f} mm from the LED ring")

    x0 = -half - bezel_r - PLATE_MARGIN
    x1 = half + bezel_r + PLATE_MARGIN
    y1 = max(bezel_r, pcy + OLED_PCB[1] / 2) + PLATE_MARGIN
    y0 = min(-bezel_r, pcy - OLED_PCB[1] / 2) - PLATE_MARGIN
    L["BOUNDS"] = [rect((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0)]
    return L, {"spacing": 2 * half, "window": (wx, wy, vw, vh), "oal": x1 - x0, "oaw": y1 - y0,
               "ring_clear": ring_clear, "bounds": (x0, y0, x1, y1), "pcb": (pcx, pcy)}


def chosen_plate(cfg, led_radius=RING_LED_R):
    """The chosen faceplate (CHOSEN typeface): (plate layers, plate info, dial info, mm per unit)."""
    folder, _, font_path, _ = next(o for o in OPTIONS if o[0] == CHOSEN)
    face = Face(font_path)
    dials = {}
    for kind in ("speedo", "tach"):
        legend = LEGEND_OVERRIDES.get(folder, {}).get(kind, LEGENDS[kind])
        dials[kind] = build(cfg, kind, face, led_radius, legend)
    u = dials["tach"][1]["mm_per_unit"]
    pl, pi = build_plate(dials["speedo"][0], dials["tach"][0], V_BEZEL_R * u)
    return pl, pi, dials["tach"][1], u


# ------------------------------------------------------------------ output
LAYER_COLORS = {"FACE": 8, "TICKS": 7, "NUMERALS": 7, "LEGEND": 7, "LED_CENTERS": 3, "REF": 1,
                "BEHIND": 2, "CUTOUT": 4, "BOUNDS": 5}


def write_dxf(layers, path: Path):
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    doc.header["$MEASUREMENT"] = 1
    for name, color in LAYER_COLORS.items():
        doc.layers.add(name, color=color)
    msp = doc.modelspace()
    for layer, items in layers.items():
        for it in items:
            a = {"layer": layer}
            if isinstance(it, tuple) and it[0] == "circle":
                msp.add_circle((it[1], it[2]), it[3], dxfattribs=a)
            elif isinstance(it, tuple) and it[0] == "line":
                msp.add_line(it[1], it[2], dxfattribs=a)
            else:
                msp.add_lwpolyline([(round(x, 4), round(y, 4)) for x, y in it], close=True, dxfattribs=a)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(path)


def svg(layers, size_mm):
    """Preview of one dial (dark face, light marks), mm coordinates, y flipped."""
    h = size_mm / 2
    poly = lambda cs: "".join("M" + "L".join(f"{x:.3f},{-y:.3f}" for x, y in c) + "Z" for c in cs)
    leds = [it for it in layers["LED_CENTERS"]][::2]
    s = [f'<svg viewBox="{-h} {-h} {size_mm} {size_mm}" xmlns="http://www.w3.org/2000/svg">',
         f'<circle r="{layers["REF"][0][3]:.3f}" fill="#3a3d42"/>',
         f'<circle r="{layers["FACE"][0][3]:.3f}" fill="#0d0e10"/>']
    for ln in leds:
        x, y = (ln[1][0] + ln[2][0]) / 2, ln[1][1]
        s.append(f'<circle cx="{x:.3f}" cy="{-y:.3f}" r="2" fill="#1f2a1f" stroke="#4caf50" stroke-width=".3"/>')
    s.append(f'<path d="{poly(layers["TICKS"])}" fill="#f2f2f2"/>')
    s.append(f'<path d="{poly(layers["NUMERALS"] + layers["LEGEND"])}" fill="#f2f2f2" fill-rule="evenodd"/>')
    s.append(f'<circle r="{layers["REF"][1][3]:.3f}" fill="#2a2c30" stroke="#666" stroke-width=".2"/>')
    s.append("</svg>")
    return "".join(s)


def plate_svg(L, info, bezel_r, hub_r):
    """Preview of the whole faceplate; parts behind the face dashed yellow."""
    x0, y0, x1, y1 = info["bounds"]
    poly = lambda cs: "".join("M" + "L".join(f"{x:.3f},{-y:.3f}" for x, y in c) + "Z" for c in cs)
    s = [f'<svg viewBox="{x0 - 2:.2f} {-y1 - 2:.2f} {x1 - x0 + 4:.2f} {y1 - y0 + 4:.2f}" xmlns="http://www.w3.org/2000/svg">',
         f'<path d="{poly(L["BOUNDS"])}" fill="#26282c" stroke="#555" stroke-width=".4"/>']
    for f in L["FACE"]:
        s.append(f'<circle cx="{f[1]:.3f}" r="{bezel_r:.3f}" fill="#3a3d42"/>'
                 f'<circle cx="{f[1]:.3f}" r="{f[3]:.3f}" fill="#0d0e10"/>')
    for ln in L["LED_CENTERS"][::2]:
        x, y = (ln[1][0] + ln[2][0]) / 2, ln[1][1]
        s.append(f'<circle cx="{x:.3f}" cy="{-y:.3f}" r="2" fill="#1f2a1f" stroke="#4caf50" stroke-width=".3"/>')
    s.append(f'<path d="{poly(L["TICKS"])}" fill="#f2f2f2"/>')
    s.append(f'<path d="{poly(L["NUMERALS"] + L["LEGEND"])}" fill="#f2f2f2" fill-rule="evenodd"/>')
    for f in L["FACE"]:
        s.append(f'<circle cx="{f[1]:.3f}" r="{hub_r:.3f}" fill="#2a2c30" stroke="#666" stroke-width=".2"/>')
    s.append(f'<path d="{poly(L["CUTOUT"])}" fill="#05070c" stroke="#5ac8fa" stroke-width=".4"/>')
    dash = 'fill="none" stroke="#e8c547" stroke-width=".35" stroke-dasharray="2 1.2"'
    for it in L["BEHIND"]:
        if isinstance(it, tuple):
            s.append(f'<circle cx="{it[1]:.3f}" cy="{-it[2]:.3f}" r="{it[3]:.3f}" {dash}/>')
        else:
            s.append(f'<path d="{poly([it])}" {dash}/>')
    s.append("</svg>")
    return "".join(s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--led-radius", type=float, default=RING_LED_R,
                    help=f"LED ring centre-circle radius, mm (default {RING_LED_R:.2f}, from Adafruit's board file)")
    ap.add_argument("--all", action="store_true", help="every typeface option, not just CHOSEN")
    ap.add_argument("--out", type=Path, default=ROOT / "samples" / "faceplate")
    ap.add_argument("--html", type=Path, default=ROOT / "samples" / "faceplate_fonts.html")
    args = ap.parse_args()

    cfg = json.loads((ROOT / "config" / "gauge.json").read_text(encoding="utf-8"))
    cards, summary, plates = [], None, []
    options = OPTIONS if args.all else [o for o in OPTIONS if o[0] == CHOSEN]
    for folder, name, font_path, why in options:
        face = Face(font_path)
        dials = []
        for kind in ("speedo", "tach"):
            legend = LEGEND_OVERRIDES.get(folder, {}).get(kind, LEGENDS[kind])
            layers, info = build(cfg, kind, face, args.led_radius, legend)
            write_dxf(layers, args.out / folder / f"{kind}.dxf")
            dials.append((kind, layers, info))
            pulled = f", numerals pulled in {info['pulled']:.1f} mm to clear the ticks" if info["pulled"] > 0.05 else ""
            leds = f", LED centres >= {info['led_clear']:.1f} mm from any numeral" if "led_clear" in info else ""
            print(f"{folder}/{kind}.dxf  digits {info['digit_h']:.2f} mm{pulled}{leds}")
        summary = dials[1][2]
        size = 2 * (V_BEZEL_R * summary["mm_per_unit"] + 1)
        if folder == CHOSEN:
            u = summary["mm_per_unit"]
            pl, pi = build_plate(dials[0][1], dials[1][1], V_BEZEL_R * u)
            write_dxf(pl, args.out / folder / "faceplate.dxf")
            plates.append(("center", pl, pi, V_BEZEL_R * u, V_HUB_R * u))
            print(f"{folder}/faceplate.dxf  OAL {pi['oal']:.1f} x OAW {pi['oaw']:.1f} mm, "
                  f"gauge centres {pi['spacing']:.1f} mm apart, OLED PCB {pi['ring_clear']:.1f} mm from the ring")
        notes = "".join(f"<li>{k}: digits {i['digit_h']:.1f} mm"
                        + (f", pulled in {i['pulled']:.1f} mm" if i["pulled"] > 0.05 else "") + "</li>"
                        for k, _, i in dials)
        cards.append(f'<section><h2>{folder[0]} · {name}</h2><p>{why}</p><div class="pair">'
                     + "".join(f"<figure>{svg(l, size)}<figcaption>{k}</figcaption></figure>" for k, l, _ in dials)
                     + f'</div><ul>{notes}</ul><p class="file">samples/faceplate/{folder}/</p></section>')

    t = summary["ticks"]
    inch = lambda mm: f"{mm:.1f} mm ({mm / 25.4:.2f}″)"
    names = {"center": f"OLED between the gauges, window centre {OLED_WINDOW_Y:g} mm above the gauge axis"}
    plate_cards = "".join(
        f'<section class="wide"><h2>{names[k]}</h2><figure>{plate_svg(pl, pi, br, hr)}</figure>'
        f'<ul><li>Overall: <b>{inch(pi["oal"])} long × {inch(pi["oaw"])} wide</b> '
        f'({PLATE_MARGIN:.0f} mm border)</li><li>Gauge centres {pi["spacing"]:.1f} mm apart</li>'
        f'<li>OLED PCB {pi["ring_clear"]:.1f} mm clear of the LED ring</li></ul>'
        f'<p class="file">samples/faceplate/{CHOSEN}/faceplate.dxf</p></section>'
        for k, pl, pi, br, hr in plates)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Faceplate Artwork</title>
<style>
:root{{--bg:#f4f4f2;--fg:#1b1c1e;--mut:#5f6368;--card:#fff;--line:#ddd}}
@media (prefers-color-scheme:dark){{:root{{--bg:#141517;--fg:#e8e8e6;--mut:#9aa0a6;--card:#1d1f22;--line:#33363a}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:24px 16px}}
h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:17px;margin:0}}
.lede{{color:var(--mut);margin:0 0 20px;max-width:75ch}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,520px),1fr));gap:16px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}}
section p{{margin:4px 0;color:var(--mut)}} .pair{{display:flex;gap:8px}}
figure{{margin:8px 0 0;flex:1}} figure svg{{width:100%;height:auto;display:block}}
figcaption{{text-align:center;color:var(--mut);font-size:13px}}
.one{{grid-template-columns:1fr}}
ul{{margin:6px 0 0;padding-left:18px;color:var(--mut);font-size:13px}} .file{{font:12px ui-monospace,monospace}}
</style></head><body><main>
<h1>Faceplate artwork</h1>
<p class="lede">Rendered from the same outlines written to the DXF files. Face
{summary['face_d']:.1f} mm across, scaled so the LED ring's centre circle ({args.led_radius:.1f} mm radius, the
green circles, drawn 4 mm across) sits inside the numerals. LED centres are at least {summary['led_clear']:.1f} mm
from any numeral. Major ticks {t['major'][0]:.2f} × {t['major'][1]:.1f} mm, minor {t['minor'][0]:.2f} × {t['minor'][1]:.1f} mm.
Shown enlarged.</p>
<div class="grid">{''.join(cards)}</div>
<h1 style="margin-top:28px">Whole faceplate</h1>
<p class="lede">Each gauge is {inch(summary['bezel_d'])} across its bezel ({inch(summary['face_d'])} face). Cyan: the
OLED window ({OLED_VIEW[0]} × {OLED_VIEW[1]} mm viewing area). Dashed yellow: parts behind the face (the LED ring,
{RING_OD} / {RING_ID} mm, and the OLED's {OLED_PCB[0]} × {OLED_PCB[1]} mm PCB, its window {OLED_WINDOW_TOP_INSET:.0f} mm below its top edge).</p>
<div class="grid one">{plate_cards}</div></main></body></html>
"""
    args.html.write_text(page, encoding="utf-8")
    print(f"face {summary['face_d']:.1f} mm, mm/unit {summary['mm_per_unit']:.4f}; preview {args.html.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
