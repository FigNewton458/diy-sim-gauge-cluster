"""Runs the firmware's host-side C++ tests (tools/run_native_tests.py).

Skipped, not failed, where the dev-only compiler (ziglang, from
firmware/requirements-dev.txt) isn't installed, e.g. on the gaming PC.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys

import pytest

from conftest import REPO_ROOT

SCRIPT = REPO_ROOT / "tools" / "run_native_tests.py"


@pytest.mark.skipif(importlib.util.find_spec("ziglang") is None,
                    reason="ziglang not installed (pip install -r firmware/requirements-dev.txt)")
def test_firmware_native_tests_pass():
    r = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stdout[-6000:] + r.stderr[-3000:]
