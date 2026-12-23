"""Car names by id for the gear map page: the FH6 list plus names typed on the phone.

config/car_names_fh6.json   the committed list (source and caveats in its _comment)
config/car_names_local.json what was typed on the page; wins over the list; git-ignored
"""

from __future__ import annotations

import json
import os
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
LIST_PATH = CONFIG_DIR / "car_names_fh6.json"
LOCAL_PATH = CONFIG_DIR / "car_names_local.json"
MAX_NAME_LEN = 60
MAX_CAR_ID = 2 ** 31 - 1  # CarOrdinal is an S32


def _read_names(path: Path) -> dict[str, str]:
    """The file's names, or nothing if it's missing or damaged (a name is never worth failing over)."""
    try:
        names = json.loads(path.read_text(encoding="utf-8"))["names"]
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"car names: ignoring {path.name}: {e}", flush=True)
        return {}
    return {str(k): str(v) for k, v in names.items()} if isinstance(names, dict) else {}


def clean_name(name: str) -> str:
    """Collapses whitespace. Raises ValueError on control characters or an over-long name."""
    out = " ".join(name.split())
    if len(out) > MAX_NAME_LEN:
        raise ValueError(f"name is longer than {MAX_NAME_LEN} characters")
    if any(not c.isprintable() for c in out):
        raise ValueError("name has control characters")
    return out


class CarNames:
    def __init__(self, list_path: Path = LIST_PATH, local_path: Path = LOCAL_PATH) -> None:
        self.local_path = local_path
        self._list = _read_names(list_path)
        self._local = _read_names(local_path)

    def get(self, car_id: int) -> str | None:
        key = str(car_id)
        return self._local.get(key) or self._list.get(key)

    def set(self, car_id: int, name: str) -> None:
        """Saves a typed name; a blank one removes it, which brings back the list's name if any."""
        name = clean_name(name)
        if name:
            self._local[str(car_id)] = name
        else:
            self._local.pop(str(car_id), None)
        tmp = self.local_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"names": self._local}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.local_path)
