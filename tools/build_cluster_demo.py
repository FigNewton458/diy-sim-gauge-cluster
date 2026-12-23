"""Build samples/cluster_demo.html: the chosen faceplate, animated.

The faceplate is the one tools/gen_faceplate.py writes to faceplate.dxf (same outlines,
same LED positions, same OLED window). On it, the needles, the 24 LEDs and the OLED are
driven by the real gauge model (pc/web/gauge_model.js), fed with the committed 2026-11-01
recordings run through the real shift learner, as the app would send them. So the red
(upshift) and blue (downshift) shift LEDs, the arc's per-car zones, the needle lag and the
OLED's gear flash, arrow, target gear, shift numbers and car logo all behave as on the
hardware (docs/gauge_model.md 5c, 5e, 5f). Each loop starts
with the boot: needles home and sweep while the ring plays its self-test and the OLED
shows the bar sweep and the game name (docs/gauge_model.md 3i, 5d). Opens by double-click: no server, no network.

Re-run after changing the faceplate, pc/web/gauge_model.js, pc/shift_point.py or the config:
    .venv/Scripts/python.exe tools/build_cluster_demo.py [OUT]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pc"))
sys.path.insert(0, str(REPO / "tools"))

from car_makes import CarLogos  # noqa: E402
from car_names import LIST_PATH, CarNames  # noqa: E402
import forza_fh6  # noqa: E402
from forza_fh6 import GAME  # noqa: E402
import gen_faceplate as fp  # noqa: E402
from recording import read_recording  # noqa: E402
from shift_point import ShiftPointLearner  # noqa: E402

CONFIG = REPO / "config" / "gauge.json"
RECORDINGS = [("Drive 1: 458, AZ-1", REPO / "pc" / "recordings" / "sample_2026-11-01.fh6rec"),
              ("Drive 2: downshifts", REPO / "pc" / "recordings" / "sample_downshift_2026-11-01.fh6rec")]
DEFAULT_OUT = REPO / "samples" / "cluster_demo.html"
FRAME_S = 1 / 30
GAP_S = 1.0  # no signal between recordings

# The phone view's needle (pc/web/gauge.js NEEDLE), in its viewBox units: tip at -76.
NEEDLE = [(-2.4, 14), (-1.1, -70), (0, -76), (1.1, -70), (2.4, 14)]
NEEDLE_HI = [(-0.5, 10), (-0.3, -70), (0, -74), (0.3, -70), (0.5, 10)]


def logo_path(line: str) -> str:
    """A B line as an SVG path in the 128 x 64 OLED's pixels, placed as gauge_ui draw_live does (5f)."""
    w, h, data = line.strip().split(",")[1:]
    w, h, raw = int(w), int(h), bytes.fromhex(data)
    if not w:
        return ""
    x0, y0, stride, out = 2 + (44 - w) // 2, (46 - h) // 2, (w + 7) // 8, []
    for y in range(h):
        row = "".join(f"{b:08b}" for b in raw[y * stride:(y + 1) * stride])[:w]
        x = 0
        while x < w:
            if row[x] == "1":
                run = len(row[x:]) - len(row[x:].lstrip("1"))
                out.append(f"M{x0 + x} {y0 + y}h{run}v1h-{run}z")
                x += run
            else:
                x += 1
    return "".join(out)


def capture() -> dict:
    """Telemetry at 30 Hz, as the bridge would send it: [t, mph, rpm, max_rpm, shift_rpm, gear, hint, shift_gear,
    race_on, steady_hint, steady_gear, up_rpm, down_rpm, logo index], plus the logos used, as SVG paths."""
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    learner = ShiftPointLearner.from_config(cfg)
    names = CarNames(LIST_PATH, REPO / "config" / "does-not-exist.json")  # the list only, not typed names
    car_logos = CarLogos(names.get, fallback=GAME[0])
    frames, marks, logos, logo_index = [], [], [], {}
    current_logo = -1  # like the PC app: only race_on frames can change it
    offset, next_frame, end = 0.0, 0.0, 0.0
    for label, path in RECORDINGS:
        marks.append({"t": round(offset, 3), "label": label})
        t0 = None
        for ts, packet in read_recording(path):
            t0 = ts if t0 is None else t0
            now = offset + ts - t0
            end = now
            t = learner.update(forza_fh6.decode(packet), now)
            if t.race_on:
                line = car_logos.line(t.car_id)
                if line not in logo_index:
                    logo_index[line] = len(logos)
                    logos.append(logo_path(line))
                current_logo = logo_index[line]
            if now >= next_frame:
                next_frame = now + FRAME_S
                frames.append([round(now, 3), round(t.speed_mph, 1), round(t.rpm), round(t.max_rpm),
                               round(t.shift_rpm), t.gear, t.shift_hint, t.shift_gear, int(t.race_on),
                               t.steady_hint, t.steady_gear, round(t.oled_up_rpm), round(t.oled_down_rpm), current_logo])
        offset = end + GAP_S
    return {"duration": round(end, 3), "frames": frames, "marks": marks, "logos": logos}


