"""Runs the whole test suite and prints a summary.

    uv run python src/tests/run_all.py
"""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = Path(__file__).resolve().parent


def main() -> int:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(TESTS_DIR),
            "-v",
            "--tb=short",
            "-p",
            "no:cacheprovider",
        ],
        cwd=REPO_ROOT,
    )
    print()
    print("PASSED" if result.returncode == 0 else "FAILED")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
