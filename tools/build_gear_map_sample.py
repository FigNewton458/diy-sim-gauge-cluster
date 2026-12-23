"""Build samples/gear_map_demo.html: the gear map page as one self-contained file.

Runs the committed 2026-11-01 recordings through the real learner, as the app would, and
stores what the page would have received: telemetry frames at 30 Hz and each changed
/map.json. The page's own map.js then plays them through a stand-in for fetch and
WebSocket, so the file opens by double-click with no server and no network.

Re-run after changing pc/web/map.*, pc/shift_point.py, or the recordings:
    .venv/Scripts/python.exe tools/build_gear_map_sample.py [OUT]
"""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pc"))

import forza_fh6  # noqa: E402
from car_names import LIST_PATH, CarNames  # noqa: E402
from recording import read_recording  # noqa: E402
from shift_point import ShiftPointLearner  # noqa: E402

WEB = REPO / "pc" / "web"
CONFIG = REPO / "config" / "gauge.json"
RECORDINGS = [REPO / "pc" / "recordings" / name
              for name in ("sample_2026-11-01.fh6rec", "sample_downshift_2026-11-01.fh6rec")]
DEFAULT_OUT = REPO / "samples" / "gear_map_demo.html"
FRAME_S = 1 / 30
MAP_S = 0.5
GAP_S = 1.0  # between recordings

CONTROLS_CSS = """
#page { top: 40px; }
#sample-bar {
  position: fixed; top: 0; left: 0; right: 0; height: 40px; z-index: 5;
  display: flex; align-items: center; gap: 6px; padding: 0 12px; overflow-x: auto;
  background: #15181b; border-bottom: 1px solid #2a2e33; white-space: nowrap;
}
#sample-bar .tag { color: #8a929b; margin-right: 6px; }
#sample-bar button {
  height: 28px; padding: 0 10px; color: #e9ecef; background: #23282d;
  border: 1px solid #3b3e43; border-radius: 6px; font: inherit; cursor: pointer;
}
#sample-bar button.on { background: #e9ecef; color: #0b0c0d; }
#sample-time { margin-left: auto; color: #8a929b; font-variant-numeric: tabular-nums; padding-left: 10px; }
"""

# Stands in for the server: must run before map.js.
PLAYER_JS = r"""
(function () {
  "use strict";
  var D = window.SAMPLE, F = ["speed_mph", "rpm", "max_rpm", "gear", "shift_hint", "shift_gear"];
  var names = {}, clock = D.cars[0].t, speed = 1,  // starts at the first car, past the menus
 last = performance.now(), socket = null, frameI = 0, mapI = 0;

  function seek(t) {
    clock = t;
    frameI = 0;
    mapI = 0;
    advance();
  }
  function advance() {
    while (frameI + 1 < D.frames.length && D.frames[frameI + 1][0] <= clock) frameI++;
    while (mapI + 1 < D.maps.length && D.maps[mapI + 1][0] <= clock) mapI++;
  }
  function frameMessage() {
    var f = D.frames[frameI], m = { race_on: !!f[7] };
    for (var i = 0; i < F.length; i++) m[F[i]] = f[i + 1];
    m.shift_rpm = 0;
    return JSON.stringify(m);
  }
  function mapBody() {
    var e = D.maps[mapI];
    if (!e || e[0] > clock) return "null";
    var m = e[1], key = String(m.car_id);
    return JSON.stringify(names[key] !== undefined ? Object.assign({}, m, { name: names[key] || D.listNames[key] || null }) : m);
  }

  function FakeSocket() {
    var self = this;
    this.readyState = 1;
    socket = this;
    setTimeout(function () { if (self.onopen) self.onopen(); }, 0);
  }
  FakeSocket.OPEN = 1;
  FakeSocket.prototype.close = function () {};
  window.WebSocket = FakeSocket;

  window.fetch = function (url, opts) {
    var body = "null";
    if (String(url).indexOf("map.json") >= 0) body = mapBody();
    else if (String(url).indexOf("car_name") >= 0) {
      var req = JSON.parse(opts.body);  // kept for this page view only; nothing is saved
      names[String(req.car_id)] = req.name.trim();
      body = "{}";
    }
    return Promise.resolve({
      ok: true,
      text: function () { return Promise.resolve(body); },
      json: function () { return Promise.resolve(JSON.parse(body)); }
    });
  };

  setInterval(function () {
    var now = performance.now();
    clock += (now - last) / 1000 * speed;
    last = now;
    if (clock >= D.duration) seek(D.cars[0].t);
    advance();
    if (socket && socket.onmessage) socket.onmessage({ data: frameMessage() });
    showTime();
  }, 33);

  var timeEl = null, carButtons = [], speedButtons = [];
  function fmt(s) { return Math.floor(s / 60) + ":" + ("0" + Math.floor(s % 60)).slice(-2); }
  function showTime() {
    if (timeEl) timeEl.textContent = fmt(clock) + " / " + fmt(D.duration);
    var on = 0;
    D.cars.forEach(function (c, i) { if (c.t <= clock) on = i; });
    carButtons.forEach(function (b, i) { b.className = i === on ? "on" : ""; });
  }
  document.addEventListener("DOMContentLoaded", function () {
    var bar = document.getElementById("sample-bar");
    function button(label, fn) {
      var b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.addEventListener("click", fn);
      bar.appendChild(b);
      return b;
    }
    var tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = "Sample: recorded drives";
    bar.appendChild(tag);
    D.cars.forEach(function (c) {
      carButtons.push(button(c.label, function () { seek(c.t); }));
    });
    [1, 4].forEach(function (x) {
      var b = button(x + "×", function () {
        speed = x;
        speedButtons.forEach(function (o) { o.className = o === b ? "on" : ""; });
      });
      if (x === 1) b.className = "on";
      speedButtons.push(b);
    });
    timeEl = document.createElement("span");
    timeEl.id = "sample-time";
    bar.appendChild(timeEl);
  });
})();
"""