def plate_markup(cfg) -> tuple[str, dict]:
    pl, pi, _, u = fp.chosen_plate(cfg)
    x0, y0, x1, y1 = pi["bounds"]
    bezel_r, hub_r = fp.V_BEZEL_R * u, fp.V_HUB_R * u
    poly = lambda cs: "".join("M" + "L".join(f"{x:.3f},{-y:.3f}" for x, y in c) + "Z" for c in cs)
    pts = lambda ps: " ".join(f"{x * u:.3f},{y * u:.3f}" for x, y in ps)
    s = [f'<svg id="plate" viewBox="{x0 - 2:.2f} {-y1 - 2:.2f} {x1 - x0 + 4:.2f} {y1 - y0 + 4:.2f}" '
         'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="gauge cluster faceplate">',
         '<defs><radialGradient id="face" cx="50%" cy="42%" r="60%"><stop offset="0" stop-color="#1c1f23"/>'
         '<stop offset="1" stop-color="#07080a"/></radialGradient>'
         '<linearGradient id="bezel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6a6e74"/>'
         '<stop offset=".5" stop-color="#1c1d20"/><stop offset="1" stop-color="#45484d"/></linearGradient>'
         '<radialGradient id="hub" cx="40%" cy="35%" r="70%"><stop offset="0" stop-color="#4a4d52"/>'
         '<stop offset="1" stop-color="#0b0b0c"/></radialGradient></defs>',
         f'<path d="{poly(pl["BOUNDS"])}" fill="#202226"/>']
    centres = [f[1] for f in pl["FACE"]]  # speedo, tach
    for cx, f in zip(centres, pl["FACE"]):
        s.append(f'<circle cx="{cx:.3f}" r="{bezel_r:.3f}" fill="url(#bezel)"/>'
                 f'<circle cx="{cx:.3f}" r="{f[3]:.3f}" fill="url(#face)"/>')
    for k, ln in enumerate(pl["LED_CENTERS"][::2]):
        x, y = (ln[1][0] + ln[2][0]) / 2, ln[1][1]
        s.append(f'<circle data-halo="{k}" cx="{x:.3f}" cy="{-y:.3f}" r="4.2" opacity="0"/>'
                 f'<circle data-led="{k}" cx="{x:.3f}" cy="{-y:.3f}" r="2" fill="#16181a" stroke="#000" stroke-width=".3"/>')
    s.append(f'<path d="{poly(pl["TICKS"])}" fill="#f2f2f2"/>')
    s.append(f'<path d="{poly(pl["NUMERALS"] + pl["LEGEND"])}" fill="#f2f2f2" fill-rule="evenodd"/>')
    # OLED: window (viewing area, black glass) with the 128x64 panel on its active area.
    wx, wy, ww, wh = pi["window"]
    aw, ah = fp.OLED_ACTIVE
    s.append(f'<rect x="{wx - ww / 2:.3f}" y="{-wy - wh / 2:.3f}" width="{ww:.3f}" height="{wh:.3f}" rx=".6" '
             'fill="#020304" stroke="#3a3d42" stroke-width=".5"/>')
    mono = "Consolas, 'Cascadia Mono', 'Roboto Mono', ui-monospace, monospace"
    s.append(f'<svg id="scr" x="{wx - aw / 2:.3f}" y="{-wy - ah / 2:.3f}" width="{aw:.3f}" height="{ah:.3f}" viewBox="0 0 128 64">'
             '<rect data-gearbox class="gearbox" width="128" height="46" rx="6" visibility="hidden"/>'
             f'<text data-gear class="gear" x="64" y="40" text-anchor="middle" font-family="{mono}" font-weight="700" font-size="44" visibility="hidden">N</text>'
             '<path data-arrow class="gear" d="" visibility="hidden"/>'
             f'<text data-target class="gear" x="126" y="33" text-anchor="end" font-family="{mono}" font-weight="700" font-size="22" visibility="hidden"></text>'
             '<g data-live visibility="hidden"><path data-logo class="gear" d="" shape-rendering="crispEdges"/>'
             '<text data-up class="gear" x="96" y="11" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" font-size="10"></text>'
             '<text data-down class="gear" x="96" y="44" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" font-size="10"></text></g>'
             f'<text data-mph x="64" y="59" text-anchor="middle" font-family="{mono}" font-size="12" fill="#e8f4ff" visibility="hidden">0 mph</text>'
             f'<text data-nosig x="64" y="37" text-anchor="middle" font-family="{mono}" font-weight="700" font-size="14" fill="#e8f4ff">NO SIGNAL</text>'
             '<path data-bar d="" fill="#e8f4ff" visibility="hidden"/>'
             '<text data-game1 x="64" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" fill="#e8f4ff" visibility="hidden"></text>'
             '<text data-game2 x="64" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-weight="700" fill="#e8f4ff" visibility="hidden"></text>'
             '</svg>')
    for name, cx in zip(("speedo", "tach"), centres):
        s.append(f'<g transform="translate({cx:.3f},0)"><g data-needle="{name}">'
                 f'<polygon points="{pts(NEEDLE)}" fill="#ff5a14"/><polygon points="{pts(NEEDLE_HI)}" fill="#ffb27a" opacity=".6"/>'
                 f'</g><circle r="{hub_r:.3f}" fill="url(#hub)" stroke="#6b6f75" stroke-width=".6"/></g>')
    s.append("</svg>")
    return "".join(s), pi


