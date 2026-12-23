"""Trace a high-res logo image down to a 1-bit OLED logo (docs/add_logos.md).

Two ways to use it. For a flat mark, the command line is enough:

    python -I tools/logo_trace.py SOURCE.png SLUG --out DIR
    python -I tools/logo_trace.py SOURCE.png SLUG --out DIR --write 0.5

The first run saves DIR/SLUG_variants.png, one tile per threshold, to look at. The second
writes config/logos/SLUG.pbm at the threshold you picked. For a badge that needs colour
masks or several thresholds, import this file in a throwaway script and use the functions.

Needs the packages in tools/requirements-logos.txt, which the app itself doesn't use. Keep
source images out of git (the logo-work/ folder is ignored).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ni

REPO = Path(__file__).resolve().parents[1]
LOGO_DIR = REPO / "config" / "logos"
MAX_PX = 44


def load(path: Path | str) -> np.ndarray:
    """RGBA as floats, 0..255. For an image with no transparency, build the mask from lum()."""
    return np.asarray(Image.open(path).convert("RGBA")).astype(float)


def lum(a: np.ndarray) -> np.ndarray:
    return 0.3 * a[..., 0] + 0.59 * a[..., 1] + 0.11 * a[..., 2]


def disk(r: int) -> np.ndarray:
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


def bbox(m: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.where(m.any(1))[0], np.where(m.any(0))[0]
    return int(ys[0]), int(ys[-1]) + 1, int(xs[0]), int(xs[-1]) + 1


def trim(*masks: np.ndarray, ref: np.ndarray | None = None) -> list[np.ndarray]:
    """Crops every mask to the bounding box of `ref` (default: the first mask)."""
    y0, y1, x0, x1 = bbox(masks[0] if ref is None else ref)
    return [m[y0:y1, x0:x1] for m in masks]


def top_part(m: np.ndarray) -> np.ndarray:
    """Keeps the first run of non-empty rows: the emblem above a wordmark."""
    rows = m.any(1)
    y = int(np.where(rows)[0][0])
    while y + 1 < len(rows) and rows[y + 1]:
        y += 1
    out = m.copy()
    out[y + 1:] = False
    return out


def size(m: np.ndarray, limit: int = MAX_PX) -> tuple[int, int]:
    """(w, h) fitting `limit` each way at the mark's TRUE proportions. Never stretch."""
    aspect = m.shape[1] / m.shape[0]
    h, w = limit, round(limit * aspect)
    if w > limit:
        w, h = limit, max(1, round(limit / aspect))
    return w, h


def coverage(m: np.ndarray, w: int, h: int) -> np.ndarray:
    """Box-filtered reduction: each output pixel is the fraction of its area that was set."""
    im = Image.fromarray((m.astype(float) * 255).clip(0, 255).astype(np.uint8))
    return np.asarray(im.resize((w, h), Image.BOX)).astype(float) / 255


