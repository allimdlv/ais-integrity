"""
Open the screens for one NOAA daily file.

Usage, from the project folder:
    ais-app data/noaa/ais-2025-06-11.csv.zst

The app has no password, so it must never be reachable from another computer. This command sets that
itself, and does not rely on .streamlit/config.toml being found.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

SAFE_OPTIONS = ["--server.address=localhost", "--browser.gatherUsageStats=false",
                "--client.showErrorDetails=none", "--client.toolbarMode=minimal"]


def command(file: Path) -> list[str]:
    app = Path(__file__).with_name("main.py")
    return [sys.executable, "-m", "streamlit", "run", str(app), *SAFE_OPTIONS, "--", str(file)]


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Open the screens for one NOAA daily AIS file")
    p.add_argument("file", type=Path, help="A NOAA daily file, ais-YYYY-MM-DD.csv.zst")
    args = p.parse_args(argv)
    if not args.file.is_file():
        p.exit(1, f"Error: cannot find {args.file}\n")
    # Replaces this program with Streamlit. No shell is involved, so a file name can't run anything.
    os.execv(sys.executable, command(args.file.resolve()))