PAGE = """<!doctype html>
<!-- Generated by tools/build_cluster_demo.py. Don't edit; re-run the tool. -->
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Cluster Demo</title>
<style>
:root { --bg:#f2f2f0; --fg:#1b1c1e; --mut:#5f6368; --btn:#fff; --line:#cfd2d6; --on:#1b1c1e; --onfg:#fff; }
@media (prefers-color-scheme: dark) { :root { --bg:#111214; --fg:#e8e8e6; --mut:#9aa0a6; --btn:#1d1f22; --line:#3a3d42; --on:#e8e8e6; --onfg:#111214; } }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, sans-serif; }
main { max-width:1200px; margin:0 auto; padding:20px 16px 32px; }
h1 { font-size:20px; margin:0 0 2px; }
.lede { color:var(--mut); margin:0 0 14px; max-width:80ch; }
#plate { width:100%; height:auto; display:block; }
.bar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:14px 0 6px; }
button { font:inherit; font-size:14px; padding:5px 12px; border-radius:6px; border:1px solid var(--line); background:var(--btn); color:var(--fg); cursor:pointer; }
button.on { background:var(--on); color:var(--onfg); border-color:var(--on); }
#time { margin-left:auto; color:var(--mut); font:13px ui-monospace, monospace; }
.gear { fill:#e8f4ff; } .gearbox { fill:#e8f4ff; }
#scr.flash .gear { fill:#000; }
</style></head><body><main>
<h1>Cluster demo</h1>
<p class="lede">The chosen faceplate (Arimo, LEDs inside the tach arc, OLED between the gauges), OVERALL.
Needles, LEDs and OLED run the real gauge model on two recorded FH6 drives, with the shift learner's
red (upshift) and blue (downshift) hints. Each loop starts with the boot: needle sweep, ring self-test,
and the OLED's bar sweep and game name. The OLED's shift numbers stay blank until the learner has mapped the car,
as they do in the game.</p>
PLATE
<div class="bar"><button id="play">Pause</button><button id="x1" class="on">1×</button><button id="x4">4×</button>
<button id="boot">Boot</button>MARKS<span id="time"></span></div>
</main>
<script>window.GAUGE_CONFIG = CONFIG; window.SAMPLE = DATA; window.GAUGE_GAME = GAMENAME;</script>
<script>MODEL</script>
<script>APP</script>
</body></html>
"""

