"""
Score the rule against the answer key, and count its flags on untouched data.

Two separate questions:
1. Of the planted jumps, how many does the rule catch? The answer key makes this certain.
2. How often does it flag real, untouched traffic? Nobody knows which of those flags are right,
   because real traffic has no answer key. They are possible false alarms until checked by hand.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ais_integrity.inject import plant_jumps
from ais_integrity.pipeline import DayResult
from ais_integrity.rules.impossible_speed import flag_pairs, measure_pairs
from ais_integrity.settings import Settings

CAUGHT = "caught"
TOO_SLOW = "missed: below the limit"
NOT_JUDGED = "missed: no report close enough in time"
# The rule had already flagged this report before the jump was planted. A flag there proves
# nothing about the jump, so it counts neither as caught nor as missed.
ALREADY_FLAGGED = "left out: already flagged"
OUTCOMES = (CAUGHT, TOO_SLOW, NOT_JUDGED, ALREADY_FLAGGED)


@dataclass
class DayScore:
    planted: pd.DataFrame  # the answer key with an outcome and the speed needed. Real IDs.
    by_size: pd.DataFrame  # one row per jump size and group
    speed_limit_knots: float
    # The rule on untouched data.
    ships: int
    flags: int
    events: int
    ships_flagged: int

    @property
    def flags_per_ship(self) -> float:
        return self.flags / self.ships if self.ships else 0.0

    @property
    def events_per_ship(self) -> float:
        return self.events / self.ships if self.ships else 0.0


def score_day(day: DayResult, settings: Settings, limits: list[float] | None = None
              ) -> list[DayScore]:
    """Plant the fakes and score the rule at each limit. By default, only at the one in settings."""
    altered, key = plant_jumps(day.cleaned, settings.planting, settings.area)
    gap = settings.longest_gap_minutes
    untouched_pairs, altered_pairs = measure_pairs(day.cleaned, gap), measure_pairs(altered, gap)

    scores = []
    for limit in limits or [settings.speed_limit_knots]:
        flags = flag_pairs(untouched_pairs, limit)
        planted = mark_outcomes(key, altered_pairs, flags, limit)
        scores.append(DayScore(
            planted, count_by_size(planted), limit, ships=int(day.cleaned["ship_id"].nunique()),
            flags=len(flags), events=int(flags["event"].nunique()),
            ships_flagged=int(flags["ship_id"].nunique())))
    return scores


def mark_outcomes(key: pd.DataFrame, altered_pairs: pd.DataFrame, untouched_flags: pd.DataFrame,
                  limit: float) -> pd.DataFrame:
    """Say for every planted jump whether the rule caught it, and if not, why not."""
    judged = altered_pairs[altered_pairs["judged"]]
    # A report belongs to two pairs: with the report before it and with the one after it.
    # One flag on either is enough to catch it, so what counts is the faster of the two.
    speeds = pd.concat([judged.set_index("source_row_start")["speed_kn"],
                        judged.set_index("source_row_end")["speed_kn"]])
    needed = key["source_row"].map(speeds.groupby(level=0).max())
    flagged_before = key["source_row"].isin(
        {*untouched_flags["source_row_start"], *untouched_flags["source_row_end"]})

    outcome = pd.Series(TOO_SLOW, index=key.index)
    outcome[needed > limit] = CAUGHT
    outcome[needed.isna()] = NOT_JUDGED
    outcome[flagged_before] = ALREADY_FLAGGED
    return key.assign(needed_speed_kn=needed, outcome=outcome)


def count_by_size(planted: pd.DataFrame) -> pd.DataFrame:
    """Count the outcomes for each jump size, separately for moving and still ships."""
    counts = pd.crosstab([planted["jump_nm"], planted["group"]], planted["outcome"])
    counts = counts.reindex(columns=list(OUTCOMES), fill_value=0).reset_index()
    counts.columns.name = None
    counts["scored"] = counts[[CAUGHT, TOO_SLOW, NOT_JUDGED]].sum(axis=1)
    counts["share_caught"] = counts[CAUGHT] / counts["scored"].where(counts["scored"] > 0)
    return counts
