"""Build and run the firmware's host-side unit tests (firmware/test/*.cpp).

No system C/C++ compiler is needed: this uses Zig's bundled clang from the `ziglang`
pip package (firmware/requirements-dev.txt), as `python -m ziglang c++`.
PlatformIO's `native` env is not used because it expects gcc.

Steps:
  1. Convert tests/vectors/*.json into a C++ include (build dir, never committed), so
     the tests replay every golden vector with no hand-copied data.
  2. Compile each firmware/test/test_*.cpp together with firmware/lib/gauge_core into
     its own executable (-std=c++17 -O1 -Wall -Wextra -Werror).
  3. Run them. Exit code is nonzero if anything fails to build or any test fails.

Usage: .venv\\Scripts\\python.exe tools\\run_native_tests.py [-k SUBSTRING] [--build-dir DIR]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIRMWARE = REPO / "firmware"
TEST_DIR = FIRMWARE / "test"
CORE_SRC = FIRMWARE / "lib" / "gauge_core" / "src"
INCLUDE = FIRMWARE / "include"
VECTORS = REPO / "tests" / "vectors"
DEFAULT_BUILD = FIRMWARE / ".pio" / "native_tests"

CXXFLAGS = ["-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror"]


def have_zig() -> bool:
    return importlib.util.find_spec("ziglang") is not None


# --------------------------------------------------------------------------- vectors


def _num(x) -> str:
    """A C++ double literal that round-trips the Python value exactly."""
    if isinstance(x, bool):
        raise TypeError("bool where a number was expected")
    v = float(x)
    r = repr(v)
    if r in ("inf", "-inf", "nan"):
        raise ValueError(f"non-finite value in vectors: {r}")
    return r


def _cstr(s: str) -> str:
    return json.dumps(s)  # JSON string escapes are valid C++ for our ASCII names


def generate_vectors_include(out: Path) -> tuple[int, int, int]:
    """Write the vectors as C++ data. Returns (needle_cases, led_cases, gear_flash_cases)."""
    needle_steps, needle_cases, led_steps, led_bytes, led_cases = [], [], [], [], []
    gf_steps, gf_cases = [], []
    files = sorted(VECTORS.glob("*.json"))
    if not files:
        raise SystemExit(f"no vector files in {VECTORS}")
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        kind = data["kind"]
        for case in data["cases"]:
            cfg = case["config"]
            if kind == "needle":
                g = cfg[case["gauge"]]
                n, m = cfg["needle"], cfg["motor"]
                first = len(needle_steps)
                w = cfg.get("peg_wiggle")
                for s in case["steps"]:
                    has_dt = "dt" in s
                    needle_steps.append(
                        "{%s, %s, %s, %s, %s, %s}"
                        % (_num(s["value"]), _num(s["dt"]) if has_dt else "0.0",
                           "true" if has_dt else "false", _num(s.get("t", 0.0)), _num(s["target"]),
                           _num(s["angle"]))
                    )
                needle_cases.append(
                    "{%s, %s, %s, %s, %s, %s, %s, %s, %s, %d, %s, %s, %s, %s, %d, %d}"
                    % (_cstr(path.name), _cstr(case["name"]),
                       _num(g["min_value"]), _num(g["max_value"]), _num(g["sweep_deg"]),
                       _num(n["lag_tau_s"]), _num(n["max_slew_deg_per_s"]), _num(n["max_step_rate_hz"]),
                       _num(m["total_travel_deg"]), int(m["total_steps"]),
                       _num(w["amplitude_deg"]) if w else "0.0", _num(w["hz"]) if w else "0.0",
                       _num(case["dt"]), _num(case["initial_angle"]), first, len(case["steps"]))
                )
            elif kind == "leds":
                t, r, l = cfg["tach"], cfg["redline"], cfg["led_ring"]
                count = int(l["count"])
                first = len(led_steps)
                for s in case["steps"]:
                    leds = s["leds"]
                    if len(leds) != count:
                        raise SystemExit(f"{path.name}/{case['name']}: {len(leds)} leds, expected {count}")
                    off = len(led_bytes)
                    for rgb in leds:
                        led_bytes.extend(int(c) for c in rgb)
                    if "boot_ms" in s:  # boot step (spec 3i): no rpm inputs
                        led_steps.append("{0.0, 0.0, 0.0, false, 0, %d, true, %dL}" % (off, int(s["boot_ms"])))
                        continue
                    led_steps.append(
                        "{%s, %s, %s, %s, %d, %d, false, 0L}"
                        % (_num(s["t"]), _num(s["rpm"]), _num(s["max_rpm"]),
                           "true" if s["signal"] else "false", int(s.get("hint", 0)), off)
                    )
                led_cases.append(
                    "{%s, %s, %s, %s, %s, %s, %s, %d, %d, %d, %d, %d, %d, %dL, %d, %d}"
                    % (_cstr(path.name), _cstr(case["name"]), _num(t["min_value"]), _num(t["max_value"]),
                       _num(r["zone_start_offset_rpm"]), _num(r["shift_flash_pct"]), _num(r["shift_flash_hz"]),
                       count, int(l["first_led_index"]), int(l["arc_led_count"]),
                       int(l["base_brightness"]), int(l["lit_brightness"]), int(l["yellow_led_count"]),
                       int(cfg.get("boot", {}).get("anim_ms", 0)), first, len(case["steps"]))
                )
            elif kind == "gear_flash":
                o = cfg["oled"]
                first = len(gf_steps)
                for s in case["steps"]:
                    t_ms = int(s["t_ms"])
                    if not 0 <= t_ms < 2**32:
                        raise SystemExit(f"{path.name}/{case['name']}: t_ms {t_ms} out of uint32 range")
                    has_gear = "gear" in s
                    gf_steps.append(
                        "{%dul, %d, %s, %s, %s, %s}"
                        % (t_ms, int(s["gear"]) if has_gear else 0, _num(s["speed_mph"]) if has_gear else "0.0",
                           "true" if has_gear else "false",
                           "true" if s.get("reset") else "false", "true" if s["active"] else "false")
                    )
                gf_cases.append(
                    "{%s, %s, %dul, %dul, %s, %dul, %d, %d}"
                    % (_cstr(path.name), _cstr(case["name"]), int(o["upshift_flash_ms"]),
                       int(o["downshift_flash_ms"]), _num(o["shift_neutral_min_mph"]),
                       int(o["shift_neutral_max_ms"]), first, len(case["steps"]))
                )
            else:
                raise SystemExit(f"{path.name}: unknown kind {kind!r}")

    def arr(decl: str, rows: list[str]) -> str:
        body = ",\n".join("    " + x for x in rows) if rows else ""
        return f"{decl} = {{\n{body}\n}};\n"

    text = (
        "// GENERATED by tools/run_native_tests.py from tests/vectors/*.json. Do not edit.\n"
        "// Types are declared in firmware/test/vectors.h.\n"
        + arr("static const NeedleStepVec kNeedleSteps[]", needle_steps)
        + arr("static const NeedleCaseVec kNeedleCases[]", needle_cases)
        + arr("static const LedStepVec kLedSteps[]", led_steps)
        + arr("static const unsigned char kLedBytes[]", [", ".join(map(str, led_bytes[i:i + 24]))
                                                          for i in range(0, len(led_bytes), 24)])
        + arr("static const LedCaseVec kLedCases[]", led_cases)
        + arr("static const GearFlashStepVec kGearFlashSteps[]", gf_steps)
        + arr("static const GearFlashCaseVec kGearFlashCases[]", gf_cases)
        + f"static const int kNeedleCaseCount = {len(needle_cases)};\n"
        + f"static const int kNeedleStepCount = {len(needle_steps)};\n"
        + f"static const int kLedCaseCount = {len(led_cases)};\n"
        + f"static const int kLedStepCount = {len(led_steps)};\n"
        + f"static const int kGearFlashCaseCount = {len(gf_cases)};\n"
        + f"static const int kGearFlashStepCount = {len(gf_steps)};\n"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists() or out.read_text(encoding="utf-8") != text:
        out.write_text(text, encoding="utf-8", newline="\n")
    return len(needle_cases), len(led_cases), len(gf_cases)


# --------------------------------------------------------------------------- build/run


def compile_test(src: Path, build: Path) -> tuple[Path | None, str]:
    exe = build / (src.stem + (".exe" if sys.platform == "win32" else ""))
    core = sorted(CORE_SRC.glob("*.cpp"))
    cmd = [sys.executable, "-m", "ziglang", "c++", *CXXFLAGS,
           f"-I{CORE_SRC}", f"-I{INCLUDE}", f"-I{TEST_DIR}", f"-I{build}",
           str(src), *map(str, core), "-o", str(exe)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return None, r.stdout + r.stderr
    return exe, ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-k", default="", help="only run test files whose name contains this")
    ap.add_argument("--build-dir", type=Path, default=DEFAULT_BUILD)
    args = ap.parse_args(argv)

    if not have_zig():
        print("ziglang is not installed. Run: .venv\\Scripts\\pip install -r firmware\\requirements-dev.txt",
              file=sys.stderr)
        return 2

    build: Path = args.build_dir
    build.mkdir(parents=True, exist_ok=True)
    nc, lc, gc = generate_vectors_include(build / "vectors_data.inc")
    print(f"vectors: {nc} needle cases, {lc} LED cases, {gc} gear-flash cases from {VECTORS.relative_to(REPO)}")

    tests = [p for p in sorted(TEST_DIR.glob("test_*.cpp")) if args.k in p.name]
    if not tests:
        print("no tests selected", file=sys.stderr)
        return 1

    failed: list[str] = []
    for src in tests:
        print(f"[build] {src.name}", flush=True)
        exe, log = compile_test(src, build)
        if exe is None:
            print(log)
            failed.append(f"{src.name} (build)")
            continue
        print(f"[run]   {src.name}", flush=True)
        r = subprocess.run([str(exe)], capture_output=True, text=True)
        print(r.stdout, end="")
        if r.stderr:
            print(r.stderr, end="")
        if r.returncode != 0:
            failed.append(src.name)

    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    print(f"all {len(tests)} native test files passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
