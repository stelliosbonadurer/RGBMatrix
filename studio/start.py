#!/usr/bin/env python3
"""Start Evolvi Studio on macOS, Windows, or Linux with only Python installed.

If NumPy and Pillow are missing, the first start puts them in ``studio/.venv``.
"""

import importlib.util
import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENVIRONMENT = HERE / ".venv"
PYTHON = ENVIRONMENT / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    if sys.version_info < (3, 11):
        print("Evolvi Studio needs Python 3.11 or newer: https://www.python.org/downloads/")
        return 1
    python = sys.executable
    if not all(importlib.util.find_spec(name) for name in ("numpy", "PIL")):
        ready = ENVIRONMENT / "ready"
        if not ready.exists():
            print("First start: installing NumPy and Pillow...")
            venv.create(ENVIRONMENT, with_pip=True, clear=True)
            subprocess.run(
                [str(PYTHON), "-m", "pip", "install", "--quiet", "-r", str(HERE / "desktop" / "requirements.txt")],
                check=True,
            )
            ready.touch()
        python = str(PYTHON)
    try:
        return subprocess.run([python, "-m", "studio.desktop", *sys.argv[1:]], cwd=HERE.parent).returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
