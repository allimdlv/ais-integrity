"""
Make the sheet for checking flags by hand, and count the answers.

Usage, from the project folder:
    ais-review data/noaa/ais-2025-06-11.csv.zst

The first run saves data/review/hand-check-DATE.csv with up to 50 random flags. Look each one up on
the Position anomalies screen and write a verdict in the sheet:
    wrong        the two reports can't both be right
    false alarm  both reports could be right
    can't tell
Run the same command again to count the verdicts. It never overwrites the sheet.
"""

from __future__ import annotations

import argparse
import csv
import io
import random
from collections import Counter
from pathlib import Path

from ais_integrity.export import build_alerts
from ais_integrity.files import write_private
from ais_integrity.loaders import LoadError
from ais_integrity.loaders.noaa import day_in_name
from ais_integrity.masking import MaskingError, mask_ships
from ais_integrity.pipeline import analyze_day
from ais_integrity.settings import SettingsError, load_settings

SHEET_SIZE = 50
VERDICTS = ("wrong", "false alarm", "can't tell")
# The confidence label is left out on purpose. Seeing it first could sway the person checking.
COPIED = ("alert_id", "event_id", "vessel_ref", "time_start", "time_end", "distance_nm", "gap_s",
          "speed_kn", "speed_limit_kn")
COLUMNS = ("check", *COPIED, "source_rows", "verdict", "notes")
MAX_SHEET_BYTES = 1024 * 1024


class SheetError(ValueError):
    """The sheet can't be read, or belongs to other results."""


def sheet_path(data: Path, date) -> Path:
    return data / "review" / f"hand-check-{date}.csv"


def pick_flags(alerts: list[dict], seed: int) -> list[dict]:
    """Up to 50 flags at random, or all of them if there are fewer, in time order."""
    dice = random.Random(seed)  # only random() repeats in every Python version
    drawn = sorted(alerts, key=lambda alert: dice.random())[:SHEET_SIZE]
    return sorted(drawn, key=lambda alert: alert["alert_id"])


def build_sheet(alerts: list[dict], seed: int) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for number, alert in enumerate(pick_flags(alerts, seed), start=1):
        rows = "; ".join(map(str, alert["source_rows"]))
        writer.writerow([number, *(alert[name] for name in COPIED), rows, "", ""])
    return out.getvalue()


def count_verdicts(path: Path, alerts: list[dict], seed: int) -> Counter:
    """Count each verdict. Rows without one count as "not checked"."""
    try:
        if path.stat().st_size > MAX_SHEET_BYTES:
            raise SheetError(f"{path} is too large to be a hand-check sheet")
        # Excel puts an invisible mark at the start of the file. utf-8-sig accepts both.
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise SheetError(f"cannot read {path}. Save it as a UTF-8 CSV file.") from e

    # The same alert number can mean another flag once the limit has changed.
    expected = [(alert["alert_id"], "; ".join(map(str, alert["source_rows"])))
                for alert in pick_flags(alerts, seed)]
    if [(row.get("alert_id"), row.get("source_rows")) for row in rows] != expected:
        raise SheetError(f"{path} does not match the current flags. The settings or the sheet's "
                         "rows have changed since it was made. Move it away and make a new one.")
    counts = Counter()
    for row in rows:
        # Spreadsheets like to swap a straight apostrophe for a curly one.
        verdict = (row.get("verdict") or "").strip().lower().replace("’", "'")
        if verdict and verdict not in VERDICTS:
            raise SheetError(f"{path}: the verdict for {row['alert_id']} must be one of: "
                             f"{', '.join(VERDICTS)}")
        counts[verdict or "not checked"] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Make or count the sheet for checking flags by hand")
    p.add_argument("file", type=Path, help="A NOAA daily file, ais-YYYY-MM-DD.csv.zst")
    p.add_argument("--config", type=Path, default=Path("config.yaml"),
                   help="Settings file (default: config.yaml)")
    p.add_argument("--data", type=Path, default=Path("data"),
                   help="Folder for the sheet and the ship references (default: data)")
    args = p.parse_args(argv)
    try:
        settings = load_settings(args.config)
        day = analyze_day(args.file, settings)
        alerts = build_alerts(mask_ships(day.flags, args.data / "private" / "ship_refs.csv"),
                              settings)
        path, seed = sheet_path(args.data, day_in_name(args.file)), settings.planting.seed
        if not alerts:
            print("There are no flags to check on this day.")
        elif path.exists():
            counts = count_verdicts(path, alerts, seed)
            print(f"{path}: {counts.total()} flags")
            for name in (*VERDICTS, "not checked"):
                print(f"  {name + ':':<13}{counts[name]:>4}")
        else:
            write_private(path, build_sheet(alerts, seed))
            print(f"Saved {len(pick_flags(alerts, seed))} of {len(alerts):,} flags in {path}\n"
                  f"Fill in the verdict column with one of: {', '.join(VERDICTS)}")
    except (LoadError, MaskingError, SettingsError, SheetError, OSError) as e:
        p.exit(1, f"Error: {e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
