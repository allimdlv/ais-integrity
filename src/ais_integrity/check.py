"""
Check one NOAA daily file with the speed rule.

Usage, from the project folder:
    ais-check data/noaa/ais-2025-06-11.csv.zst

Prints counts only, never ship names or IDs.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ais_integrity.clean import clean_reports
from ais_integrity.loaders import LoadError
from ais_integrity.loaders.noaa import load_noaa
from ais_integrity.rules.impossible_speed import RuleReport, find_impossible_speeds
from ais_integrity.settings import SettingsError, load_area, load_longest_gap, load_speed_limit


def format_check(file: str, report: RuleReport, speed_limit: float, longest_gap: float) -> str:
    return "\n".join([
        f"File:                       {file}",
        f"Pairs of reports:           {report.pairs:,}",
        f"  Not judged, over {longest_gap:g} min:  {report.over_longest_gap:,}",
        f"  Judged:                   {report.judged:,}",
        f"    At the same second:     {report.same_second:,}",
        f"Flags above {speed_limit:g} knots:       {report.flags:,}",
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
        area, longest_gap = load_area(args.config), load_longest_gap(args.config)
        speed_limit = load_speed_limit(args.config)
        table, _ = load_noaa(args.file, area)
    except (LoadError, SettingsError) as e:
        p.exit(1, f"Error: {e}\n")
    cleaned, _ = clean_reports(table, speed_limit)
    _, report = find_impossible_speeds(cleaned, speed_limit, longest_gap)
    print(format_check(args.file.name, report, speed_limit, longest_gap))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
