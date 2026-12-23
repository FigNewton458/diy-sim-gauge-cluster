"""Generate docs/wiring_diagrams.html: block wiring diagrams and chip pinouts for M2, and the whole build.

    .venv\\Scripts\\python.exe tools\\gen_wiring_diagrams.py

The pin assignments must match firmware/src/pins.h and docs/wiring.md. Every diagram is
inline SVG drawn from the tables below, so a pin change is one edit here.
"""

from __future__ import annotations

import math
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "wiring_diagrams.html"

# Raspberry Pi Pico / Pico 2 physical pins 1..40 (identical on both boards).
PICO = {
    1: "GP0", 2: "GP1", 3: "GND", 4: "GP2", 5: "GP3", 6: "GP4", 7: "GP5", 8: "GND", 9: "GP6", 10: "GP7",
    11: "GP8", 12: "GP9", 13: "GND", 14: "GP10", 15: "GP11", 16: "GP12", 17: "GP13", 18: "GND", 19: "GP14",
    20: "GP15", 21: "GP16", 22: "GP17", 23: "GND", 24: "GP18", 25: "GP19", 26: "GP20", 27: "GP21", 28: "GND",
    29: "GP22", 30: "RUN", 31: "GP26", 32: "GP27", 33: "GND", 34: "GP28", 35: "ADC_VREF", 36: "3V3 OUT",
    37: "3V3_EN", 38: "GND", 39: "VSYS", 40: "VBUS",
}
# Pins used in M2 -> wire colour class.
PICO_USED = {40: "p5", 38: "gnd", 36: "p3", 18: "gnd", 14: "s0", 15: "s1", 16: "s2", 17: "s3", 29: "s4"}
PICO_AVOID = {37, 39}
# Every pin the finished cluster uses: speedo 14-17, tach 19-22 (same colours), OLED 6-7, ring 29.
PICO_FULL = {40: "p5", 38: "gnd", 36: "p3", 14: "s0", 15: "s1", 16: "s2", 17: "s3", 19: "s0", 20: "s1", 21: "s2",
             22: "s3", 6: "sda", 7: "scl", 29: "s4"}

L293D = {1: "1,2EN", 2: "1A (IN1)", 3: "1Y (OUT1)", 4: "GND", 5: "GND", 6: "2Y (OUT2)", 7: "2A (IN2)",
         8: "VCC2 motor", 9: "3,4EN", 10: "3A (IN3)", 11: "3Y (OUT3)", 12: "GND", 13: "GND",
         14: "4Y (OUT4)", 15: "4A (IN4)", 16: "VCC1 logic"}
L293D_CLS = {1: "p5", 8: "p5", 9: "p5", 16: "p5", 4: "gnd", 5: "gnd", 12: "gnd", 13: "gnd",
             2: "s0", 7: "s1", 10: "s2", 15: "s3", 3: "ca", 6: "ca", 11: "cb", 14: "cb"}

AHCT125 = {1: "1OE", 2: "1A", 3: "1Y", 4: "2OE", 5: "2A", 6: "2Y", 7: "GND", 8: "3Y", 9: "3A", 10: "3OE",
           11: "4Y", 12: "4A", 13: "4OE", 14: "VCC"}
AHCT_CLS = {14: "p5", 4: "p5", 10: "p5", 13: "p5", 7: "gnd", 1: "gnd", 5: "gnd", 9: "gnd", 12: "gnd",
            2: "s4", 3: "s4"}

STUB = 14


