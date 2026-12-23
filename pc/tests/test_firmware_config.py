"""firmware/include/gauge_config.h is generated from config/gauge.json and must not be stale."""

from __future__ import annotations

import json
import subprocess
import sys

from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "tools" / "gen_firmware_config.py"
CONFIG = REPO_ROOT / "config" / "gauge.json"


def _run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def test_header_is_current():
    r = _run("--check")
    assert r.returncode == 0, r.stderr + "\nRun tools/gen_firmware_config.py and commit the header."


def test_check_detects_a_changed_value(tmp_path):
    out = tmp_path / "gauge_config.h"
    assert _run("--config", CONFIG, "--out", out).returncode == 0
    assert _run("--config", CONFIG, "--out", out, "--check").returncode == 0
    text = out.read_text(encoding="utf-8")
    assert "constexpr float TACH_SWEEP_DEG = 270.0f;" in text
    assert "constexpr float SPEEDO_MAX = 250.0f;" in text
    assert "constexpr double TACH_SCALE_THRESHOLD_RPM = 12500.0;" in text
    assert "constexpr double TACH_HIGH_RPM_FACTOR = 0.5;" in text
    assert "namespace gauge_config" in text and "GENERATED" in text

    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    cfg["tach"]["sweep_deg"] = 250
    changed = tmp_path / "gauge.json"
    changed.write_text(json.dumps(cfg), encoding="utf-8")
    r = _run("--config", changed, "--out", out, "--check")
    assert r.returncode == 1
    assert "stale" in r.stderr


def test_check_fails_when_header_missing(tmp_path):
    r = _run("--config", CONFIG, "--out", tmp_path / "nope.h", "--check")
    assert r.returncode == 1


def test_output_is_deterministic(tmp_path):
    a, b = tmp_path / "a.h", tmp_path / "b.h"
    _run("--config", CONFIG, "--out", a)
    _run("--config", CONFIG, "--out", b)
    assert a.read_bytes() == b.read_bytes()
