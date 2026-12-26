"""Makes `src` an importable package whose modules resolve their own absolute imports.

Every module here imports from the `src/` root (`from config import settings`), so
`src/` must be on sys.path. Importing the package does that, which is what makes
`python -m src.main` work alongside `python src/main.py`.
"""

import sys
from pathlib import Path

_SRC_ROOT = str(Path(__file__).resolve().parent)

if _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)
