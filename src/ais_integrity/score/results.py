"""
Save a score as a file, and make sure the final test counts only once.

Trying the final day again with other settings until the number looks good would defeat the test. So
the first result stands, and a different one is refused.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict
from datetime import date
from pathlib import Path

from ais_integrity.files import write_private
from ais_integrity.pipeline import DayResult
from ais_integrity.rules.impossible_speed import RULE_ID, RULE_VERSION
from ais_integrity.score import DayScore
from ais_integrity.settings import Settings


class ResultError(ValueError):
    """This result may not be made, shown or saved."""


def result_path(data: Path, day: date) -> Path:
    return data / "results" / f"score-{day}.json"


def result_text(day: DayResult, role: str, settings: Settings, score: DayScore) -> str:
    """The result as JSON. No ship IDs, and no clock time, so a rerun gives exactly the same."""
    return json.dumps({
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
    }, indent=2, allow_nan=False) + "\n"


def save_result(text: str, role: str, data: Path, day: date) -> None:
    path = result_path(data, day)
    if role == "final_test" and path.exists():
        check_final_result(text, data, day)
    write_private(path, text)


def check_final_result(text: str, data: Path, day: date) -> None:
    """Raise unless this is the final result that was already saved."""
    path = result_path(data, day)
    if not path.exists():
        raise ResultError("The final test has not been run. Run it once with ais-score.")
    if path.read_text(encoding="utf-8") != text:
        raise ResultError(f"The final test was already run with another outcome, saved in {path}. "
                          "It counts once, so this new result is not saved or shown.")