def _script(code: str) -> str:
    # A literal "</script" inside inlined code would end the tag early.
    return "<script>\n" + re.sub(r"</(script)", r"<\\/\1", code, flags=re.I) + "\n</script>"


def capture() -> dict:
    """Plays the recordings through the learner, sampling what /ws and /map.json would serve."""
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    learner = ShiftPointLearner.from_config(cfg)
    names = CarNames(LIST_PATH, REPO / "config" / "does-not-exist.json")  # the list only, not typed names
    frames, maps, cars, seen = [], [], [], set()
    offset, next_frame, next_map, last_map, end = 0.0, 0.0, 0.0, None, 0.0
    for path in RECORDINGS:
        t0 = None
        for ts, packet in read_recording(path):
            t0 = ts if t0 is None else t0
            now = offset + ts - t0
            end = now
            t = learner.update(forza_fh6.decode(packet), now)
            if now >= next_frame:
                next_frame = now + FRAME_S
                frames.append([round(now, 3), round(t.speed_mph, 1), round(t.rpm), round(t.max_rpm), t.gear,
                               t.shift_hint, t.shift_gear, int(t.race_on)])
            if now >= next_map:
                next_map = now + MAP_S
                snap = learner.map_snapshot()
                if snap is not None:
                    snap = {**snap, "name": names.get(snap["car_id"])}
                    if snap != last_map:
                        maps.append([round(now, 3), snap])
                        last_map = snap
                    if (snap["car_id"], snap["max_rpm"]) not in seen:
                        seen.add((snap["car_id"], snap["max_rpm"]))
                        # "2015 Ferrari 458 Speciale" -> "458 Speciale"
                        label = " ".join((snap["name"] or f"Car {snap['car_id']}").split()[2:]) or snap["name"]
                        cars.append({"t": round(now, 3), "label": label})
        offset = end + GAP_S
    list_names = {str(c[1]["car_id"]): c[1]["name"] for c in maps if c[1]["name"]}
    return {"duration": round(end, 3), "frames": frames, "maps": maps, "cars": cars, "listNames": list_names}


def build() -> str:
    html = (WEB / "map.html").read_text(encoding="utf-8")
    font = base64.b64encode((WEB / "fonts" / "Michroma-Regular.ttf").read_bytes()).decode("ascii")
    css = (WEB / "map.css").read_text(encoding="utf-8")
    css, n_font = re.subn(r'url\("fonts/Michroma-Regular\.ttf"\)', f'url("data:font/ttf;base64,{font}")', css)
    data = json.dumps(capture(), separators=(",", ":"))
    html, n_css = re.subn(r'<link rel="stylesheet" href="map\.css">',
                          lambda m: "<style>\n" + css + CONTROLS_CSS + "</style>", html)
    js = (WEB / "map.js").read_text(encoding="utf-8")
    html, n_js = re.subn(r'<script src="map\.js"></script>',
                         lambda m: _script("window.SAMPLE = " + data + ";") + "\n" + _script(PLAYER_JS) + "\n" + _script(js),
                         html)
    if n_font != 1 or n_css != 1 or n_js != 1:
        raise SystemExit(f"build_gear_map_sample: expected font, stylesheet and script once; found {n_font}, {n_css}, {n_js}")
    html = html.replace("<title>Gear Map</title>", "<title>Gear Map Demo</title>", 1)
    html = html.replace("<body>\n", '<body>\n<div id="sample-bar"></div>\n', 1)
    banner = ("<!-- Generated by tools/build_gear_map_sample.py from pc/web/map.* and the recordings. Don't edit; "
              "re-run the tool. -->\n")
    doctype, rest = html.split("\n", 1)  # the banner must come after <!doctype html>
    return doctype + "\n" + banner + rest


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.write_text(build(), encoding="utf-8", newline="\n")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
