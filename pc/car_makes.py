"""Which make a car belongs to, and that make's OLED logo.

Works from the name pc/car_names.py returns, so a name typed on the phone picks the logo too.
Art is config/logos/<make>.pbm. An empty or missing folder is fine: every car then gets the
"no logo" line, which is how the public version of this project runs.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from car_names import CONFIG_DIR
from protocol import MAX_LOGO_PX, NO_LOGO_LINE, logo_bytes, logo_line

LOGO_DIR = CONFIG_DIR / "logos"

_YEAR = re.compile(r"^\d{4}\s+")
# Racing teams and tuners named before the car's maker.
_TEAM = re.compile(r"^(?:Formula Drift #\d+\s+)?(?:Forsberg Racing\s+|DeBerti\s+)?", re.IGNORECASE)

# Sub-brands with their own logo: these win over the parent, wherever they appear in the name.
_SUB_BRANDS = (
    (re.compile(r"\bCorvette\b", re.IGNORECASE), "corvette"),
    (re.compile(r"\bViper\b", re.IGNORECASE), "viper"),
    (re.compile(r"\bBMW (?:M\d\b|Z\d M\b)", re.IGNORECASE), "bmw_m"),
    (re.compile(r"\bAMG\b(?! Transport)", re.IGNORECASE), "amg"),
    (re.compile(r"\bShelby\b", re.IGNORECASE), "shelby"),
    (re.compile(r"\bMustang\b", re.IGNORECASE), "mustang"),
    (re.compile(r"\bGR\b"), "gr"),
)

_MAKES = {
    "Abarth": "abarth", "Acura": "acura", "Alfa Romeo": "alfa_romeo", "Alumicraft": "alumicraft", "Apollo": "apollo",
    "Ariel": "ariel", "Aston Martin": "aston_martin", "Audi": "audi", "Austin-Healey": "austin_healey",
    "Autozam": "autozam", "BAC": "bac", "Bentley": "bentley", "BMW": "bmw", "Buick": "buick", "Cadillac": "cadillac",
    "Can-Am": "can_am", "Chevrolet": "chevrolet", "Citroen": "citroen", "Datsun": "datsun", "De Tomaso": "de_tomaso",
    "DeLorean": "delorean", "Dodge": "dodge", "Eunos": "eunos", "Exomotive": "exomotive", "Ferrari": "ferrari",
    "Fiat": "fiat", "Ford": "ford", "Funco": "funco", "Ginetta": "ginetta", "GMC": "gmc",
    "Gordon Murray": "gordon_murray", "Hennessey": "hennessey", "Hillman": "hillman", "Holden": "holden", "Honda": "honda",
    "Hyundai": "hyundai", "Jaguar": "jaguar", "Jeep": "jeep", "Jimco": "jimco", "Koenigsegg": "koenigsegg",
    "KTM": "ktm", "Lamborghini": "lamborghini", "Lancia": "lancia", "Land Rover": "land_rover", "Lexus": "lexus",
    "Lincoln": "lincoln", "Lotus": "lotus", "Lucid": "lucid", "Maserati": "maserati", "Mazda": "mazda",
    "McLaren": "mclaren", "Mercedes-Benz": "mercedes", "Meyers": "meyers", "MG": "mg", "Mini": "mini",
    "Mitsubishi": "mitsubishi", "Nissan": "nissan", "Noble": "noble", "Opel": "opel", "Pagani": "pagani",
    "Peel": "peel", "Penhall": "penhall", "Peugeot": "peugeot", "Plymouth": "plymouth", "Polaris": "polaris",
    "Pontiac": "pontiac", "Porsche": "porsche", "Radical": "radical", "Ram": "ram", "Reliant": "reliant",
    "Renault": "renault", "Rimac": "rimac", "Rivian": "rivian", "Saleen": "saleen", "Shelby": "shelby",
    "Sierra Cars": "sierra", "Subaru": "subaru", "Toyota": "toyota", "TVR": "tvr", "Ultima": "ultima",
    "Vauxhall": "vauxhall", "Volkswagen": "volkswagen", "Volvo": "volvo", "Wuling": "wuling", "Zenvo": "zenvo",
    # Aliases, sub-brands that use the parent's logo, and typos in the community list.
    "HSV": "holden", "Mazdaspeed": "mazda", "Mercedes": "mercedes", "Nisan": "nissan",
    "Bently": "bentley",
    # Named for the team or the model, not the maker.
    "599 GTB": "ferrari", "Casey Currie": "jeep", "RJ Anderson": "polaris", "Wrangler": "jeep",
}

# Named on purpose as having no maker, so a new car in the list can't silently go without one.
_NO_MAKE = ("AMG Transport Dynamics", "Box Truck", "Bus", "Flatbed Truck", "NUL_CAR_00")


def _strip(name: str) -> str:
    return _TEAM.sub("", _YEAR.sub("", name.strip()), count=1)


def _starts(text: str, prefix: str) -> bool:
    t, p = text.casefold(), prefix.casefold()
    return t == p or t.startswith(p + " ")


# Longest first, so "Mercedes-Benz" beats "Mercedes".
_BY_LENGTH = sorted(_MAKES.items(), key=lambda kv: -len(kv[0]))


def make_for(name: str) -> str | None:
    """The logo slug for a car name; None if it has no known maker."""
    for pattern, slug in _SUB_BRANDS:
        if pattern.search(name):
            return slug
    text = _strip(name)
    for prefix, slug in _BY_LENGTH:
        if _starts(text, prefix):
            return slug
    return None


def is_known(name: str) -> bool:
    """True if the name has a maker or is deliberately listed as having none."""
    return make_for(name) is not None or any(_starts(_strip(name), p) for p in _NO_MAKE)


def read_pbm(path: Path) -> tuple[int, int, list[str]]:
    """Width, height and rows of '0'/'1' from a plain PBM (P1). Whitespace in the raster is ignored,
    and '#' comments, which GIMP adds when it saves one, are skipped."""
    text = path.read_text(encoding="ascii")
    tokens = " ".join(line.split("#", 1)[0] for line in text.splitlines()).split()
    if len(tokens) < 3 or tokens[0] != "P1":
        raise ValueError("not a plain PBM")
    w, h = int(tokens[1]), int(tokens[2])
    if not (1 <= w <= MAX_LOGO_PX and 1 <= h <= MAX_LOGO_PX):
        raise ValueError(f"{w} x {h} is outside 1..{MAX_LOGO_PX}")
    bits = "".join(tokens[3:])
    if len(bits) != w * h or set(bits) - {"0", "1"}:
        raise ValueError("raster doesn't match its size")
    return w, h, [bits[y * w:(y + 1) * w] for y in range(h)]


def load_logo_lines(logo_dir: Path = LOGO_DIR) -> dict[str, str]:
    """Slug -> ready-to-send B line. A logo that can't be read is skipped: never worth failing over."""
    lines: dict[str, str] = {}
    for path in sorted(logo_dir.glob("*.pbm")):
        try:
            w, h, rows = read_pbm(path)
        except (OSError, ValueError) as e:
            print(f"logos: ignoring {path.name}: {e}", flush=True)
            continue
        lines[path.stem] = logo_line(w, h, logo_bytes(rows))
    return lines


class CarLogos:
    """The B line for a car id. Looked up every frame, so renaming a car on the phone takes effect.
    `fallback` names the art for a car with no logo of its own: the game's mark."""

    def __init__(self, name_for: Callable[[int], str | None], logo_dir: Path = LOGO_DIR,
                 fallback: str | None = None) -> None:
        self._name_for = name_for
        self.lines = load_logo_lines(logo_dir)
        self._fallback = self.lines.get(fallback or "", NO_LOGO_LINE)
        self._by_name: dict[str, str] = {}

    def line(self, car_id: int) -> str:
        name = self._name_for(car_id)
        if name is None:
            return self._fallback
        found = self._by_name.get(name)
        if found is None:
            found = self.lines.get(make_for(name) or "", self._fallback)
            self._by_name[name] = found
        return found