APP = r"""
(function () {
  "use strict";
  var GM = window.GaugeModel, cfg = window.GAUGE_CONFIG, D = window.SAMPLE, F = D.frames;
  // Boot (spec 3i, 5d): firmware needle timing (homing = total + overshoot steps at 1 ms each,
  // sweep up, 200 ms hold, back down) with the ring self-test and the OLED bar + game name over
  // boot.anim_ms; the boot ends when both are done.
  var BOOT_MS = Number(cfg.boot.anim_ms), BAR_MS = Math.floor(BOOT_MS * 3 / 8);
  var HOME_MS = Number(cfg.motor.total_steps) + Number(cfg.motor.home_overshoot_steps);
  var root = document.getElementById("plate"), scr = document.getElementById("scr");
  var leds = [], halos = [];
  root.querySelectorAll("[data-led]").forEach(function (e) { leds[+e.dataset.led] = e; });
  root.querySelectorAll("[data-halo]").forEach(function (e) { halos[+e.dataset.halo] = e; });
  var needleS = root.querySelector('[data-needle="speedo"]'), needleT = root.querySelector('[data-needle="tach"]');
  var el = { box: scr.querySelector("[data-gearbox]"), gear: scr.querySelector("[data-gear]"), mph: scr.querySelector("[data-mph]"),
             nosig: scr.querySelector("[data-nosig]"), arrow: scr.querySelector("[data-arrow]"), target: scr.querySelector("[data-target]"),
             bar: scr.querySelector("[data-bar]"), game1: scr.querySelector("[data-game1]"), game2: scr.querySelector("[data-game2]"),
             live: scr.querySelector("[data-live]"), logo: scr.querySelector("[data-logo]"),
             up: scr.querySelector("[data-up]"), down: scr.querySelector("[data-down]") };
  var spd = new GM.Needle(cfg), tach = new GM.Needle(cfg), flash = new GM.GearFlash(cfg);
  var clock = 0, playT = 0, idx = 0, rate = 1, playing = true, lastTs = null, cache = {};
  var boot = null;  // {ms, phase, phaseMs} while booting
  function startBoot() { boot = { ms: 0, phase: "home", phaseMs: 0 }; spd.reset(); tach.reset(); flash.reset(); }
  startBoot();

  // pc/web/gauge.js ledDisplay: real WS2812 values are dim on a screen; lift them, keep the hue.
  function ledDisplay(rgb) {
    var m = Math.max(rgb[0], rgb[1], rgb[2]);
    if (m <= 0) return null;
    var level = Math.min(1, 1.8 * Math.pow(m / 255, 1 / 2.2)), k = level * 255 / m;
    return { fill: "rgb(" + Math.round(rgb[0] * k) + "," + Math.round(rgb[1] * k) + "," + Math.round(rgb[2] * k) + ")",
             halo: (0.5 * level * level).toFixed(3) };
  }
  function frameAt(t) {
    if (idx >= F.length || F[idx][0] > t) idx = 0;
    while (idx + 1 < F.length && F[idx + 1][0] <= t) idx++;
    return F[idx];
  }
  function gearLabel(g) { return g < 0 ? "R" : g === 0 ? "N" : String(g); }

  function tick(ts) {
    requestAnimationFrame(tick);
    var dt = lastTs === null ? 0 : Math.min(0.1, Math.max(0, (ts - lastTs) / 1000));
    lastTs = ts;
    if (!playing) return;
    clock += dt;
    var ledsNow, signal = false, f = null, hint = 0, oledHint = 0, target = 0, mode;
    if (boot) {
      var b = boot, up = false;
      b.ms += dt * 1000;
      b.phaseMs += dt * 1000;
      if (b.phase === "home" && b.phaseMs >= HOME_MS) { b.phase = "up"; b.phaseMs = 0; }
      if (b.phase === "up") {
        up = true;
        if ((spd.angle >= cfg.speedo.sweep_deg - 0.5 && tach.angle >= cfg.tach.sweep_deg - 0.5) || b.phaseMs > 3000) {
          b.phase = "hold"; b.phaseMs = 0;
        }
      }
      if (b.phase === "hold") { up = true; if (b.phaseMs >= 200) { b.phase = "down"; b.phaseMs = 0; } }
      if (b.phase === "down" && ((spd.angle <= 0.5 && tach.angle <= 0.5) || b.phaseMs > 3000)) b.phase = "idle";
      spd.step(up ? cfg.speedo.sweep_deg : 0, dt);
      tach.step(up ? cfg.tach.sweep_deg : 0, dt);
      ledsNow = GM.bootLedFrame(Math.floor(b.ms), BOOT_MS, cfg);
      mode = b.ms < BAR_MS ? "bar" : "game";
      if (b.phase === "idle" && b.ms >= BOOT_MS) boot = null;
    } else {
      playT += dt * rate;
      if (playT > D.duration) { playT = 0; idx = 0; startBoot(); }
      f = frameAt(playT);
      signal = !!f[8];
      var tv = signal ? GM.displayTachValues(f[2], f[3], cfg) : [0, 0];
      spd.step(signal ? GM.needleTarget(f[1], cfg.speedo, clock, cfg) : 0, dt);
      tach.step(signal ? GM.needleTarget(tv[0], cfg.tach, clock, cfg) : 0, dt);
      var shift = signal && f[3] > 0 ? GM.displayTachValues(GM.shiftRpmOrFallback(f[4], f[3], cfg), f[3], cfg)[0] : 0;
      hint = signal ? f[6] : 0;
      ledsNow = signal ? GM.ledFrame(tv[0], shift, true, clock, cfg, hint) : GM.ledFrame(0, 0, false, clock, cfg);
      oledHint = signal ? f[9] : 0;  // the arrow and target outlast the LEDs' 2 s timeout (spec 5c)
      target = oledHint === -1 && f[10] >= 1 ? f[10] : 0;
      if (signal) flash.update(Math.round(f[5]), f[1], clock * 1000); else flash.reset();
    }
    needleS.setAttribute("transform", "rotate(" + (spd.angle - cfg.speedo.sweep_deg / 2).toFixed(2) + ")");
    needleT.setAttribute("transform", "rotate(" + (tach.angle - cfg.tach.sweep_deg / 2).toFixed(2) + ")");
    for (var k = 0; k < leds.length; k++) {
      var rgb = ledsNow[GM.physicalIndex(k, cfg)], key = rgb.join(",");
      if (cache["l" + k] === key) continue;
      cache["l" + k] = key;
      var d = ledDisplay(rgb);
      if (!d) { leds[k].setAttribute("fill", "#16181a"); halos[k].setAttribute("opacity", "0"); }
      else { leds[k].setAttribute("fill", d.fill); halos[k].setAttribute("fill", d.fill); halos[k].setAttribute("opacity", d.halo); }
    }
    if (!mode) mode = signal ? "live" : "nosig";
    drawOled(mode, f, signal && flash.active(clock * 1000), oledHint, target, boot ? boot.ms / BAR_MS : 0);
    var m = 0;
    D.marks.forEach(function (mk, i) { if (playT >= mk.t) m = i; });
    document.getElementById("time").textContent = (boot ? "boot" : D.marks[m].label + "  " + playT.toFixed(1) + " s");
  }

  // "9.5k" at the tach needle's scale (spec 5e); "" for none, like gauge_ui's krpm_tenths.
  function krpmText(rpm, maxRpm) {
    var tenths = Math.min(999, Math.round(GM.displayTachValues(rpm || 0, maxRpm, cfg)[0] / 100));
    return tenths > 0 ? (tenths / 10).toFixed(1) + "k" : "";
  }

  function drawOled(mode, f, inv, hint, target, barF) {
    var live = mode === "live";
    if (cache.mode !== mode) {
      cache.mode = mode;
      el.gear.setAttribute("visibility", live ? "visible" : "hidden");
      el.live.setAttribute("visibility", live ? "visible" : "hidden");
      el.mph.setAttribute("visibility", live ? "visible" : "hidden");
      el.nosig.setAttribute("visibility", mode === "nosig" ? "visible" : "hidden");
      el.bar.setAttribute("visibility", mode === "bar" ? "visible" : "hidden");
      el.game1.setAttribute("visibility", "hidden");
      el.game2.setAttribute("visibility", "hidden");
      if (mode === "game") fitGame(window.GAUGE_GAME || "SIM GAUGE");
    }
    if (mode === "bar") {  // spec 5d: a 5 px band perpendicular to the bottom-left -> top-right diagonal
      var L = Math.sqrt(127 * 127 + 63 * 63), p = -2.5 + (L + 5) * barF;
      var x = function (s, y) { return ((s * L - 63 * (63 - y)) / 127).toFixed(2); };
      el.bar.setAttribute("d", "M" + x(p - 2.5, -8) + ",-8L" + x(p + 2.5, -8) + ",-8L" + x(p + 2.5, 72) + ",72L" +
                               x(p - 2.5, 72) + ",72Z");
    }
    if (live) {
      var g = gearLabel(Math.round(f[5])), m = Math.round(Math.max(0, f[1])) + " mph";
      if (cache.gear !== g) {
        cache.gear = g;
        el.gear.textContent = g;
        el.gear.setAttribute("x", Math.min(64, 80 - el.gear.getComputedTextLength() / 2));  // "10" clears the column (5e)
      }
      if (cache.mph !== m) { cache.mph = m; el.mph.textContent = m; }
      var up = krpmText(f[11], f[3]), down = krpmText(f[12], f[3]);
      if (cache.up !== up) { cache.up = up; el.up.textContent = up; }
      if (cache.down !== down) { cache.down = down; el.down.textContent = down; }
      var logo = g === "10" ? "" : D.logos[f[13]] || "";  // 10th gear needs the logo's room (5f)
      if (cache.logo !== logo) { cache.logo = logo; el.logo.setAttribute("d", logo); }
    }
    var ak = live ? hint : 0;
    if (cache.arrow !== ak) {
      cache.arrow = ak;
      if (!ak) el.arrow.setAttribute("visibility", "hidden");
      else {  // gauge_ui draw_arrow: 16 x 18 px, fixed in the column centred at x = 96
        el.arrow.setAttribute("d", ak > 0 ? "M88 22L96 14L104 22H99V32H93V22Z" : "M88 24L96 32L104 24H99V14H93V24Z");
        el.arrow.setAttribute("visibility", "visible");
      }
    }
    var tk = live ? target : 0;
    if (cache.target !== tk) {
      cache.target = tk;
      el.target.textContent = tk ? String(tk) : "";
      el.target.setAttribute("visibility", tk ? "visible" : "hidden");
    }
    if (cache.inv !== inv) { cache.inv = inv; el.box.setAttribute("visibility", inv ? "visible" : "hidden"); scr.classList.toggle("flash", inv); }
  }

  // Largest size that fits on one line, or two lines split at a space (like gauge_ui draw_game).
  function fitGame(name) {
    var g1 = el.game1, g2 = el.game2, sizes = [22, 18, 15, 12, 10];
    g1.setAttribute("visibility", "visible");
    for (var i = 0; i < sizes.length; i++) {
      var fs = sizes[i];
      g1.setAttribute("font-size", fs); g2.setAttribute("font-size", fs);
      g1.textContent = name;
      if (g1.getComputedTextLength() <= 124) { g1.setAttribute("y", 32 + fs * 0.36); return; }
      for (var k = name.lastIndexOf(" "); k > 0; k = name.lastIndexOf(" ", k - 1)) {
        g1.textContent = name.slice(0, k); g2.textContent = name.slice(k + 1);
        if (g1.getComputedTextLength() <= 124 && g2.getComputedTextLength() <= 124) {
          g1.setAttribute("y", 32 - fs * 0.15); g2.setAttribute("y", 32 + fs * 0.95);
          g2.setAttribute("visibility", "visible");
          return;
        }
      }
    }
  }

  function setRate(r) { rate = r; document.getElementById("x1").classList.toggle("on", r === 1); document.getElementById("x4").classList.toggle("on", r === 4); }
  document.getElementById("play").onclick = function () { playing = !playing; this.textContent = playing ? "Pause" : "Play"; };
  document.getElementById("x1").onclick = function () { setRate(1); };
  document.getElementById("x4").onclick = function () { setRate(4); };
  document.getElementById("boot").onclick = function () { startBoot(); };
  document.querySelectorAll("[data-jump]").forEach(function (b) {
    b.onclick = function () { playT = +b.dataset.jump; idx = 0; flash.reset(); };
  });
  // #t=SECONDS starts there, skipping the boot sweep (handy for checking a moment).
  var h = /t=([\d.]+)/.exec(location.hash);
  if (h) { playT = +h[1]; boot = null; }
  requestAnimationFrame(tick);
})();
"""


def _js(code: str) -> str:
    return re.sub(r"</(script)", r"<\\/\1", code, flags=re.I)


def build() -> str:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    plate, pi = plate_markup(cfg)
    data = capture()
    marks = "".join(f'<button data-jump="{m["t"]}">{m["label"]}</button>' for m in data["marks"])
    overall = (f'{pi["oal"]:.1f} × {pi["oaw"]:.1f} mm ({pi["oal"] / 25.4:.2f}″ × {pi["oaw"] / 25.4:.2f}″) overall')
    parts = {"PLATE": plate, "MARKS": marks, "OVERALL": overall, "GAMENAME": json.dumps(GAME[1]),
             "CONFIG": _js(json.dumps(cfg)), "DATA": _js(json.dumps(data, separators=(",", ":"))),
             "MODEL": _js((REPO / "pc" / "web" / "gauge_model.js").read_text(encoding="utf-8")), "APP": _js(APP)}
    return re.sub(r"\b(" + "|".join(parts) + r")\b", lambda m: parts[m.group(1)], PAGE)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.write_text(build(), encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
