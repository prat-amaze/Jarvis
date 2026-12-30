"""Makes `src` importable so modules can use absolute imports."""

import sys
from pathlib import Path

_SRC_ROOT = str(Path(__file__).resolve().parent)

if _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)
