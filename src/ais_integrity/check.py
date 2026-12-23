"""
Check one NOAA daily file with the speed rule.

Usage, from the project folder:
    ais-check data/noaa/ais-2025-06-11.csv.zst

Prints counts only, never ship names or IDs.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ais_integrity.loaders import LoadError
from ais_integrity.pipeline import analyze_day
from ais_integrity.rules.impossible_speed import RuleReport
from ais_integrity.settings import Settings, SettingsError, load_settings


def format_check(file: str, report: RuleReport, settings: Settings) -> str:
    return "\n".join([
        f"File:                       {file}",
        f"Pairs of reports:           {report.pairs:,}",
        f"  Not judged, over {settings.longest_gap_minutes:g} min:  {report.over_longest_gap:,}",
        f"  Judged:                   {report.judged:,}",
        f"    At the same second:     {report.same_second:,}",
        f"Flags above {settings.speed_limit_knots:g} knots:       {report.flags:,}",
        f"  Grouped into events:      {report.events:,}",
        f"  Ships with a flag:        {report.ships_flagged:,}",
        "",
        "A flag is a position anomaly. It does not show the cause, and some may be false alarms.",
    ])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Check one NOAA daily AIS file with the speed rule")
    p.add_argument("file", type=Path, help="A NOAA daily file, ais-YYYY-MM-DD.csv.zst")
    p.add_argument("--config", type=Path, default=Path("config.yaml"),
                   help="Settings file (default: config.yaml)")
    args = p.parse_args(argv)
    try:
        settings = load_settings(args.config)
        day = analyze_day(args.file, settings)
    except (LoadError, SettingsError, OSError) as e:
        p.exit(1, f"Error: {e}\n")
    print(format_check(day.loading.source_file, day.rule, settings))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
