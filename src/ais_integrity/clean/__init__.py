"""
Remove reports that can't be used, and count everything that looks odd.

The rule here: remove a report only if it can't be checked or adds nothing. Odd-looking reports
stay in, because they may be the position anomalies this project exists to find. Quietly dropping
them would make the results look better than they are.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class CleanReport:
    # Removed. Each report is counted once, under the first reason that applies.
    missing_ship: int
    missing_time: int
    exact_repeat: int
    # Kept, only counted. A report can appear in both counts.
    same_time_different_place: int
    reported_speed_above_limit: int
    # Totals. received = the three removed counts + kept.
    received: int
    kept: int


def clean_reports(table: pd.DataFrame, speed_limit_kn: float) -> tuple[pd.DataFrame, CleanReport]:
    """Return a cleaned copy of the common record, and the counts."""
    no_ship = table["ship_id"].isna()
    no_time = table["time_utc"].isna() & ~no_ship
    usable = table[~no_ship & ~no_time].sort_values(["ship_id", "time_utc", "source_row"])

    # The same ship at the same time and place adds nothing. Keep the first copy in the file.
    repeat = usable.duplicated(["ship_id", "time_utc", "latitude", "longitude"], keep="first")
    kept = usable[~repeat].reset_index(drop=True)

    # Exact repeats are gone, so any reports still sharing a ship and time disagree on the place.
    # Nothing here says which one is right, so both stay.
    conflict = kept.duplicated(["ship_id", "time_utc"], keep=False)
    # A missing speed is not above the limit: comparing with a missing value gives False.
    fast = kept["reported_speed_kn"] > speed_limit_kn

    return kept, CleanReport(
        missing_ship=int(no_ship.sum()), missing_time=int(no_time.sum()),
        exact_repeat=int(repeat.sum()), same_time_different_place=int(conflict.sum()),
        reported_speed_above_limit=int(fast.sum()), received=len(table), kept=len(kept))
