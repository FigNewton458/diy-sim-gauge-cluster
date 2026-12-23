"""Write one loop of the synthetic drive as a recording: pc/recordings/synthetic_0-200.fh6rec.

Packets are real FH6 packets (forza_fh6.encode) at 120 Hz, timestamped with
profile time, not wall-clock, so the file is identical on every run.
Usage: .venv/Scripts/python.exe tools/make_synthetic_recording.py [OUT]
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "pc"))

import forza_fh6  # noqa: E402
from drive_profile import LOOP_SECONDS, profile_at  # noqa: E402
from recording import RecordingWriter  # noqa: E402

RATE_HZ = 120
DEFAULT_OUT = REPO / "pc" / "recordings" / "synthetic_0-200.fh6rec"


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    n = int(LOOP_SECONDS * RATE_HZ)
    with RecordingWriter(out) as w:
        for i in range(n):
            t = i / RATE_HZ
            w.write(t, forza_fh6.encode(profile_at(t)))
    print(f"Wrote {n} packets ({LOOP_SECONDS:.2f} s) to {out}")


if __name__ == "__main__":
    main()
