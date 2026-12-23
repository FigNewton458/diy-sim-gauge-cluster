"""Render the real OLED screens (firmware/lib/gauge_ui) to samples/oled_screens.html.

Compiles firmware/lib/gauge_ui + gauge_core's GearFlash + U8g2's C core +
preview_main.cpp into a small host program with the Zig toolchain (pip package `ziglang`, which bundles clang;
no system compiler needed), feeds it screen commands, and turns the frame
buffers it prints into a self-contained HTML page.

The animated drive's gear-change flash is computed by the real C++
gauge_core::GearFlash inside the preview program (not re-implemented here), fed
with 60 Hz telemetry frames and drawn at the firmware's 20 Hz OLED cap.

Where U8g2 comes from (first match wins):
  1. firmware/.pio/libdeps/pico/U8g2   (what `pio run -e pico` downloaded, so the
                                          preview uses the exact firmware version)
  2. tools/oled_preview/.cache/U8g2-<tag>   (an earlier clone)
  3. `git clone --depth 1 --branch <tag>` of olikraus/U8g2_Arduino into (2)
The U8g2_Arduino repo has the same layout as the PlatformIO package.

Usage:  .venv/Scripts/python.exe tools/oled_preview/build_preview.py [--out PATH]
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIRMWARE = REPO / "firmware"
GAUGE_UI = FIRMWARE / "lib" / "gauge_ui" / "src"
GAUGE_CORE = FIRMWARE / "lib" / "gauge_core" / "src"
FW_INCLUDE = FIRMWARE / "include"
CACHE = HERE / ".cache"
DEFAULT_OUT = REPO / "samples" / "oled_screens.html"

U8G2_TAG = "2.36.18"  # fallback clone; keep near the version platformio resolves
U8G2_GIT = "https://github.com/olikraus/U8g2_Arduino.git"

W, H = 128, 64
ANIM_FPS = 20  # same as the firmware's OLED redraw cap (OLED_MIN_PERIOD_MS = 50 in main.cpp)
TELEMETRY_HZ = 60  # PC -> Pico frame rate; must be a multiple of ANIM_FPS

sys.path.insert(0, str(REPO / "pc"))


# --------------------------------------------------------------------------- build


def zig(*args: str, cwd: Path | None = None) -> None:
    cmd = [sys.executable, "-m", "ziglang", *args]
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit(f"compiler failed: {' '.join(args[:3])} ...")


def find_u8g2() -> Path:
    for env in ("pico2", "pico"):
        libdeps = FIRMWARE / ".pio" / "libdeps" / env / "U8g2" / "src"
        if (libdeps / "U8g2lib.h").exists():
            return libdeps
    cached = CACHE / f"U8g2-{U8G2_TAG}" / "src"
    if (cached / "U8g2lib.h").exists():
        return cached
    CACHE.mkdir(parents=True, exist_ok=True)
    print(f"cloning U8g2_Arduino {U8G2_TAG} into {cached.parent} ...")
    subprocess.run(
        ["git", "-c", "advice.detachedHead=false", "clone", "-q", "--depth", "1",
         "--branch", U8G2_TAG, U8G2_GIT, str(cached.parent)],
        check=True,
    )
    return cached


def build(u8g2_src: Path) -> Path:
    """Compile U8g2's C core once per source tree (cached), then the preview exe."""
    key = hashlib.sha1(str(u8g2_src).encode()).hexdigest()[:10]
    objdir = CACHE / "build" / key
    objdir.mkdir(parents=True, exist_ok=True)
    csrc = sorted((u8g2_src / "clib").glob("*.c"))

    def compile_c(src: Path) -> Path:
        obj = objdir / (src.stem + ".o")
        if not obj.exists() or obj.stat().st_mtime < src.stat().st_mtime:
            zig("cc", "-c", "-O1", "-w", f"-I{u8g2_src / 'clib'}", str(src), "-o", str(obj))
        return obj

    todo = [s for s in csrc if not (objdir / (s.stem + ".o")).exists()]
    if todo:
        print(f"compiling {len(todo)} U8g2 C files (one-time, cached in {objdir}) ...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
        objs = list(ex.map(compile_c, csrc))

    exe = CACHE / ("oled_preview.exe" if os.name == "nt" else "oled_preview")
    zig(
        "c++", "-std=c++17", "-O1", "-Wall", "-Wextra", "-Wno-unused-parameter",
        f"-I{u8g2_src}", f"-I{u8g2_src / 'clib'}", f"-I{GAUGE_UI}", f"-I{GAUGE_CORE}", f"-I{FW_INCLUDE}",
        str(HERE / "preview_main.cpp"), str(GAUGE_UI / "gauge_ui.cpp"), str(GAUGE_CORE / "gear_flash.cpp"),
        *map(str, objs), "-o", str(exe),
    )
    return exe


def run_preview(exe: Path, commands: list[str]) -> list[str]:
    """One output line per command (see preview_main.cpp)."""
    r = subprocess.run([str(exe)], input="\n".join(commands) + "\n",
                       capture_output=True, text=True, check=True)
    lines = r.stdout.splitlines()
    bad = [ln for ln in lines if ln.startswith("ERR")]
    if bad or len(lines) != len(commands):
        raise SystemExit(f"preview failed: {bad[:3] or len(lines)}")
    return lines


def render(exe: Path, commands: list[str]) -> list[bytes]:
    """Frame commands only (splash / nosig / live)."""
    return [bytes.fromhex(ln) for ln in run_preview(exe, commands)]


# --------------------------------------------------------------------------- frames


def fw_version() -> str:
    m = re.search(r'#define\s+FW_VERSION\s+"([^"]+)"', (FIRMWARE / "src" / "version.h").read_text())
    return m.group(1) if m else "?"


def to_pbm(buf: bytes) -> str:
    """Plain PBM (P1), handy for diffing frames. Not used by the page."""
    rows = []
    for y in range(H):
        page, bit = divmod(y, 8)
        rows.append(" ".join("1" if buf[page * W + x] >> bit & 1 else "0" for x in range(W)))
    return f"P1\n{W} {H}\n" + "\n".join(rows) + "\n"


def drive_commands() -> tuple[list[str], list[dict | None], float]:
    """Play the shared synthetic drive the way the firmware sees it.

    Telemetry frames arrive at TELEMETRY_HZ and each one feeds the real C++
    GearFlash (`feed`); the OLED is drawn at ANIM_FPS (`drive`, which also feeds the
    frame at that instant and reports the flash state). While race_on is false the
    PC sends nothing: the screen keeps the last frame until the 1 s watchdog, then
    shows NO SIGNAL (`nosig`, which resets the GearFlash like entering IDLE).
    Returns (commands, meta per command or None for `feed`, loop seconds).
    """
    import drive_profile as dp

    cfg = json.loads((REPO / "config" / "gauge.json").read_text())
    timeout = cfg["serial"]["no_signal_timeout_s"]
    per_draw = TELEMETRY_HZ // ANIM_FPS
    assert per_draw * ANIM_FPS == TELEMETRY_HZ
    n = int(dp.LOOP_SECONDS * TELEMETRY_HZ)
    cmds: list[str] = []
    meta: list[dict | None] = []
    last = None  # last telemetry frame sent: (t, Telemetry)
    for k in range(n):
        t = k / TELEMETRY_HZ
        t_ms = round(t * 1000)
        s = dp.profile_at(t)
        if s.race_on:
            last = (t, s)
        draw = k % per_draw == 0
        if last is None or (not s.race_on and t - last[0] > timeout):
            if draw:
                cmds.append(f"nosig {t_ms}")
                meta.append({"t": round(t, 3), "sig": 0})
            continue
        f = last[1]  # newest frame (unchanged while the PC is silent)
        x10 = int(round(f.speed_mph * 10))
        if not draw:
            cmds.append(f"feed {t_ms} {f.gear} {x10}")
            meta.append(None)
            continue
        cmds.append(f"drive {t_ms} {f.gear} {x10}")
        meta.append({"t": round(t, 3), "sig": 1, "mph": round(f.speed_mph, 1),
                     "rpm": int(f.rpm), "gear": f.gear})
    return cmds, meta, dp.LOOP_SECONDS


def oled_flash_ms() -> tuple[int, int, float, int]:
    o = json.loads((REPO / "config" / "gauge.json").read_text())["oled"]
    return (int(o["upshift_flash_ms"]), int(o["downshift_flash_ms"]),
            float(o["shift_neutral_min_mph"]), int(o["shift_neutral_max_ms"]))


def fmt_num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def fmt_ms(ms: int) -> str:
    return f"{ms // 1000} s" if ms and ms % 1000 == 0 else f"{ms} ms"


def gear_label(g: int) -> str:
    return "R" if g == -1 else "N" if g == 0 else str(g)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--pbm-dir", type=Path, help="also write each static frame as .pbm here")
    args = ap.parse_args()

    u8g2 = find_u8g2()
    print(f"U8g2 sources: {u8g2}")
    exe = build(u8g2)
    ver = fw_version()

    statics: list[tuple[str, str, str]] = [  # (group, label, command)
        ("Boot", "Bar sweep, 1/4 of the way", "bootbar 225 900"),
        ("Boot", "Bar sweep, halfway", "bootbar 450 900"),
        ("Boot", "Bar sweep, 3/4", "bootbar 675 900"),
        ("Boot", "Game: Forza Horizon 6", "game Forza Horizon 6"),
        ("Boot", "Game: Assetto Corsa EVO", "game Assetto Corsa EVO"),
        ("Boot", "Game: iRacing", "game iRacing"),
        ("Boot", f"Splash (fw {ver}): no game saved yet", f"splash {ver}"),
        ("Idle", "NO SIGNAL", "nosig 0"),
        ("Idle", "NO SIGNAL, drift position 2 (after 1 min)", "nosig 60000"),
    ]
    for g in (-1, 0, 1, 4, 10):
        for mph in (0, 37, 123, 199):
            statics.append(("Live", f"gear {gear_label(g)}, {mph} mph", f"live {g} {mph * 10} 0"))
    up_ms, down_ms, n_min_mph, n_max_ms = oled_flash_ms()
    statics.append(("Flash", f"upshift flash: 3rd -> 4th at 90 mph ({up_ms} ms)", "live 4 902 1"))
    statics.append(("Flash", f"downshift flash: 3rd -> 2nd at 33 mph ({down_ms} ms)", "live 2 330 1"))
    statics.append(("Flash", f"shift through N (inverted N while moving): 3rd -> N -> 4th at 88 mph "
                             f"(for as long as N lasts, max {fmt_ms(n_max_ms)}, only at >= {fmt_num(n_min_mph)} mph)",
                    "live 0 884 1"))
    # Shift hints: the same hint as the shift LEDs (red = up, blue = down), plus the downshift
    # target gear from the PC (docs/gauge_model.md 5c).
    statics.append(("Shift hint", "upshift: 3rd near the shift point (LEDs red)", "live 3 712 0 1"))
    statics.append(("Shift hint", "downshift to 4th: 5th, braking (LEDs blue)", "live 5 948 0 -1 4"))
    statics.append(("Shift hint", "downshift two gears: 5th -> 3rd, braking hard", "live 5 611 0 -1 3"))
    statics.append(("Shift hint", "widest case: 10th -> 9th", "live 10 1980 0 -1 9"))
    statics.append(("Shift hint", "upshift arrow during the gear-change flash", "live 4 902 1 1"))
    statics.append(("Shift hint", "downshift arrow + target during the flash", "live 4 655 1 -1 3"))
    # Shift numbers: upshift above the arrow, downshift below it (docs/gauge_model.md 5e).
    statics.append(("Shift numbers", "mapped gear, no hint", "live 4 902 0 0 0 9500 4700"))
    statics.append(("Shift numbers", "upshift due", "live 4 1120 0 1 0 9500 4700"))
    statics.append(("Shift numbers", "downshift due, target gear 3", "live 4 640 0 -1 3 9500 4700"))
    statics.append(("Shift numbers", "widest numbers", "live 5 1450 0 -1 3 12500 10200"))
    statics.append(("Shift numbers", "1st gear: no downshift number", "live 1 300 0 0 0 7800"))
    statics.append(("Shift numbers", "top gear: no upshift number", "live 6 1800 0 0 0 0 5100"))
    statics.append(("Shift numbers", "gear-change flash", "live 4 902 1 0 0 9500 4700"))
    statics.append(("Shift numbers", "widest case: 10th, downshift to 9th", "live 10 1980 0 -1 9 9500 4700"))

    # A plain ring, not real art: logos stay in config/logos/.
    ring = ["".join("1" if 19 ** 2 <= (x - 21.5) ** 2 + (y - 21.5) ** 2 <= 22 ** 2 else "0" for x in range(44))
            for y in range(44)]
    logo = "44 44 " + "".join(f"{int(row + '0000', 2):012x}" for row in ring)
    statics.append(("Logo", "car logo (placeholder ring), cruising", f"logolive 4 872 0 0 0 95 47 {logo}"))
    statics.append(("Logo", "with the shift numbers, arrow and target", f"logolive 5 948 0 -1 4 95 52 {logo}"))
    statics.append(("Logo", "drawn in the gear's colour during the flash", f"logolive 4 902 1 0 0 95 47 {logo}"))
    statics.append(("Logo", "10th gear: no logo, the gear needs the room", f"logolive 10 1980 0 0 0 95 47 {logo}"))

    static_frames = render(exe, [c for _, _, c in statics])
    if args.pbm_dir:
        args.pbm_dir.mkdir(parents=True, exist_ok=True)
        for i, ((_, label, _), buf) in enumerate(zip(statics, static_frames)):
            name = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
            (args.pbm_dir / f"{i:02d}_{name}.pbm").write_text(to_pbm(buf))

    anim_cmds, all_meta, loop_s = drive_commands()
    anim_frames, anim_meta = [], []
    for line, m in zip(run_preview(exe, anim_cmds), all_meta):
        if m is None:  # a `feed` (telemetry frame between OLED redraws)
            if line != "OK":
                raise SystemExit(f"preview: unexpected feed reply {line[:40]!r}")
            continue
        hexbuf, _, flag = line.partition(" ")
        if m["sig"]:
            m["flash"] = int(flag)
        anim_frames.append(bytes.fromhex(hexbuf))
        anim_meta.append(m)
    flashes = sum(1 for i, m in enumerate(anim_meta)
                  if m.get("flash") and not (i and anim_meta[i - 1].get("flash")))
    print(f"drive: {len(anim_frames)} OLED frames at {ANIM_FPS} fps, {flashes} gear-change flashes")
    uniq: dict[bytes, int] = {}
    seq = [uniq.setdefault(f, len(uniq)) for f in anim_frames]

    data = {
        "w": W, "h": H, "fps": ANIM_FPS, "loop_s": loop_s, "version": ver,
        "statics": [{"group": g, "label": lb, "buf": base64.b64encode(b).decode()}
                    for (g, lb, _), b in zip(statics, static_frames)],
        "anim": {"frames": [base64.b64encode(b).decode() for b in uniq],
                 "seq": seq, "meta": anim_meta},
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(PAGE.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
                        .replace("{{VERSION}}", html.escape(ver))
                        .replace("{{FPS}}", str(ANIM_FPS))
                        .replace("{{UP_MS}}", str(up_ms))
                        .replace("{{DOWN_MS}}", str(down_ms))
                        .replace("{{N_MAX}}", fmt_ms(n_max_ms))
                        .replace("{{N_MIN_MPH}}", fmt_num(n_min_mph)), encoding="utf-8")
    print(f"wrote {args.out} ({len(statics)} static frames, {len(anim_frames)} animation "
          f"frames, {len(uniq)} unique, {args.out.stat().st_size // 1024} KB)")


# --------------------------------------------------------------------------- page

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OLED Screens</title>
<style>
  :root { --bg:#14161a; --fg:#e6e8eb; --muted:#9aa1ab; --card:#1d2026; --line:#2c313a; --accent:#5aa9ff; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.45 system-ui, "Segoe UI", sans-serif; }
  main { max-width: 1180px; margin: 0 auto; padding: 20px 16px 48px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  h2 { font-size: 17px; margin: 28px 0 10px; color: var(--fg); }
  p, li { color: var(--muted); }
  .note { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; margin: 12px 0; }
  .note b { color: var(--fg); }
  .controls { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin: 10px 0; }
  .controls button { background: var(--card); color: var(--fg); border:1px solid var(--line); border-radius:6px; padding:5px 10px; cursor:pointer; font: inherit; font-size: 14px; }
  .controls button[aria-pressed="true"] { border-color: var(--accent); color: var(--accent); }
  .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }
  figure { margin:0; background: var(--card); border:1px solid var(--line); border-radius:8px; padding:10px; }
  figcaption { font-size: 13px; color: var(--muted); margin-top: 6px; }
  canvas { display:block; width:100%; height:auto; image-rendering: pixelated; border-radius: 3px; background:#000; }
  .anim { display:grid; grid-template-columns: minmax(0, 560px) 1fr; gap: 16px; align-items: start; }
  .readout { font: 14px/1.7 ui-monospace, Consolas, monospace; color: var(--fg); background: var(--card); border:1px solid var(--line); border-radius:8px; padding: 10px 14px; }
  .readout span { color: var(--muted); }
  progress { width:100%; height: 6px; }
  @media (max-width: 760px) { .anim { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<main>
  <h1>OLED screens, rendered from the firmware code</h1>
  <p>Every pixel below was drawn by <code>firmware/lib/gauge_ui</code> (the same code the Pico runs) into U8g2's frame buffer on the PC,
     by <code>tools/oled_preview/build_preview.py</code>. Shown at 4&times; with a pixel grid. Firmware version {{VERSION}}.</p>
  <div class="note">
    <b>The OLED chip is still undecided</b> (SSD1306 or SH1106, chosen at milestone 4); both are 128&times;64 and show identical pixels.
    <b>The real panel is single-color</b>: white or blue, depending on the module you buy. Avoid the cheap
    <b>two-color</b> modules (top 16 rows yellow, rest blue): the gear digit would be split across the two colors. The &ldquo;yellow/blue&rdquo; button shows that look.
  </div>
  <div class="controls" role="group" aria-label="panel color">
    <span>Panel color:</span>
    <button data-color="white" aria-pressed="true">white</button>
    <button data-color="blue" aria-pressed="false">blue</button>
    <button data-color="duo" aria-pressed="false">yellow/blue (avoid)</button>
  </div>

  <h2>Simulated 0&rarr;200 mph drive (real time, loops)</h2>
  <p>The same synthetic drive as the mock source and the gauge samples, drawn at the firmware's {{FPS}} Hz OLED refresh.
     The gear box flashes white for {{UP_MS}} ms on upshifts and {{DOWN_MS}} ms on downshifts; the LED ring handles the shift-range warning.
     Shifts to or from N or R don't flash. The flash comes from the firmware's own <code>GearFlash</code> code, fed 60 Hz telemetry frames.
     This synthetic drive never passes through N between gears, so it only shows the timed flashes: if the game reports N mid-shift,
     the box stays inverted for the length of that N, capped at {{N_MAX}} (and only while moving at &ge; {{N_MIN_MPH}} mph); a car sitting in N never inverts.
     The drive downshifts 6&rarr;1 while braking, so watch for the short flashes near the end. Then the game &ldquo;pauses&rdquo;, telemetry stops, and after
     the 1 s watchdog the screen goes to NO SIGNAL.</p>
  <div class="anim">
    <figure><canvas id="anim" width="1" height="1"></canvas>
      <progress id="prog" max="1" value="0"></progress>
      <figcaption id="animcap"></figcaption></figure>
    <div class="readout" id="readout"></div>
  </div>

  <div id="statics"></div>
</main>
<script>
const DATA = /*DATA*/null;
const SCALE = 4;
const COLORS = {
  white: { on: [235, 243, 255], off: [16, 18, 22] },
  blue:  { on: [90, 200, 255],  off: [10, 16, 24] },
  duo:   { on: [90, 200, 255],  off: [10, 16, 24], top: [255, 214, 64], topRows: 16 },
};
let color = "white";
try { color = localStorage.getItem("oledColor") || "white"; } catch (e) {}
if (!COLORS[color]) color = "white";

function decode(b64) {
  const s = atob(b64), out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
const anim = DATA.anim.frames.map(decode);
const statics = DATA.statics.map(f => ({ ...f, bytes: decode(f.buf) }));

/** Draw a U8g2 page-layout buffer: each byte = 8 vertical pixels, LSB on top. */
function draw(canvas, bytes) {
  const W = DATA.w, H = DATA.h, cw = W * SCALE, ch = H * SCALE;
  if (canvas.width !== cw) { canvas.width = cw; canvas.height = ch; }
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(cw, ch), d = img.data, c = COLORS[color];
  for (let y = 0; y < H; y++) {
    const page = y >> 3, bit = y & 7;
    const on = c.top && y < c.topRows ? c.top : c.on;
    for (let x = 0; x < W; x++) {
      const lit = (bytes[page * W + x] >> bit) & 1;
      const col = lit ? on : c.off;
      for (let dy = 0; dy < SCALE; dy++) for (let dx = 0; dx < SCALE; dx++) {
        const gap = dx === SCALE - 1 || dy === SCALE - 1;   // 1 px grid line
        const i = ((y * SCALE + dy) * cw + x * SCALE + dx) * 4;
        if (gap) { d[i] = d[i+1] = d[i+2] = 0; }
        else { d[i] = col[0]; d[i+1] = col[1]; d[i+2] = col[2]; }
        d[i+3] = 255;
      }
    }
  }
  ctx.putImageData(img, 0, 0);
}

function buildStatics() {
  const root = document.getElementById("statics");
  root.innerHTML = "";
  const groups = {};
  for (const f of statics) (groups[f.group] ||= []).push(f);
  const titles = { Logo: "Live, with a car logo", Boot: "Boot: bar sweep, then the saved game", Idle: "No signal (idle)", Live: "Live: gear + speed", Flash: "Live, gear-change flash" };
  for (const [g, list] of Object.entries(groups)) {
    const h = document.createElement("h2"); h.id = "g-" + g; h.textContent = titles[g] || g; root.appendChild(h);
    const grid = document.createElement("div"); grid.className = "grid"; root.appendChild(grid);
    for (const f of list) {
      const fig = document.createElement("figure"), cv = document.createElement("canvas"), cap = document.createElement("figcaption");
      cap.textContent = f.label; fig.append(cv, cap); grid.appendChild(fig); draw(cv, f.bytes);
    }
  }
}

const canvas = document.getElementById("anim"), prog = document.getElementById("prog");
const readout = document.getElementById("readout"), animcap = document.getElementById("animcap");
let lastIdx = -1, t0 = performance.now();
function tick(now) {
  const n = DATA.anim.seq.length;
  const idx = Math.floor(((now - t0) / 1000) * DATA.fps) % n;
  if (idx !== lastIdx) {
    lastIdx = idx;
    draw(canvas, anim[DATA.anim.seq[idx]]);
    const m = DATA.anim.meta[idx];
    prog.value = idx / n;
    animcap.textContent = `t = ${m.t.toFixed(1)} s of ${DATA.loop_s.toFixed(1)} s`;
    readout.innerHTML = m.sig
      ? `<span>telemetry</span> live<br><span>speed</span> ${m.mph.toFixed(1)} mph<br><span>rpm</span> ${m.rpm}<br>` +
        `<span>gear</span> ${m.gear < 0 ? "R" : m.gear === 0 ? "N" : m.gear}<br><span>gear flash</span> ${m.flash ? "ON" : "off"}`
      : `<span>telemetry</span> none for &gt; 1 s<br><span>screen</span> NO SIGNAL`;
  }
  requestAnimationFrame(tick);
}

for (const b of document.querySelectorAll("[data-color]")) {
  b.setAttribute("aria-pressed", String(b.dataset.color === color));
  b.addEventListener("click", () => {
    color = b.dataset.color;
    try { localStorage.setItem("oledColor", color); } catch (e) {}
    for (const o of document.querySelectorAll("[data-color]")) o.setAttribute("aria-pressed", String(o === b));
    buildStatics(); lastIdx = -1;
  });
}
buildStatics();
if (location.hash) { const el = document.querySelector(location.hash); if (el) el.scrollIntoView(); }
requestAnimationFrame(tick);
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
