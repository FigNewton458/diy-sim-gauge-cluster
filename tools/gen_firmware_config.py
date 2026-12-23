"""Generate firmware/include/gauge_config.h from config/gauge.json.

Deterministic (no timestamps), so the header only changes when the config does.

Usage:
  .venv/Scripts/python.exe tools/gen_firmware_config.py            # write the header
  .venv/Scripts/python.exe tools/gen_firmware_config.py --check    # exit 1 if it is stale
  options: --config PATH  --out PATH
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO / "config" / "gauge.json"
DEFAULT_OUT = REPO / "firmware" / "include" / "gauge_config.h"

# (section, key, C++ type, C++ name). Order here is the order in the header.
# LED zone/flash fractions are double so the firmware's threshold comparisons match the
# Python reference exactly (see tests/vectors/README.md); 0.6f != 0.6 would move an LED
# that sits exactly on a zone boundary. OLED_SHIFT_NEUTRAL_MIN_MPH is double for the same
# reason (GearFlash compares speed in double). Needle constants can stay float.
FIELDS: list[tuple[str, str, str, str]] = [
    ("speedo", "min_value", "float", "SPEEDO_MIN"),
    ("speedo", "max_value", "float", "SPEEDO_MAX"),
    ("speedo", "sweep_deg", "float", "SPEEDO_SWEEP_DEG"),
    ("tach", "min_value", "float", "TACH_MIN"),
    ("tach", "max_value", "float", "TACH_MAX"),
    ("tach", "sweep_deg", "float", "TACH_SWEEP_DEG"),
    ("tach_scaling", "threshold_rpm", "double", "TACH_SCALE_THRESHOLD_RPM"),
    ("tach_scaling", "high_rpm_factor", "double", "TACH_HIGH_RPM_FACTOR"),
    ("shift_light", "fallback_frac", "double", "SHIFT_FALLBACK_FRAC"),
    ("peg_wiggle", "amplitude_deg", "float", "PEG_WIGGLE_AMPLITUDE_DEG"),
    ("peg_wiggle", "hz", "float", "PEG_WIGGLE_HZ"),
    ("needle", "lag_tau_s", "float", "NEEDLE_LAG_TAU_S"),
    ("needle", "max_slew_deg_per_s", "float", "NEEDLE_MAX_SLEW_DEG_PER_S"),
    ("needle", "max_step_rate_hz", "float", "NEEDLE_MAX_STEP_RATE_HZ"),
    ("motor", "total_steps", "int32_t", "MOTOR_TOTAL_STEPS"),
    ("motor", "total_travel_deg", "float", "MOTOR_TOTAL_TRAVEL_DEG"),
    ("motor", "home_overshoot_steps", "int32_t", "MOTOR_HOME_OVERSHOOT_STEPS"),
    ("redline", "zone_start_offset_rpm", "double", "REDLINE_ZONE_START_OFFSET_RPM"),
    ("redline", "shift_flash_pct", "double", "REDLINE_SHIFT_FLASH_PCT"),
    ("redline", "shift_flash_hz", "double", "REDLINE_SHIFT_FLASH_HZ"),
    ("led_ring", "count", "uint8_t", "LED_COUNT"),
    ("led_ring", "first_led_index", "uint8_t", "LED_FIRST_INDEX"),
    ("led_ring", "arc_led_count", "uint8_t", "LED_ARC_COUNT"),
    ("led_ring", "base_brightness", "uint8_t", "LED_BASE_BRIGHTNESS"),
    ("led_ring", "lit_brightness", "uint8_t", "LED_LIT_BRIGHTNESS"),
    ("led_ring", "yellow_led_count", "uint8_t", "LED_YELLOW_COUNT"),
    ("boot", "anim_ms", "uint32_t", "BOOT_ANIM_MS"),
    ("oled", "upshift_flash_ms", "uint32_t", "OLED_UPSHIFT_FLASH_MS"),
    ("oled", "downshift_flash_ms", "uint32_t", "OLED_DOWNSHIFT_FLASH_MS"),
    ("oled", "shift_neutral_min_mph", "double", "OLED_SHIFT_NEUTRAL_MIN_MPH"),
    ("oled", "shift_neutral_max_ms", "uint32_t", "OLED_SHIFT_NEUTRAL_MAX_MS"),
    ("serial", "baud", "uint32_t", "SERIAL_BAUD"),
    ("serial", "no_signal_timeout_s", "float", "SERIAL_NO_SIGNAL_TIMEOUT_S"),
]


def _fmt(value: Any, ctype: str, where: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    if ctype in ("float", "double"):
        text = repr(float(value))
        if "e" not in text and "." not in text:
            text += ".0"
        return text + ("f" if ctype == "float" else "")
    if float(value) != int(value):
        raise ValueError(f"{where}: expected an integer for {ctype}, got {value!r}")
    v = int(value)
    if ctype == "uint8_t" and not 0 <= v <= 255:
        raise ValueError(f"{where}: {v} out of range for uint8_t")
    if ctype in ("uint8_t", "uint32_t") and v < 0:
        raise ValueError(f"{where}: {v} must be non-negative for {ctype}")
    return f"{v}u" if ctype.startswith("uint") else str(v)


def generate(cfg: dict[str, Any]) -> str:
    lines = [
        "// GENERATED, do not edit.",
        "// Edit config/gauge.json and run: .venv/Scripts/python.exe tools/gen_firmware_config.py",
        "// Behavior is specified in docs/gauge_model.md.",
        "#ifndef GAUGE_CONFIG_H",
        "#define GAUGE_CONFIG_H",
        "",
        "#include <stdint.h>",
        "",
        "namespace gauge_config {",
    ]
    section = None
    for sec, key, ctype, name in FIELDS:
        if sec != section:
            lines.append("")
            lines.append(f"// {sec}")
            section = sec
        if sec not in cfg or key not in cfg[sec]:
            raise KeyError(f"config is missing {sec}.{key}")
        lines.append(f"constexpr {ctype} {name} = {_fmt(cfg[sec][key], ctype, f'{sec}.{key}')};")
    lines += [
        "",
        "}  // namespace gauge_config",
        "",
        "#endif  // GAUGE_CONFIG_H",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true", help="exit 1 if the header on disk is stale")
    args = ap.parse_args(argv)

    text = generate(json.loads(args.config.read_text(encoding="utf-8")))
    if args.check:
        current = args.out.read_text(encoding="utf-8") if args.out.exists() else None
        if current != text:
            print(
                f"{args.out} is stale or missing. Run: .venv/Scripts/python.exe tools/gen_firmware_config.py",
                file=sys.stderr,
            )
            return 1
        print(f"{args.out} is up to date.")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
