import sys
from pathlib import Path

# pc/ modules import each other as top-level modules (e.g. `from telemetry import Telemetry`).
PC_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PC_DIR))
REPO_ROOT = PC_DIR.parent