class Svg:
    def __init__(self, w: int, h: int, label: str) -> None:
        self.w, self.h, self.label = w, h, label
        self.under: list[str] = []  # wires (drawn first, with a halo)
        self.over: list[str] = []   # blocks, pins, text

    def text(self, x, y, s, cls="t", anchor="start", rot=None):
        tr = f' transform="rotate({rot} {x} {y})"' if rot else ""
        self.over.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}"{tr}>{escape(str(s))}</text>')

    def dot(self, x, y, cls):
        self.over.append(f'<circle cx="{x}" cy="{y}" r="4.5" class="dot {cls}"/>')

    def wire(self, pts, cls, dots=()):
        d = " ".join(f"{x},{y}" for x, y in pts)
        self.under.append(f'<polyline points="{d}" class="halo"/><polyline points="{d}" class="w {cls}"/>')
        for x, y in dots:
            self.dot(x, y, cls)

    def bus(self, y, x0, x1, cls, label, dim=False):
        extra = " dim" if dim else ""
        self.under.append(f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" class="bus {cls}{extra}"/>')
        self.text(x0, y - 8, label, "bl" + extra)

    def render(self) -> str:
        return (f'<svg viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(self.label)}">'
                + "".join(self.under) + "".join(self.over) + "</svg>")


def block(svg: Svg, x, y, w, h, title, sub, pins, dashed=False, label_up=0):
    """pins: (side, key, num, name, pos, cls). Returns key -> outer end of the pin stub.

    label_up lifts the title and subtitle, to clear the names of pins on the bottom edge.
    """
    svg.over.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" class="blk{" dash" if dashed else ""}"/>')
    svg.text(x + w / 2, y + h - 30 - label_up, title, "bt", "middle")
    if sub:
        svg.text(x + w / 2, y + h - 14 - label_up, sub, "bs", "middle")
    ends = {}
    for side, key, num, name, pos, cls in pins:
        if side == "top":
            px, py, ex, ey = pos, y, pos, y - STUB
            svg.text(pos, y + 15, name, "pn", "middle")
            if num != "":
                svg.text(pos + 4, y - 4, num, "pnum")
        elif side == "bottom":
            px, py, ex, ey = pos, y + h, pos, y + h + STUB
            svg.text(pos, y + h - 7, name, "pn", "middle")
            if num != "":
                svg.text(pos + 4, y + h + 12, num, "pnum")
        elif side == "left":
            px, py, ex, ey = x, pos, x - STUB, pos
            svg.text(x + 7, pos + 4, name, "pn")
            if num != "":
                svg.text(x - 4, pos - 5, num, "pnum", "end")
        else:
            px, py, ex, ey = x + w, pos, x + w + STUB, pos
            svg.text(x + w - 7, pos + 4, name, "pn", "end")
            if num != "":
                svg.text(x + w + 4, pos - 5, num, "pnum")
        svg.over.append(f'<line x1="{px}" y1="{py}" x2="{ex}" y2="{ey}" class="stub {cls}"/>')
        ends[key] = (ex, ey)
    return ends


def coil(svg: Svg, x, y0, y1, label):
    """A coil symbol (bumps) running vertically from y0 to y1 at x."""
    n, seg = 4, (y1 - y0) / 4
    d = f"M{x},{y0} " + " ".join(f"a{seg / 2},{seg / 2} 0 0 1 0,{seg}" for _ in range(n))
    svg.over.append(f'<path d="{d}" class="coil"/>')
    svg.text(x + 18, (y0 + y1) / 2 + 4, label, "bs")


def motor(svg: Svg, x, ys):
    top, bot = ys[0] - 50, ys[3] + 70
    e = block(svg, x, top, 170, bot - top, "X27.168 motor", "your wire labels", [
        ("left", "A1", "", "A1", ys[0], "ca"), ("left", "A2", "", "A2", ys[1], "ca"),
        ("left", "B1", "", "B1", ys[2], "cb"), ("left", "B2", "", "B2", ys[3], "cb")])
    for y0, y1, lab in ((ys[0], ys[1], "coil A"), (ys[2], ys[3], "coil B")):
        svg.over.append(f'<path d="M{x + 30},{y0} H{x + 60} M{x + 30},{y1} H{x + 60}" class="lead"/>')
        coil(svg, x + 60, y0, y1, lab)
    svg.text(x + 85, ys[1] + 24, "230–290 Ω each", "bs")
    return e


def resistor(svg: Svg, x, y, cls):
    svg.over.append(f'<rect x="{x}" y="{y - 8}" width="44" height="16" rx="2" class="res"/>')
    svg.text(x + 22, y - 14, "330 Ω", "bs", "middle")
    return (x, y), (x + 44, y)


def capacitor(svg: Svg, x, y_top, y_bot):
    """Polarised cap between a 5V bus (y_top) and a GND bus (y_bot)."""
    mid = (y_top + y_bot) / 2
    svg.wire([(x, y_top), (x, mid - 7)], "p5", dots=[(x, y_top)])
    svg.wire([(x, mid + 7), (x, y_bot)], "gnd", dots=[(x, y_bot)])
    svg.over.append(f'<line x1="{x - 14}" y1="{mid - 7}" x2="{x + 14}" y2="{mid - 7}" class="plate"/>')
    svg.over.append(f'<path d="M{x - 14},{mid + 10} Q{x},{mid + 2} {x + 14},{mid + 10}" class="plate"/>')
    svg.text(x - 20, mid - 6, "+", "bt", "end")
    svg.text(x + 22, mid - 3, "1000 µF", "bs")
    svg.text(x + 22, mid + 11, "stripe (−) to GND", "bs")


def ring_leds(svg: Svg, cx, cy, r=52):
    for i in range(24):
        a = 2 * math.pi * i / 24
        svg.over.append(f'<circle cx="{cx + r * math.sin(a):.1f}" cy="{cy - r * math.cos(a):.1f}" r="4" class="led"/>')


# The ring has six pads: DIN, DOUT, and two each of 5V and GND (the duplicates are for chaining
# rings). Only DIN and one 5V/GND pair get wires; the spares are drawn grey on the right edge.
def ring_spares(y):
    return [("right", "DOUT", "", "DOUT", y, "un"), ("right", "5V2", "", "5V", y + 25, "un"),
            ("right", "GND2", "", "GND", y + 50, "un")]


def ring_block(svg: Svg, x, y, din_y):
    w, h = 200, 250
    e = block(svg, x, y, w, h, "LED ring (24)", "Adafruit 1586", [
        ("top", "5V", "", "5V", x + 60, "p5"), ("top", "GND", "", "GND", x + 140, "gnd"),
        ("left", "DIN", "", "DIN", din_y, "s4")] + ring_spares(y + 25))
    ring_leds(svg, x + w / 2 + 10, y + 105)
    svg.text(x + w / 2, y + h + 22, "grey pads: spare, leave empty", "bs", "middle")
    return e


def coil_h(svg: Svg, x0, x1, y, label):
    """A coil symbol (bumps) running horizontally from x0 to x1 at y."""
    seg = (x1 - x0) / 4
    d = f"M{x0},{y} " + " ".join(f"a{seg / 2},{seg / 2} 0 0 1 {seg},0" for _ in range(4))
    svg.over.append(f'<path d="{d}" class="coil"/>')
    svg.text((x0 + x1) / 2, y + 20, label, "bs", "middle")


def motor_below(svg: Svg, x, y, w, xs, title):
    """An X27 with its four wires on the top edge, for a motor drawn under its driver."""
    keys = (("A1", "ca"), ("A2", "ca"), ("B1", "cb"), ("B2", "cb"))
    e = block(svg, x, y, w, 170, title, "230–290 Ω coils · your wire labels",
              [("top", k, "", k, px, c) for (k, c), px in zip(keys, xs)])
    yc = y + 62
    for x0, x1, lab in ((xs[0], xs[1], "coil A"), (xs[2], xs[3], "coil B")):
        svg.over.append(f'<path d="M{x0},{y + 22} V{yc} M{x1},{y + 22} V{yc}" class="lead"/>')
        coil_h(svg, x0, x1, yc, lab)
    return e


# ---------------------------------------------------------------------------- diagrams

def rails_diagram() -> str:
    s = Svg(1060, 560, "Breadboard rails and the Pico 2's power pins")
    y5, yg, y3, yg2 = 50, 92, 470, 512
    s.bus(y5, 30, 1030, "p5", "TOP + rail = 5V  (from Pico pin 40, VBUS)")
    s.bus(yg, 30, 1030, "gnd", "TOP − rail = GND  (from Pico pin 38)")
    s.bus(y3, 30, 1030, "p3", "BOTTOM + rail = 3V3  (from Pico pin 36, 3V3 OUT)")
    s.bus(yg2, 30, 1030, "gnd", "BOTTOM − rail = GND  (from Pico pin 18)")
    # Pico drawn as it sits on the breadboard: USB to the left, top row 40..21, bottom row 1..20.
    bx, by, bw, bh, step = 170, 200, 640, 150, 31
    s.over.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="8" class="blk board"/>')
    s.over.append(f'<rect x="{bx - 26}" y="{by + bh / 2 - 18}" width="34" height="36" rx="4" class="usb"/>')
    s.text(bx - 30, by + bh / 2 + 52, "USB", "bs", "middle")
    s.text(bx + 200, by + bh + 52, "Raspberry Pi Pico 2 (top view, USB to the left)", "bt", "middle")
    xs = {}
    for i in range(20):
        x = bx + 25 + i * step
        top_pin, bot_pin = 40 - i, 1 + i
        for pin, py, ny, nm_y, rot_y in ((top_pin, by, by - 6, by + 10, by + 12), (bot_pin, by + bh, by + bh + 16, by + bh - 10, by + bh - 12)):
            cls = PICO_USED.get(pin, "un")
            s.over.append(f'<rect x="{x - 5}" y="{py - 5}" width="10" height="10" class="pin {cls}{" avoid" if pin in PICO_AVOID else ""}"/>')
            s.text(x, ny, pin, "pnum" + (" on" if pin in PICO_USED else ""), "middle")
            name = PICO[pin]
            if py == by:
                s.text(x + 3, by + 14, name, "pv" + (" on" if pin in PICO_USED else ""), "end", rot=-90)
            else:
                s.text(x + 3, by + bh - 14, name, "pv" + (" on" if pin in PICO_USED else ""), "start", rot=-90)
            xs[pin] = x
    s.wire([(xs[40], by - 5), (xs[40], y5)], "p5", dots=[(xs[40], y5)])
    s.wire([(xs[38], by - 5), (xs[38], yg)], "gnd", dots=[(xs[38], yg)])
    s.wire([(xs[36], by - 5), (xs[36], 150), (110, 150), (110, y3)], "p3", dots=[(110, y3)])
    s.wire([(xs[18], by + bh + 5), (xs[18], yg2)], "gnd", dots=[(xs[18], yg2)])
    s.wire([(990, yg), (990, yg2)], "gnd", dots=[(990, yg), (990, yg2)])
    for i, line in enumerate(("jumper:", "top GND", "to bottom", "GND")):
        s.text(1000, 290 + i * 15, line, "bs")
    return s.render()


def pico_block(s: Svg, x, y, h, top_pins, right_pins):
    pins = [("top", f"p{n}", n, PICO[n], px, PICO_USED[n]) for n, px in top_pins]
    pins += [("right", f"p{n}", n, PICO[n], py, PICO_USED[n]) for n, py in right_pins]
    return block(s, x, y, 210, h, "Pico 2", "pin number outside, name inside", pins)


def buses(s: Svg, w, three=True, dim3=False):
    s.bus(50, 30, w - 30, "p5", "5V  (top + rail)")
    s.bus(92, 30, w - 30, "gnd", "GND  (top or bottom − rail)")
    if three:
        s.bus(134, 30, w - 30, "p3", "3V3  (bottom + rail)" + ("  — not used with the L293D" if dim3 else ""), dim=dim3)
    return {"p5": 50, "gnd": 92, "p3": 134}


SIG = [290, 334, 378, 422]


def tb6612_diagram() -> str:
    s = Svg(1100, 560, "Pico 2 to TB6612 to X27 motor")
    b = buses(s, 1100)
    p = pico_block(s, 60, 200, 300, [(40, 100), (38, 160), (36, 220)], list(zip((14, 15, 16, 17), SIG)))
    for n, cls in ((40, "p5"), (38, "gnd"), (36, "p3")):
        ex, ey = p[f"p{n}"]
        s.wire([(ex, ey), (ex, b[cls])], cls, dots=[(ex, b[cls])])
    top = [("VM", "p5"), ("GND", "gnd"), ("VCC", "p3"), ("STBY", "p3"), ("PWMA", "p3"), ("PWMB", "p3")]
    tx0 = 490
    pins = [("top", k, "", k, tx0 + i * 44, c) for i, (k, c) in enumerate(top)]
    pins += [("left", k, "", k, y, c) for k, y, c in zip(("AIN1", "AIN2", "BIN1", "BIN2"), SIG, ("s0", "s1", "s2", "s3"))]
    pins += [("right", k, "", k, y, c) for k, y, c in zip(("A01", "A02", "B01", "B02"), SIG, ("ca", "ca", "cb", "cb"))]
    t = block(s, 460, 200, 270, 300, "SparkFun TB6612FNG", "wire by the labels printed on the board", pins, dashed=True)
    for k, c in top:
        ex, ey = t[k]
        s.wire([(ex, ey), (ex, b[c])], c, dots=[(ex, b[c])])
    for n, k, c in zip((14, 15, 16, 17), ("AIN1", "AIN2", "BIN1", "BIN2"), ("s0", "s1", "s2", "s3")):
        s.wire([p[f"p{n}"], t[k]], c)
    m = motor(s, 880, SIG)
    for k, mk, c in zip(("A01", "A02", "B01", "B02"), ("A1", "A2", "B1", "B2"), ("ca", "ca", "cb", "cb")):
        s.wire([t[k], m[mk]], c)
    return s.render()


def l293d_diagram() -> str:
    s = Svg(1100, 560, "Pico 2 to L293D to X27 motor")
    b = buses(s, 1100, dim3=True)
    p = pico_block(s, 60, 200, 300, [(40, 100), (38, 160)], list(zip((14, 15, 16, 17), SIG)))
    for n, cls in ((40, "p5"), (38, "gnd")):
        ex, ey = p[f"p{n}"]
        s.wire([(ex, ey), (ex, b[cls])], cls, dots=[(ex, b[cls])])
    top = [16, 8, 1, 9, 4, 5, 12, 13]
    short = {16: "VCC1", 8: "VCC2", 1: "1,2EN", 9: "3,4EN", 4: "GND", 5: "GND", 12: "GND", 13: "GND"}
    pins = [("top", n, n, short[n], 482 + i * 38, L293D_CLS[n]) for i, n in enumerate(top)]
    pins += [("left", n, n, nm, y, L293D_CLS[n]) for n, nm, y in zip((2, 7, 10, 15), ("1A", "2A", "3A", "4A"), SIG)]
    pins += [("right", n, n, nm, y, L293D_CLS[n]) for n, nm, y in zip((3, 6, 11, 14), ("1Y", "2Y", "3Y", "4Y"), SIG)]
    c = block(s, 460, 200, 310, 300, "L293D", "pin numbers = chip pins (see pinout)", pins)
    for n in top:
        ex, ey = c[n]
        cls = L293D_CLS[n]
        s.wire([(ex, ey), (ex, b[cls])], cls, dots=[(ex, b[cls])])
    for n, k in zip((14, 15, 16, 17), (2, 7, 10, 15)):
        s.wire([p[f"p{n}"], c[k]], L293D_CLS[k])
    m = motor(s, 900, SIG)
    for k, mk in zip((3, 6, 11, 14), ("A1", "A2", "B1", "B2")):
        s.wire([c[k], m[mk]], L293D_CLS[k])
    return s.render()


def ring_diagram(shifter: bool) -> str:
    s = Svg(1100, 470, "LED ring wiring" + (" through the level shifter" if shifter else ""))
    s.bus(50, 30, 1070, "p5", "5V  (top + rail)")
    s.bus(120, 30, 1070, "gnd", "GND  (top − rail)")
    b = {"p5": 50, "gnd": 120}
    din_y = 320
    p = pico_block(s, 60, 200, 220, [(40, 100), (38, 160)], [(29, din_y)])
    for n, cls in ((40, "p5"), (38, "gnd")):
        ex, ey = p[f"p{n}"]
        s.wire([(ex, ey), (ex, b[cls])], cls, dots=[(ex, b[cls])])
    src = p["p29"]
    if shifter:
        top = [14, 4, 10, 13, 7, 1, 5, 9, 12]
        pins = [("top", n, n, AHCT125[n], 432 + i * 30, AHCT_CLS[n]) for i, n in enumerate(top)]
        pins += [("left", 2, 2, "1A", din_y, "s4"), ("right", 3, 3, "1Y", din_y, "s4")]
        c = block(s, 410, 200, 290, 220, "74AHCT125", "level shifter", pins)
        for n in top:
            ex, ey = c[n]
            s.wire([(ex, ey), (ex, b[AHCT_CLS[n]])], AHCT_CLS[n], dots=[(ex, b[AHCT_CLS[n]])])
        s.wire([src, c[2]], "s4")
        src = c[3]
    rx = src[0] + 50
    r_in, r_out = resistor(s, rx, din_y, "s4")
    s.wire([src, r_in], "s4")
    ring_x = 850 if shifter else 700
    capacitor(s, ring_x - 130, 50, 120)
    rg = ring_block(s, ring_x, 190, din_y)
    s.wire([r_out, rg["DIN"]], "s4")
    for k, cls in (("5V", "p5"), ("GND", "gnd")):
        ex, ey = rg[k]
        s.wire([(ex, ey), (ex, b[cls])], cls, dots=[(ex, b[cls])])
    return s.render()


def full_diagram() -> str:
    """The finished cluster: Pico in the middle, a driver and needle each side, OLED and ring below."""
    w = 1240
    s = Svg(w, 1010, "Complete wiring: Pico 2, two TB6612 drivers, two X27 needles, OLED and LED ring")
    b = buses(s, w)
    y_low, y_gnd = 900, 970  # the rails again at the bottom, so the OLED and ring wires stay short

    def to_rail(end, cls, y):
        s.wire([end, (end[0], y)], cls, dots=[(end[0], y)])

    px, py, ph = 515, 200, 300
    pins = [("top", f"p{n}", n, PICO[n], x, PICO_FULL[n]) for n, x in ((40, 560), (38, 620), (36, 680))]
    pins += [("left", f"p{n}", n, PICO[n], y, PICO_FULL[n]) for n, y in zip((14, 15, 16, 17), SIG)]
    pins += [("right", f"p{n}", n, PICO[n], y, PICO_FULL[n]) for n, y in zip((19, 20, 21, 22), SIG)]
    pins += [("bottom", f"p{n}", n, PICO[n], x, PICO_FULL[n]) for n, x in ((6, 530), (7, 580), (29, 660))]
    p = block(s, px, py, 210, ph, "Pico 2", "pin number outside, name inside", pins, label_up=20)
    for n, cls in ((40, "p5"), (38, "gnd"), (36, "p3")):
        to_rail(p[f"p{n}"], cls, b[cls])

    power = [("VM", "p5"), ("GND", "gnd"), ("VCC", "p3"), ("STBY", "p3"), ("PWMA", "p3"), ("PWMB", "p3")]
    inputs = ("AIN1", "AIN2", "BIN1", "BIN2")
    outputs = (("A01", "ca"), ("A02", "ca"), ("B01", "cb"), ("B02", "cb"))
    colours = ("s0", "s1", "s2", "s3")
    for x, side, pico_pins, name, needle in ((110, "right", (14, 15, 16, 17), "TB6612 #1 · speedometer", "X27.168 · speedometer"),
                                             (860, "left", (19, 20, 21, 22), "TB6612 #2 · tachometer", "X27.168 · tachometer")):
        out_x = [x + 45 + i * 60 for i in range(4)]
        tb_pins = [("top", k, "", k, x + 25 + i * 44, c) for i, (k, c) in enumerate(power)]
        tb_pins += [(side, k, "", k, y, c) for k, y, c in zip(inputs, SIG, colours)]
        tb_pins += [("bottom", k, "", k, ox, c) for (k, c), ox in zip(outputs, out_x)]
        t = block(s, x, 200, 270, 300, name, "wire by the labels printed on the board", tb_pins, dashed=True, label_up=30)
        for k, c in power:
            to_rail(t[k], c, b[c])
        for n, k, c in zip(pico_pins, inputs, colours):
            s.wire([p[f"p{n}"], t[k]], c)
        m = motor_below(s, x, 600, 270, out_x, needle)
        for (k, c), mk in zip(outputs, ("A1", "A2", "B1", "B2")):
            s.wire([t[k], m[mk]], c)

    s.bus(y_low, 110, 505, "p3", "3V3 rail (same as the top)")
    s.bus(y_low, 720, 1130, "p5", "")
    s.text(800, y_low - 8, "5V rail (same as the top)", "bl")
    s.bus(y_gnd, 110, 1130, "gnd", "GND rail (same as the top)")

    oled_y = 590
    o = block(s, 425, oled_y, 170, 150, '1.3" SH1106 OLED', "wire by the printed labels", [
        ("top", "SDA", "", "SDA", 530, "sda"), ("top", "SCL", "", "SCL", 580, "scl"),
        ("bottom", "VCC", "", "VCC", 465, "p3"), ("bottom", "GND", "", "GND", 545, "gnd")], label_up=30)
    s.over.append(f'<rect x="450" y="{oled_y + 30}" width="120" height="44" rx="2" class="usb"/>')
    s.wire([p["p6"], o["SDA"]], "sda")
    s.wire([p["p7"], o["SCL"]], "scl")
    to_rail(o["VCC"], "p3", y_low)
    to_rail(o["GND"], "gnd", y_gnd)

    r = block(s, 625, 590, 200, 250, "LED ring (24)", "Adafruit 1586", [
        ("top", "DIN", "", "DIN", 725, "s4"), ("bottom", "GND", "", "GND", 685, "gnd"),
        ("bottom", "5V", "", "5V", 765, "p5")] + ring_spares(615), label_up=28)
    ring_leds(s, 725, 700)
    r_in, r_out = resistor(s, 672, 548, "s4")
    s.wire([p["p29"], (660, 548), r_in], "s4")
    s.wire([r_out, (725, 548), r["DIN"]], "s4")
    to_rail(r["GND"], "gnd", y_gnd)
    to_rail(r["5V"], "p5", y_low)
    capacitor(s, 1040, y_low, y_gnd)
    return s.render()


# ---------------------------------------------------------------------------- pinout cards

def pico_card() -> str:
    s = Svg(560, 640, "Raspberry Pi Pico 2 pinout, top view")
    bx, by, bw, row = 210, 70, 140, 26
    s.over.append(f'<rect x="{bx}" y="{by - 20}" width="{bw}" height="{20 * row + 30}" rx="8" class="blk board"/>')
    s.over.append(f'<rect x="{bx + bw / 2 - 18}" y="{by - 34}" width="36" height="26" rx="4" class="usb"/>')
    s.text(bx + bw / 2, by - 42, "USB", "bs", "middle")
    s.text(bx + bw / 2, by + 10 * row, "Pico 2", "bt", "middle")
    s.text(bx + bw / 2, by + 10 * row + 18, "top view", "bs", "middle")
    for i in range(20):
        y = by + i * row
        for pin, px, nx, anchor, numx in ((1 + i, bx, bx - 18, "end", bx + 14), (40 - i, bx + bw, bx + bw + 18, "start", bx + bw - 14)):
            cls = PICO_USED.get(pin, "un")
            on = pin in PICO_USED
            s.over.append(f'<rect x="{px - 6}" y="{y - 6}" width="12" height="12" class="pin {cls}{" avoid" if pin in PICO_AVOID else ""}"/>')
            s.text(numx, y + 4, pin, "pnum" + (" on" if on else ""), "middle")
            label = PICO[pin]
            if pin in PICO_AVOID:
                label += "  (don't use)"
            s.text(nx, y + 4, label, "pl" + (" on" if on else "") + (" warn" if pin in PICO_AVOID else ""), anchor)
    return s.render()


def dip_card(name, pins, cls_map, n, notes) -> str:
    """Horizontal DIP top view, notch on the left: bottom row 1..n/2 left to right, top row n..n/2+1."""
    half, step = n // 2, 88
    w = 140 + half * step
    s = Svg(w, 300, f"{name} pinout, top view, notch on the left")
    bx, by, bh = 60, 110, 80
    bw = half * step + 20
    s.over.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="4" class="blk chip"/>')
    s.over.append(f'<path d="M{bx},{by + bh / 2 - 12} a12,12 0 0 1 0,24" class="notch"/>')
    s.over.append(f'<circle cx="{bx + 22}" cy="{by + bh - 16}" r="5" class="pin1"/>')
    s.text(bx + bw / 2, by + bh / 2 + 5, name, "bt", "middle")
    for i in range(half):
        x = bx + 45 + i * step
        bot, top = 1 + i, n - i
        for pin, py, numy, namey in ((bot, by + bh, by + bh + 32, by + bh + 50), (top, by, by - 22, by - 40)):
            cls = cls_map.get(pin, "un")
            s.over.append(f'<rect x="{x - 7}" y="{py - (0 if py == by + bh else 14)}" width="14" height="14" class="pin {cls}"/>')
            s.text(x, numy, pin, "pnum on", "middle")
            s.text(x, namey, pins[pin], "pl on", "middle")
    for i, line in enumerate(notes):
        s.text(bx, 275 + i * 16, line, "bs")
    return s.render()


# ---------------------------------------------------------------------------- page

CSS = """
:root{
  /* Bench-manual layout: one column of numbered steps, each a full-width drawing plus its table. */
  --bg:#f4f6f7; --panel:#ffffff; --ink:#1d2329; --muted:#5d6872; --line:#c9d1d7; --accent:#1f6f8b;
  --w5v:#d0312d; --w3v:#e8890c; --wgnd:#20262b; --s0:#1c6dd0; --s1:#7b4fd6; --s2:#2b9348; --s3:#8a5a2b;
  --s4:#c99400; --sda:#6f8f00; --scl:#b0309a; --ca:#d6336c; --cb:#0b8a99; --unused:#b9c2c9; --halo:#ffffff; --warn:#c0392b;
  --display:"IBM Plex Sans Condensed","Arial Narrow",system-ui,sans-serif;
  --body:"IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;
  --mono:"IBM Plex Mono",ui-monospace,Consolas,monospace;
}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
  --bg:#13181c; --panel:#1b2228; --ink:#e3e8ec; --muted:#9aa6b0; --line:#34404a; --accent:#5fb4d2;
  --w5v:#ff5c57; --w3v:#ffa83d; --wgnd:#d5dbe0; --s0:#5aa2ff; --s1:#a98bff; --s2:#4fc274; --s3:#c9925a;
  --s4:#f0c419; --sda:#b7d334; --scl:#e36fd1; --ca:#ff6b9d; --cb:#33c6d6; --unused:#56636e; --halo:#1b2228; --warn:#ff6b5e; color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#13181c; --panel:#1b2228; --ink:#e3e8ec; --muted:#9aa6b0; --line:#34404a; --accent:#5fb4d2;
  --w5v:#ff5c57; --w3v:#ffa83d; --wgnd:#d5dbe0; --s0:#5aa2ff; --s1:#a98bff; --s2:#4fc274; --s3:#c9925a;
  --s4:#f0c419; --sda:#b7d334; --scl:#e36fd1; --ca:#ff6b9d; --cb:#33c6d6; --unused:#56636e; --halo:#1b2228; --warn:#ff6b5e; color-scheme:dark}
body{background:var(--bg);color:var(--ink);font:15px/1.55 var(--body);margin:0}
.wrap{max-width:1180px;margin:0 auto;padding-block:28px 64px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
h1{font:600 2.1rem/1.1 var(--display);letter-spacing:.01em;margin:0 0 6px;text-wrap:balance}
h2{font:600 1.45rem/1.2 var(--display);margin:0;text-wrap:balance}
.step{font:500 .78rem var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}
.lede{color:var(--muted);max-width:68ch;margin:0}
section{display:grid;gap:12px;margin-top:40px}
.fig{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;overflow-x:auto}
.fig svg{display:block;width:100%;min-width:760px;height:auto}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:16px}
.cards .fig svg{min-width:0}
.cards .fig.wide svg{min-width:560px}
.cap{font-size:.9rem;color:var(--muted);margin:8px 2px 0;max-width:80ch}
.rules{display:grid;gap:6px;background:var(--panel);border:1px solid var(--line);border-left:4px solid var(--warn);border-radius:8px;padding:12px 16px;max-width:80ch}
.rules p{margin:0}
.legend{display:flex;flex-wrap:wrap;gap:8px 18px;font:.82rem var(--mono);color:var(--muted)}
.legend span{display:inline-flex;align-items:center;gap:6px}
.legend i{display:inline-block;width:22px;height:4px;border-radius:2px}
table{border-collapse:collapse;font-size:.9rem;min-width:520px}
.tbl{overflow-x:auto}
th,td{text-align:left;padding:6px 12px 6px 0;border-bottom:1px solid var(--line);vertical-align:top}
th{font:600 .75rem var(--mono);letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
td code,p code{font:.88em var(--mono)}
/* svg */
.t,.pn,.pl,.pv,.bs,.bt,.bl,.pnum,.warn{fill:var(--ink)}
.pn{font:500 11px var(--mono)} .pl{font:12px var(--mono);fill:var(--muted)} .pl.on{fill:var(--ink);font-weight:600}
.pv{font:9.5px var(--mono);fill:var(--muted)} .pv.on{fill:var(--ink);font-weight:600}
.pnum{font:10px var(--mono);fill:var(--muted)} .pnum.on{fill:var(--ink);font-weight:600}
.bt{font:600 15px var(--display)} .bs{font:11.5px var(--body);fill:var(--muted)}
.bl{font:600 12px var(--mono)} .bl.dim{fill:var(--unused)}
.warn{font:600 11px var(--body);fill:var(--warn)} .pl.warn{fill:var(--warn)}
.blk{fill:var(--panel);stroke:var(--ink);stroke-width:1.6} .blk.dash{stroke-dasharray:7 4}
.board{fill:color-mix(in srgb,var(--s2) 10%,var(--panel))} .chip{fill:color-mix(in srgb,var(--ink) 8%,var(--panel))}
.usb{fill:var(--unused);stroke:var(--ink);stroke-width:1.2}
.notch{fill:var(--bg);stroke:var(--ink);stroke-width:1.4} .pin1{fill:var(--ink)}
.w{fill:none;stroke-width:3.2;stroke-linejoin:round;stroke-linecap:round}
.halo{fill:none;stroke:var(--halo);stroke-width:8;stroke-linejoin:round}
.bus{stroke-width:6;stroke-linecap:round} .bus.dim{opacity:.35}
.stub{stroke-width:3.2} .stub.un{stroke:var(--unused)}
.dot{stroke:var(--halo);stroke-width:1.5}
.pin{stroke:var(--ink);stroke-width:1}
.pin.un{fill:var(--panel);stroke:var(--unused)} .pin.avoid{stroke:var(--warn);stroke-width:2}
.coil,.lead{fill:none;stroke:var(--ink);stroke-width:2}
.res{fill:var(--panel);stroke:var(--ink);stroke-width:1.8}
.plate{fill:none;stroke:var(--ink);stroke-width:3}
.led{fill:color-mix(in srgb,var(--s4) 35%,var(--panel));stroke:var(--ink);stroke-width:.8}
.p5{stroke:var(--w5v);fill:var(--w5v)} .p3{stroke:var(--w3v);fill:var(--w3v)} .gnd{stroke:var(--wgnd);fill:var(--wgnd)}
.s0{stroke:var(--s0);fill:var(--s0)} .s1{stroke:var(--s1);fill:var(--s1)} .s2{stroke:var(--s2);fill:var(--s2)}
.s3{stroke:var(--s3);fill:var(--s3)} .s4{stroke:var(--s4);fill:var(--s4)} .sda{stroke:var(--sda);fill:var(--sda)} .scl{stroke:var(--scl);fill:var(--scl)} .ca{stroke:var(--ca);fill:var(--ca)} .cb{stroke:var(--cb);fill:var(--cb)}
.bl,.bs,.pnum,.pn,.warn{paint-order:stroke;stroke:var(--halo);stroke-width:4px;stroke-linejoin:round}
.w.p5,.w.p3,.w.gnd,.w.s0,.w.s1,.w.s2,.w.s3,.w.s4,.w.sda,.w.scl,.w.ca,.w.cb{fill:none}
"""


def table(rows, head=("From", "To", "Note")) -> str:
    h = "".join(f"<th>{escape(c)}</th>" for c in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tbl"><table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table></div>'


def legend() -> str:
    items = [("w5v", "5V"), ("wgnd", "GND"), ("w3v", "3V3"), ("s0", "GP10 / GP14"), ("s1", "GP11 / GP15"), ("s2", "GP12 / GP16"),
             ("s3", "GP13 / GP17"), ("s4", "GP22 / LED data"), ("sda", "GP4 / OLED SDA"), ("scl", "GP5 / OLED SCL"), ("ca", "motor coil A"), ("cb", "motor coil B")]
    return '<div class="legend">' + "".join(f'<span><i style="background:var(--{v})"></i>{escape(t)}</span>' for v, t in items) + "</div>"


def page() -> str:
    tb_rows = [
        ("TB6612 <b>VM</b>", "5V rail", "motor power"), ("TB6612 <b>VCC</b>", "<b>3V3</b> rail", "logic power"),
        ("TB6612 <b>GND</b> (any one)", "GND rail", ""), ("TB6612 <b>STBY</b>", "3V3 rail", "driver on"),
        ("TB6612 <b>PWMA</b>, <b>PWMB</b>", "3V3 rail", "both channels on"),
        ("Pico pin 14 (GP10)", "TB6612 <b>AIN1</b>", ""), ("Pico pin 15 (GP11)", "TB6612 <b>AIN2</b>", ""),
        ("Pico pin 16 (GP12)", "TB6612 <b>BIN1</b>", ""), ("Pico pin 17 (GP13)", "TB6612 <b>BIN2</b>", ""),
        ("TB6612 <b>A01</b> / <b>A02</b>", "motor A1 / A2", "coil A"), ("TB6612 <b>B01</b> / <b>B02</b>", "motor B1 / B2", "coil B")]
    l_rows = [
        ("L293D 1, 8, 9, 16", "5V rail", "enables, motor supply, logic supply"), ("L293D 4, 5, 12, 13", "GND rail", ""),
        ("Pico pin 14 (GP10)", "L293D 2 (1A)", ""), ("Pico pin 15 (GP11)", "L293D 7 (2A)", ""),
        ("Pico pin 16 (GP12)", "L293D 10 (3A)", ""), ("Pico pin 17 (GP13)", "L293D 15 (4A)", ""),
        ("L293D 3 (1Y) / 6 (2Y)", "motor A1 / A2", "coil A"), ("L293D 11 (3Y) / 14 (4Y)", "motor B1 / B2", "coil B")]
    r_rows = [
        ("Ring 5V", "5V rail", ""), ("Ring GND", "GND rail", ""),
        ("Pico pin 29 (GP22)", "330 Ω resistor", "the other resistor leg goes to ring DIN"),
        ("1000 µF capacitor", "across 5V and GND", "<b>stripe (−) to GND</b>, near the ring wires"),
        ("Ring DOUT, second 5V, second GND", "nothing", "spare pads, leave empty")]
    s_rows = [
        ("74AHCT125 14 (VCC)", "5V rail", ""), ("74AHCT125 7 (GND), 1 (1OE)", "GND rail", "OE low = channel 1 on"),
        ("74AHCT125 4, 10, 13", "5V rail", "unused channels off"), ("74AHCT125 5, 9, 12", "GND rail", "unused inputs tied"),
        ("Pico pin 29 (GP22)", "74AHCT125 2 (1A)", ""), ("74AHCT125 3 (1Y)", "330 Ω → ring DIN", "")]
    full_rows = [
        ("Pico pin 40 (VBUS)", "5V rail", "powers the motors and ring"), ("Pico pin 38 (GND)", "GND rail", ""),
        ("Pico pin 36 (3V3 OUT)", "3V3 rail", ""),
        ("Both TB6612s: <b>VM</b>", "5V rail", "motor power"),
        ("Both TB6612s: <b>VCC</b>, <b>STBY</b>, <b>PWMA</b>, <b>PWMB</b>", "3V3 rail", "logic power; driver always on"),
        ("Both TB6612s: <b>GND</b> (any one)", "GND rail", ""),
        ("Pico pins 14, 15, 16, 17 (GP10–13)", "TB6612 #1 <b>AIN1, AIN2, BIN1, BIN2</b>", "in that order"),
        ("TB6612 #1 <b>A01 / A02</b>, <b>B01 / B02</b>", "speedometer motor A1 / A2, B1 / B2", "coil A, coil B"),
        ("Pico pins 19, 20, 21, 22 (GP14–17)", "TB6612 #2 <b>AIN1, AIN2, BIN1, BIN2</b>", "in that order"),
        ("TB6612 #2 <b>A01 / A02</b>, <b>B01 / B02</b>", "tachometer motor A1 / A2, B1 / B2", "coil A, coil B"),
        ("OLED <b>VCC</b>", "<b>3V3</b> rail", "not 5V"), ("OLED <b>GND</b>", "GND rail", ""),
        ("Pico pin 6 (GP4)", "OLED <b>SDA</b>", ""), ("Pico pin 7 (GP5)", "OLED <b>SCL</b>", ""),
        ("Ring 5V", "5V rail", ""), ("Ring GND", "GND rail", ""),
        ("Pico pin 29 (GP22)", "330 Ω resistor", "the other resistor leg goes to ring DIN"),
        ("1000 µF capacitor", "across 5V and GND", "<b>stripe (−) to GND</b>, near the ring wires"),
        ("Ring DOUT, second 5V, second GND", "nothing", "spare pads, leave empty")]

    l293_notes = ["Notch (or dot) on the left. Pins 1–8 run along the bottom, left to right;",
                  "9–16 along the top, right to left. Pin 16 sits opposite pin 1."]
    ahct_notes = ["Same rule: notch on the left, pin 1 bottom left, pin 14 opposite it."]

    return f"""<title>Gauge Cluster Wiring</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans+Condensed:wght@500;600&family=IBM+Plex+Sans:wght@400;600&display=swap">
<style>{CSS}</style>
<div class="wrap">
<header style="display:grid;gap:10px">
  <div class="step">Sim gauge cluster · milestone 2</div>
  <h1>Gauge Cluster Wiring</h1>
  <p class="lede">Block diagrams for every M2 step, the physical pinouts of the Pico 2, L293D and 74AHCT125, and the complete cluster at the bottom of the page. The step-by-step checks and tests are in <code>docs/wiring.md</code>; this page shows what connects to what. Pin numbers match <code>firmware/src/pins.h</code>.</p>
  <div class="rules">
    <p><b>Unplug USB before changing any wire.</b> Plug back in only after the meter checks in <code>docs/wiring.md</code> pass.</p>
    <p>A dot means connected. Lines that cross without a dot are <b>not</b> connected.</p>
    <p>Wire colours are only for telling lines apart. Use whatever jumper colours you have.</p>
  </div>
  {legend()}
</header>

<section>
  <div class="step">M2.0 · breadboard rails</div>
  <h2>Power rails</h2>
  <div class="fig">{rails_diagram()}</div>
  <p class="cap">The Pico as it sits on the breadboard, USB to the left: pins 40→21 along the top edge, 1→20 along the bottom. Label the 5V and 3V3 rails with tape. If your board's rails are split in the middle, bridge each one (see wiring.md M2.0). Never wire pin 37 (3V3_EN) or pin 39 (VSYS).</p>
</section>

<section>
  <div class="step">Pinouts</div>
  <h2>Chip and board pinouts (top view)</h2>
  <div class="cards">
    <div class="fig">{pico_card()}<p class="cap">Coloured pins are the ones M2 uses. The GP names are printed on the underside of the Pico.</p></div>
    <div style="display:grid;gap:16px;align-content:start">
      <div class="fig wide">{dip_card("L293D", L293D, L293D_CLS, 16, l293_notes)}</div>
      <div class="fig wide">{dip_card("74AHCT125", AHCT125, AHCT_CLS, 14, ahct_notes)}</div>
      <div class="fig"><p class="cap" style="margin:0"><b>SparkFun TB6612FNG</b>: 16 pins, labelled on the board: VM, VCC, GND ×3, STBY, AIN1, AIN2, PWMA, BIN1, BIN2, PWMB, A01, A02, B01, B02. Their order on your board isn't drawn here; always wire by the printed label.<br><br><b>LED ring pads</b> (back of the ring): six of them: Data Input, Data Output, and two each of Power 5V DC and Power Signal Ground (the second pair is for chaining rings). Wire Data Input and one 5V and one GND pad; leave the other three empty.<br><br><b>X27.168</b>: four pins with no printed numbers. Find the two coils with the meter (230–290 Ω across each coil, open between coils) and label the wires A1, A2, B1, B2 (wiring.md M2.2).</p></div>
    </div>
  </div>
</section>

<section>
  <div class="step">M2.3 · start here</div>
  <h2>One needle through the TB6612</h2>
  <div class="fig">{tb6612_diagram()}</div>
  {table(tb_rows)}
  <p class="cap">If <code>goto 470</code> turns the needle counterclockwise, swap A1 and A2 at A01/A02.</p>
</section>

<section>
  <div class="step">M2.5 · comparison test</div>
  <h2>The same needle through the L293D</h2>
  <div class="fig">{l293d_diagram()}</div>
  {table(l_rows)}
  <p class="cap">The 3V3 rail isn't used here. Keep any A1/A2 swap you made in M2.3.</p>
</section>

<section>
  <div class="step">M2.6</div>
  <h2>LED ring</h2>
  <div class="fig">{ring_diagram(False)}</div>
  {table(r_rows)}
</section>

<section>
  <div class="step">M2.6 · only if the ring flickers or shows wrong colours</div>
  <h2>LED ring through the 74AHCT125 level shifter</h2>
  <div class="fig">{ring_diagram(True)}</div>
  {table(s_rows)}
</section>

<section>
  <div class="step">M4 · the whole build</div>
  <h2>Complete cluster: both needles, LED ring and OLED</h2>
  <div class="fig">{full_diagram()}</div>
  {table(full_rows)}
  <p class="cap">The rails are drawn again at the bottom only to keep the wires short. They are the same 5V, GND and 3V3 rails from M2.0, including its jumper between the two GND rails, so no extra rail wiring is needed. The two needles use the same four wire colours, but they are separate wires on separate Pico pins. If a needle turns the wrong way, swap A1 and A2 at that motor's driver. If the ring needed the level shifter in M2.6, keep it: it goes between pin 29 and the 330 Ω resistor, as drawn in the diagram above.</p>
</section>
<p class="cap" style="margin-top:40px">Generated by <code>tools/gen_wiring_diagrams.py</code>. Edit that file, not this page.</p>
</div>
"""


def main() -> None:
    OUT.write_text(page(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
