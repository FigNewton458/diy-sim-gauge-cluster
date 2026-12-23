"""Review the OLED logos in config/logos/: approve each one or type what to fix.

A small local web page. Every change is saved straight away to
config/logos/review_feedback.json. A logo redrawn since
it was reviewed goes back to unreviewed, showing the note that asked for the change.

Usage:  .venv/Scripts/python.exe tools/logo_review.py [--port 8766] [--no-open]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LOGOS = REPO / "config" / "logos"
FEEDBACK = LOGOS / "review_feedback.json"
LABELS = LOGOS / "labels.json"
FREEHAND = LOGOS / "freehand"  # optional rejected drafts, shown for comparison; not used by the cluster
FRAMES = Path(__file__).with_name("logo_review_frames.json")
MAX_NOTE = 2000

lock = threading.RLock()  # Windows refuses to replace a file another thread has open


def read_pbm(path: Path) -> tuple[int, int, list[str]]:
    tokens = " ".join(line.split("#", 1)[0] for line in path.read_text().splitlines()).split()
    if tokens[0] != "P1":
        raise ValueError(f"{path.name}: not a plain PBM")
    w, h = int(tokens[1]), int(tokens[2])
    bits = "".join(tokens[3:])
    if len(bits) != w * h:
        raise ValueError(f"{path.name}: expected {w * h} pixels, found {len(bits)}")
    return w, h, [bits[y * w:(y + 1) * w] for y in range(h)]


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def art_hash(rows: list[str]) -> str:
    return hashlib.sha1("\n".join(rows).encode()).hexdigest()[:12]


def logo_table() -> dict[str, dict]:
    labels = load_json(LABELS)
    with lock:
        feedback = load_json(FEEDBACK)
    out = {}
    for path in sorted(LOGOS.glob("*.pbm")):
        slug = path.stem
        w, h, rows = read_pbm(path)
        digest = art_hash(rows)
        info = labels.get(slug, {})
        entry = feedback.get(slug, {})
        current = entry.get("hash") == digest
        out[slug] = {
            "slug": slug, "label": info.get("label", slug.replace("_", " ").title()),
            "cars": info.get("cars"), "w": w, "h": h, "rows": rows, "hash": digest,
            "status": entry.get("status") if current else None,
            "note": entry.get("note", "") if current else "",
            "prior_note": entry.get("note", "") if entry and not current else "",
        }
    return out


def freehand_table() -> list[dict]:
    labels = load_json(LABELS)
    out = []
    for path in sorted(FREEHAND.glob("*.pbm")):
        w, h, rows = read_pbm(path)
        out.append({"slug": path.stem, "label": labels.get(path.stem, {}).get("label", path.stem.replace("_", " ").title()),
                    "w": w, "h": h, "rows": rows})
    return out


def save(slug: str, approved: bool, note: str) -> None:
    table = logo_table()
    if slug not in table:
        raise ValueError(f"unknown logo: {slug}")
    note = note.strip()[:MAX_NOTE]
    with lock:
        feedback = load_json(FEEDBACK)
        if approved or note:
            feedback[slug] = {"status": "approved" if approved else "retry",
                              "note": "" if approved else note, "hash": table[slug]["hash"]}
        else:
            feedback.pop(slug, None)
        tmp = FEEDBACK.with_suffix(".tmp")
        tmp.write_text(json.dumps(feedback, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(FEEDBACK)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def reply(self, body: bytes, ctype: str = "application/json", code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/":
            self.reply(PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/data":
            self.reply(json.dumps({"logos": list(logo_table().values()), "freehand": freehand_table(),
                                    "frames": load_json(FRAMES)}).encode())
        else:
            self.reply(b"{}", code=404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/save":
                save(str(data["slug"]), bool(data["approved"]), str(data.get("note", "")))
            elif self.path == "/done":
                self.reply(b"{}")
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            else:
                self.reply(b"{}", code=404)
                return
        except (KeyError, ValueError) as err:
            self.reply(json.dumps({"error": str(err)}).encode(), code=400)
            return
        self.reply(b"{}")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Logo Review</title>
<style>
  :root { --bg:#14161a; --fg:#e6e8eb; --muted:#9aa1ab; --card:#1d2026; --line:#2c313a; --ok:#57c98a; --warn:#f0b35a; --accent:#5aa9ff; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.45 system-ui, "Segoe UI", sans-serif; }
  main { max-width: 1400px; margin: 0 auto; padding: 20px 16px 96px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  p { color: var(--muted); margin: 0 0 16px; max-width: 75ch; }
  .card { display:grid; grid-template-columns: 300px minmax(0, 1fr) minmax(250px, 320px); gap: 18px; align-items:start;
          background:var(--card); border:1px solid var(--line); border-left:4px solid var(--line); border-radius:8px; padding:14px; margin:0 0 12px; }
  .card.approved { border-left-color: var(--ok); }
  .card.retry { border-left-color: var(--warn); }
  h2 { font-size:17px; margin:0; }
  .meta { color:var(--muted); font-size:13px; margin-bottom:8px; }
  canvas { display:block; image-rendering:pixelated; background:#000; border-radius:3px; max-width:100%; }
  .screens { display:flex; flex-wrap:wrap; gap:10px; align-items:flex-end; }
  .screens figure { margin:0; }
  figcaption { color:var(--muted); font-size:12px; margin-top:4px; }
  .real { width:31.4mm; }
  label.approve { display:flex; gap:8px; align-items:center; font-weight:600; cursor:pointer; margin-bottom:10px; }
  input[type=checkbox] { width:18px; height:18px; }
  textarea { width:100%; min-height:82px; resize:vertical; background:var(--bg); color:var(--fg); border:1px solid var(--line); border-radius:6px; padding:8px; font:inherit; }
  textarea:focus-visible, button:focus-visible { outline:2px solid var(--accent); outline-offset:1px; }
  .prior { color:var(--warn); font-size:13px; margin-bottom:8px; }
  footer { position:fixed; left:0; right:0; bottom:0; background:var(--card); border-top:1px solid var(--line); padding:10px 16px; display:flex; gap:16px; justify-content:center; align-items:center; flex-wrap:wrap; }
  button { background:var(--accent); color:#0b1320; border:0; border-radius:6px; padding:8px 14px; font:inherit; font-weight:600; cursor:pointer; }
  h1.section { margin-top: 32px; }
  .old { display:flex; flex-wrap:wrap; gap:12px; }
  .old .card { display:block; margin:0; }
  .pair { display:flex; gap:14px; align-items:flex-end; flex-wrap:wrap; }
  @media (max-width: 860px) { .card { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<main>
  <h1>OLED logo review</h1>
  <p>Tick Approve, or type what you'd like changed. Every change saves as you go. Logos still to review come first, then by how many cars use each one. Screens are shown at 2&times; and at about real size; hold a ruler up if that matters.</p>
  <div id="list">Loading&hellip;</div>
  <div id="freehand-section" hidden>
  <h1 class="section">Earlier drafts, drawn from memory</h1>
  <p>The current art is shown beside each one. Kept for reference only: nothing to review, and the cluster never uses these.</p>
  <div id="freehand" class="old"></div>
  </div>
</main>
<footer>
  <span id="summary"></span><span id="saved"></span>
  <button id="done">Done</button>
</footer>
<script>
const W = 128, H = 64;
let frames = {}, logos = [];
const state = new Map();

function buffer(hex) {
  const b = new Uint8Array(hex.length / 2);
  for (let i = 0; i < b.length; i++) b[i] = parseInt(hex.substr(i * 2, 2), 16);
  return b;
}
// Same placement as the firmware: centred in the 44 px zone, in the gear's colour.
function composite(base, logo, flash) {
  const out = base.slice(), x0 = 2 + Math.floor((44 - logo.w) / 2), y0 = Math.floor((46 - logo.h) / 2);
  logo.rows.forEach((row, j) => [...row].forEach((c, i) => {
    if (c !== "1") return;
    const x = x0 + i, y = y0 + j, at = (y >> 3) * W + x, bit = 1 << (y & 7);
    if (flash) out[at] &= ~bit; else out[at] |= bit;
  }));
  return out;
}
function drawOled(cv, bytes, s) {
  cv.width = W * s; cv.height = H * s;
  const g = cv.getContext("2d");
  g.fillStyle = "#101216"; g.fillRect(0, 0, cv.width, cv.height);
  g.fillStyle = "#ebf3ff";
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
    if ((bytes[(y >> 3) * W + x] >> (y & 7)) & 1) g.fillRect(x * s, y * s, s, s);
}
function drawLogo(cv, logo, s) {
  cv.width = logo.w * s; cv.height = logo.h * s;
  const g = cv.getContext("2d");
  g.fillStyle = "#101216"; g.fillRect(0, 0, cv.width, cv.height);
  g.fillStyle = "#ebf3ff";
  logo.rows.forEach((row, y) => [...row].forEach((c, x) => {
    if (c === "1") g.fillRect(x * s, y * s, s - 1, s - 1);
  }));
}
function figure(cv, text) {
  const f = document.createElement("figure"), c = document.createElement("figcaption");
  c.textContent = text; f.append(cv, c); return f;
}
function summary() {
  let ok = 0, retry = 0;
  for (const s of state.values()) { if (s.approved) ok++; else if (s.note.trim()) retry++; }
  document.getElementById("summary").textContent =
    `${ok} approved, ${retry} to try again, ${logos.length - ok - retry} not reviewed`;
}
async function save(slug) {
  const s = state.get(slug), mark = document.getElementById("saved");
  mark.textContent = "Saving…";
  try {
    const r = await fetch("/save", { method: "POST", body: JSON.stringify({ slug, approved: s.approved, note: s.note }) });
    if (!r.ok) throw new Error(r.status);
    mark.textContent = "Saved";
  } catch (e) { mark.textContent = "Not saved: is the review program still running?"; }
}
function card(logo) {
  const s = { approved: logo.status === "approved", note: logo.note };
  state.set(logo.slug, s);
  const root = document.createElement("section"); root.className = "card";
  const paint = () => { root.classList.toggle("approved", s.approved); root.classList.toggle("retry", !s.approved && !!s.note.trim()); };

  const left = document.createElement("div");
  const title = document.createElement("h2"); title.textContent = logo.label;
  const meta = document.createElement("div"); meta.className = "meta";
  meta.textContent = `${logo.cars != null ? logo.cars + " cars, " : ""}${logo.w} × ${logo.h} px`;
  const zoom = document.createElement("canvas"); drawLogo(zoom, logo, 6);
  left.append(title, meta, zoom);

  const mid = document.createElement("div"); mid.className = "screens";
  if (frames.normal) {
    const a = document.createElement("canvas"), b = document.createElement("canvas"), c = document.createElement("canvas");
    const normal = composite(buffer(frames.normal), logo, false);
    drawOled(a, normal, 2); drawOled(b, composite(buffer(frames.flash), logo, true), 2); drawOled(c, normal, 2); c.className = "real";
    mid.append(figure(a, "on the screen"), figure(b, "gear-change flash"), figure(c, "about real size"));
  }

  const right = document.createElement("div");
  if (logo.prior_note) {
    const p = document.createElement("div"); p.className = "prior"; p.textContent = "You asked: " + logo.prior_note; right.append(p);
  }
  const label = document.createElement("label"); label.className = "approve";
  const box = document.createElement("input"); box.type = "checkbox"; box.checked = s.approved;
  label.append(box, "Approve");
  const area = document.createElement("textarea"); area.placeholder = "Try again: what should change?"; area.value = s.note;
  area.setAttribute("aria-label", `Try again notes for ${logo.label}`);
  right.append(label, area);

  let timer;
  box.addEventListener("change", () => { s.approved = box.checked; if (s.approved) { s.note = ""; area.value = ""; } paint(); summary(); save(logo.slug); });
  area.addEventListener("input", () => {
    s.note = area.value; if (s.note.trim() && s.approved) { s.approved = false; box.checked = false; }
    paint(); summary(); clearTimeout(timer); timer = setTimeout(() => save(logo.slug), 400);
  });
  area.addEventListener("blur", () => { clearTimeout(timer); save(logo.slug); });
  paint();
  root.append(left, mid, right);
  return root;
}
fetch("/data").then(r => r.json()).then(d => {
  // Anything still to review comes first; already-approved logos go to the end.
  frames = d.frames; logos = d.logos.sort((a, b) => (a.status === "approved") - (b.status === "approved") || (b.cars ?? -1) - (a.cars ?? -1) || a.label.localeCompare(b.label));
  const list = document.getElementById("list"); list.textContent = "";
  logos.forEach(l => list.append(card(l)));
  summary();
  const current = new Map(d.logos.map(l => [l.slug, l]));
  const old = document.getElementById("freehand");
  document.getElementById("freehand-section").hidden = !d.freehand.length;
  d.freehand.forEach(f => {
    const root = document.createElement("section"); root.className = "card";
    const title = document.createElement("h2"); title.textContent = f.label;
    const pair = document.createElement("div"); pair.className = "pair";
    const a = document.createElement("canvas"); drawLogo(a, f, 4);
    pair.append(figure(a, `freehand, ${f.w} × ${f.h} px`));
    const now = current.get(f.slug);
    if (now) {
      const same = now.rows.join("") === f.rows.join("");
      const b = document.createElement("canvas"); drawLogo(b, now, 4);
      pair.append(figure(b, same ? "current (unchanged, kept)" : `current, traced, ${now.w} × ${now.h} px`));
    }
    root.append(title, pair); old.append(root);
  });
});
document.getElementById("done").addEventListener("click", async () => {
  document.activeElement.blur();
  await Promise.all([...state.keys()].map(save));
  await fetch("/done", { method: "POST", body: "{}" });
  document.querySelector("footer").textContent = "Saved. You can close this tab.";
});
</script>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-open", action="store_true", help="don't open a browser")
    args = ap.parse_args()

    url = f"http://127.0.0.1:{args.port}/"
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"logo review: {url}  ({len(logo_table())} logos)", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    server.serve_forever()
    table = logo_table()
    done = sum(1 for t in table.values() if t["status"])
    print(f"logo review closed: {done} of {len(table)} reviewed, saved to {FEEDBACK}")


if __name__ == "__main__":
    main()
