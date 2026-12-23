"""
Check one day and save its alerts as JSON Lines, CSV and GeoJSON.

Usage, from the project folder:
    ais-export data/noaa/ais-2025-06-11.csv.zst

Saves three files in data/exports/. Ships are masked, but the files can still be matched to NOAA's
public data, so don't publish them.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ais_integrity.export import FORMATS, build_alerts
from ais_integrity.files import write_private
from ais_integrity.loaders import LoadError
from ais_integrity.loaders.noaa import day_in_name
from ais_integrity.masking import MaskingError, mask_ships
from ais_integrity.pipeline import analyze_day
from ais_integrity.settings import SettingsError, load_settings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Save one day's alerts in three formats")
    p.add_argument("file", type=Path, help="A NOAA daily file, ais-YYYY-MM-DD.csv.zst")
    p.add_argument("--config", type=Path, default=Path("config.yaml"),
                   help="Settings file (default: config.yaml)")
    p.add_argument("--data", type=Path, default=Path("data"),
                   help="Folder for the exports and the ship references (default: data)")
    args = p.parse_args(argv)
    try:
        settings = load_settings(args.config)
        day = analyze_day(args.file, settings)
        flags = mask_ships(day.flags, args.data / "private" / "ship_refs.csv")
        alerts = build_alerts(flags, settings)
        for ending, convert in FORMATS.items():
            path = args.data / "exports" / f"alerts-{day_in_name(args.file)}.{ending}"
            write_private(path, convert(alerts))
            print(f"Saved {len(alerts):,} alerts in {path}")
    except (LoadError, MaskingError, SettingsError, OSError) as e:
        p.exit(1, f"Error: {e}\n")
    print("Keep these files private. Ship IDs are masked, but exact times and positions can be "
          "matched to NOAA's public file.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
