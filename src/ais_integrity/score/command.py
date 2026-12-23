"""
Plant fake jumps in a copy of one day, and score the speed rule on them.

Usage, from the project folder:
    ais-score data/noaa/ais-2025-06-11.csv.zst
    ais-score data/noaa/ais-2025-08-13.csv.zst --limits 30 40 50 60

Prints counts only, never ship names or IDs. Saves the result in data/results/, and the answer key,
which holds real ship IDs, in data/private/.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict
from pathlib import Path

from ais_integrity.files import write_private
from ais_integrity.inject import PlantingError
from ais_integrity.loaders import LoadError
from ais_integrity.loaders.noaa import day_in_name
from ais_integrity.pipeline import DayResult, analyze_day
from ais_integrity.rules.impossible_speed import RULE_ID, RULE_VERSION
from ais_integrity.score import (ALREADY_FLAGGED, CAUGHT, NOT_JUDGED, TOO_SLOW, DayScore,
                                 score_day)
from ais_integrity.settings import Settings, SettingsError, load_settings


class ResultError(ValueError):
    """This result may not be made or saved."""


def format_score(file: str, role: str, score: DayScore) -> str:
    lines = [
        f"File:   {file} (test day: {role.replace('_', ' ')})",
        f"Limit:  {score.speed_limit_knots:g} knots",
        "",
        "Planted jumps, caught out of scored",
        f"{'Jump (nm)':>9}  {'Moving ships':>14}  {'Still ships':>14}",
    ]
    for size, rows in score.by_size.groupby("jump_nm"):
        cells = {row["group"]: f"{row[CAUGHT]} of {row['scored']}" for _, row in rows.iterrows()}
        lines.append(f"{size:>9g}  {cells['moving']:>14}  {cells['still']:>14}")
    totals = score.planted["outcome"].value_counts()
    lines += [
        "",
        f"Missed, speed needed was below the limit:  {totals.get(TOO_SLOW, 0):,}",
        f"Missed, no report close enough in time:    {totals.get(NOT_JUDGED, 0):,}",
        f"Left out, report was already flagged:      {totals.get(ALREADY_FLAGGED, 0):,}",
        "",
        "The rule on untouched data. These are possible false alarms until checked by hand.",
        f"Flags:   {score.flags:,}, or {score.flags_per_ship:.3f} per ship per day",
        f"Events:  {score.events:,}, or {score.events_per_ship:.3f} per ship per day",
        f"Ships:   {score.ships_flagged:,} of {score.ships:,} have a flag",
    ]
    return "\n".join(lines)


def format_comparison(scores: list[DayScore]) -> str:
    """One line per limit: what a lower limit catches, and what it costs."""
    sizes = sorted(scores[0].by_size["jump_nm"].unique())
    lines = ["Share of planted jumps caught, moving / still, in percent", "",
             "Limit  " + "".join(f"{f'{s:g} nm':>11}" for s in sizes) + "   Flags  Events"]
    for score in scores:
        share = score.by_size.set_index(["jump_nm", "group"])["share_caught"] * 100
        cells = (f"{share[size, 'moving']:.0f} / {share[size, 'still']:.0f}" for size in sizes)
        lines.append(f"{score.speed_limit_knots:>5g}  " + "".join(f"{c:>11}" for c in cells)
                     + f"{score.flags:>8,}{score.events:>8,}")
    return "\n".join([*lines, "", "Flags and events are on untouched data."])


def result_record(day: DayResult, role: str, settings: Settings, score: DayScore) -> dict:
    """The result as plain values. No ship IDs, and no clock time, so a rerun gives the same."""
    return {
        "source_file": day.loading.source_file, "source_sha256": day.loading.sha256,
        "test_day": role, "rule_id": RULE_ID, "rule_version": RULE_VERSION,
        "settings": {
            "area": asdict(settings.area), "longest_gap_minutes": settings.longest_gap_minutes,
            "speed_limit_knots": score.speed_limit_knots, "limit_locked": settings.limit_locked,
            "planting": asdict(settings.planting),
        },
        "loading": {name: value for name, value in asdict(day.loading).items()
                    if name not in ("source_file", "sha256")},
        "cleaning": asdict(day.cleaning),
        "planted_jumps": [
            {name: (None if isinstance(value, float) and math.isnan(value) else value)
             for name, value in row.items()} for row in score.by_size.to_dict("records")],
        "untouched_data": {
            "pairs": day.rule.pairs, "judged": day.rule.judged,
            "over_longest_gap": day.rule.over_longest_gap, "ships": score.ships,
            "flags": score.flags, "events": score.events, "ships_flagged": score.ships_flagged,
            "flags_per_ship_per_day": round(score.flags_per_ship, 6),
            "events_per_ship_per_day": round(score.events_per_ship, 6),
        },
    }


def save_result(record: dict, role: str, path: Path) -> None:
    text = json.dumps(record, indent=2) + "\n"
    if role == "final_test" and path.exists() and path.read_text(encoding="utf-8") != text:
        # Trying again with other settings until the number looks good would defeat the test.
        raise ResultError(f"The final test was already run with another outcome, saved in {path}. "
                          "It counts once, so this new result was not saved or shown.")
    write_private(path, text)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Score the speed rule on planted fake jumps")
    p.add_argument("file", type=Path, help="A NOAA daily file, ais-YYYY-MM-DD.csv.zst")
    p.add_argument("--config", type=Path, default=Path("config.yaml"),
                   help="Settings file (default: config.yaml)")
    p.add_argument("--data", type=Path, default=Path("data"),
                   help="Folder for results and the answer key (default: data)")
    p.add_argument("--limits", type=float, nargs="+", metavar="KNOTS",
                   help="Only compare these speed limits. Saves nothing")
    args = p.parse_args(argv)
    try:
        settings = load_settings(args.config)
        date = day_in_name(args.file)
        role = settings.test_days.role_of(date)
        if args.limits and role == "final_test":
            raise ResultError("Limits can't be compared on the final test day.")
        if args.limits and not all(math.isfinite(x) and x > 0 for x in args.limits):
            raise ResultError("Every limit must be a number above 0.")
        day = analyze_day(args.file, settings)
        scores = score_day(day, settings, args.limits)
        if args.limits:
            print(format_comparison(scores))
            return 0
        save_result(result_record(day, role, settings, scores[0]), role,
                    args.data / "results" / f"score-{date}.json")
        write_private(args.data / "private" / f"answer-key-{date}.csv",
                      scores[0].planted.to_csv(index=False, lineterminator="\n"))
    except (LoadError, SettingsError, PlantingError, ResultError) as e:
        p.exit(1, f"Error: {e}\n")
    print(format_score(day.loading.source_file, role, scores[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