def outline(m: np.ndarray, w: int, h: int, px: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """(filled shape, its outline `px` thick) at the output size."""
    shape = coverage(m, w, h) >= 0.5
    return shape, shape & ~ni.binary_erosion(shape, np.ones((3, 3)), iterations=px, border_value=0)


def clean(g: np.ndarray, smallest: int = 2) -> np.ndarray:
    """Drops specks of up to `smallest` pixels. Use 0 on thin lettering."""
    g = np.asarray(g).astype(int)
    labels, count = ni.label(g, structure=np.ones((3, 3)))
    for i, v in enumerate(ni.sum(g, labels, range(1, count + 1))):
        if v <= smallest:
            g[labels == i + 1] = 0
    return g


def text(g: np.ndarray, word: str, y0: int, font: dict[str, list[str]] | None = None) -> None:
    """Stamps centred pixel letters: for names that don't survive tracing."""
    font = font or FONT_5PX
    width = sum(len(font[c][0]) for c in word) + len(word) - 1
    x = (g.shape[1] - width) // 2
    for c in word:
        for j, row in enumerate(font[c]):
            for i, v in enumerate(row):
                if v == "#":
                    g[y0 + j, x + i] = 1
        x += len(font[c][0]) + 1


FONT_5PX = {
    "A": ["###", "#.#", "###", "#.#", "#.#"], "B": ["###.", "#..#", "###.", "#..#", "###."],
    "C": ["###", "#..", "#..", "#..", "###"], "E": ["###", "#..", "##.", "#..", "###"],
    "G": ["###", "#..", "#.#", "#.#", "###"], "I": ["#", "#", "#", "#", "#"], "L": ["#..", "#..", "#..", "#..", "###"],
    "N": ["#..#", "##.#", "#.##", "#..#", "#..#"], "O": ["###", "#.#", "#.#", "#.#", "###"],
    "P": ["###", "#.#", "###", "#..", "#.."], "R": ["###", "#.#", "##.", "#.#", "#.#"], "S": ["###", "#..", "###", "..#", "###"],
    "T": ["###", ".#.", ".#.", ".#.", ".#."], "U": ["#.#", "#.#", "#.#", "#.#", "###"],
}


def crop_empty(g: np.ndarray) -> np.ndarray:
    return trim(np.asarray(g).astype(int), ref=np.asarray(g).astype(bool))[0]


def write_pbm(slug: str, g: np.ndarray, folder: Path = LOGO_DIR) -> Path:
    """Saves the art, cropped to its ink, in the format pc/car_makes.py reads. 1 = lit."""
    g = crop_empty(g)
    h, w = g.shape
    if w > MAX_PX or h > MAX_PX:
        raise ValueError(f"{slug}: {w} x {h} is over {MAX_PX}")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slug}.pbm"
    path.write_text(f"P1\n{w} {h}\n" + "\n".join("".join(str(int(v)) for v in r) for r in g) + "\n", encoding="ascii")
    return path


def sheet(variants: dict[str, np.ndarray], path: Path, scale: int = 5) -> None:
    """A contact sheet to look at: one tile per variant, labelled with its size."""
    gap, cols = 12, 6
    rows = (len(variants) + cols - 1) // cols
    tile = MAX_PX * scale + gap
    im = Image.new("RGB", (cols * tile + gap, rows * (tile + 16) + gap), (40, 44, 52))
    d = ImageDraw.Draw(im)
    for i, (name, g) in enumerate(variants.items()):
        g = np.asarray(g)
        h, w = g.shape
        x, y = gap + (i % cols) * tile, gap + (i // cols) * (tile + 16)
        d.rectangle([x, y, x + MAX_PX * scale - 1, y + MAX_PX * scale - 1], fill=(10, 12, 16))
        ox, oy = x + (MAX_PX - w) // 2 * scale, y + (MAX_PX - h) // 2 * scale
        for yy in range(h):
            for xx in range(w):
                if g[yy, xx]:
                    d.rectangle([ox + xx * scale, oy + yy * scale, ox + xx * scale + scale - 2, oy + yy * scale + scale - 2],
                                fill=(235, 243, 255))
        d.text((x, y + MAX_PX * scale + 2), f"{name} {w}x{h}", fill=(200, 205, 215))
    im.save(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", type=Path)
    ap.add_argument("slug")
    ap.add_argument("--out", type=Path, required=True, help="folder for the variants sheet, e.g. logo-work")
    ap.add_argument("--dark-on-white", action="store_true", help="no transparency: use the dark pixels")
    ap.add_argument("--top", action="store_true", help="keep only the emblem above a wordmark")
    ap.add_argument("--fill", action="store_true", help="fill holes: a solid silhouette")
    ap.add_argument("--write", type=float, metavar="T", help="write config/logos/SLUG.pbm at this threshold")
    args = ap.parse_args()

    a = load(args.source)
    m = lum(a) < 128 if args.dark_on_white else a[..., 3] > 128
    if args.top:
        m = top_part(m)
    if args.fill:
        m = ni.binary_fill_holes(ni.binary_closing(m, disk(2)))
    m = trim(m)[0]
    w, h = size(m)
    if args.write is not None:
        print("wrote", write_pbm(args.slug, clean(coverage(m, w, h) >= args.write)))
        return
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.slug}_variants.png"
    sheet({f"t{t}": clean(coverage(m, w, h) >= t) for t in (0.6, 0.5, 0.4, 0.3)}, path)
    print(f"{w} x {h}: look at {path}, then rerun with --write <threshold>")


if __name__ == "__main__":
    main()
