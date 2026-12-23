"""
Rule 1: impossible speed.

For two consecutive reports from one ship, work out the speed needed to travel between them. Flag
the pair if that speed is above the limit. A flag is a position anomaly: it shows that the two
reports don't fit together, not why, and not which of the two is wrong.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from pyproj import Geod

RULE_ID = "impossible_speed"
RULE_VERSION = "1.0"
METRES_PER_NAUTICAL_MILE = 1852

# Times are whole seconds, so two reports with the same time could really be almost a second
# apart. Treating the gap as one second also avoids dividing by zero.
SHORTEST_GAP_S = 1

# Listed with every flag, in no order of likelihood. The rule can't tell them apart.
POSSIBLE_CAUSES = ("data fault, such as a wrong time or position", "GPS interference",
                   "two ships sharing one ID", "falsification")

# WGS 84 is the model of the Earth's shape that GPS uses.
_EARTH = Geod(ellps="WGS84")


@dataclass
class RuleReport:
    # Every pair of consecutive reports is either judged or over the longest gap.
    pairs: int
    judged: int
    over_longest_gap: int
    same_second: int  # judged pairs with the same time
    flags: int
    events: int
    ships_flagged: int


def find_impossible_speeds(cleaned: pd.DataFrame, speed_limit_kn: float,
                           longest_gap_minutes: float) -> tuple[pd.DataFrame, RuleReport]:
    """Return one row per flagged pair, plus the counts. Expects cleaned reports.

    One moved point usually gives two flags in a row: the jump away and the jump back. Flags in a
    row share an event number, so one problem isn't counted as two.
    """
    if cleaned[["ship_id", "time_utc"]].isna().any(axis=None):
        raise ValueError("clean the reports first: some have no ship or no time")

    after = cleaned.sort_values(["ship_id", "time_utc", "source_row"], ignore_index=True)
    before = after.shift()  # the row above: the previous report, if it is the same ship
    is_pair = after["ship_id"].eq(before["ship_id"]).fillna(False).astype(bool)

    gap_s = (after["time_utc"] - before["time_utc"]).dt.total_seconds()
    judged = is_pair & (gap_s <= longest_gap_minutes * 60)

    # inv() gives two directions and the distance in metres. Only the distance is needed.
    distance_nm = pd.Series(float("nan"), index=after.index)
    a, b = before[judged], after[judged]
    distance_nm[judged] = _EARTH.inv(
        a["longitude"].to_numpy("float64"), a["latitude"].to_numpy("float64"),
        b["longitude"].to_numpy("float64"), b["latitude"].to_numpy("float64"),
    )[2] / METRES_PER_NAUTICAL_MILE

    speed_kn = distance_nm / (gap_s.clip(lower=SHORTEST_GAP_S) / 3600)
    flagged = judged & (speed_kn > speed_limit_kn)

    # An event starts at a flag whose previous row is not flagged. A ship's first row is never
    # flagged, because it has no report before it, so two ships can't end up in one event.
    starts_event = flagged & ~flagged.shift(fill_value=False)

    a, b = before[flagged], after[flagged]
    flags = pd.DataFrame({
        "event": starts_event.cumsum()[flagged],
        "ship_id": b["ship_id"],
        "time_start": a["time_utc"], "time_end": b["time_utc"],
        "latitude_start": a["latitude"], "longitude_start": a["longitude"],
        "latitude_end": b["latitude"], "longitude_end": b["longitude"],
        "distance_nm": distance_nm[flagged], "gap_s": gap_s[flagged],
        "speed_kn": speed_kn[flagged], "speed_limit_kn": float(speed_limit_kn),
        "reported_speed_start_kn": a["reported_speed_kn"],
        "reported_speed_end_kn": b["reported_speed_kn"],
        "source_file": b["source_file"],
        "source_row_start": a["source_row"].astype("int64"), "source_row_end": b["source_row"],
    }).reset_index(drop=True)
    flags = _number_events_by_time(flags)

    return flags, RuleReport(
        pairs=int(is_pair.sum()), judged=int(judged.sum()),
        over_longest_gap=int((is_pair & ~judged).sum()),
        same_second=int((judged & (gap_s == 0)).sum()), flags=len(flags),
        events=int(flags["event"].nunique()), ships_flagged=int(flags["ship_id"].nunique()))


def _number_events_by_time(flags: pd.DataFrame) -> pd.DataFrame:
    """Number events 1, 2, 3 by when they start, and sort the flags to match.

    Until here they are in ship ID order. Keeping that would hint at the real IDs after masking.
    """
    first = flags.groupby("event").agg(time=("time_start", "min"), row=("source_row_start", "min"))
    order = first.sort_values(["time", "row"]).index
    flags["event"] = flags["event"].map({old: new for new, old in enumerate(order, start=1)})
    return flags.sort_values(["event", "time_start", "source_row_start"], ignore_index=True)


def explain(flag) -> str:
    """Say in plain language why one row of the flags table was flagged."""
    limit = f"The limit is {flag.speed_limit_kn:g} knots."
    if flag.gap_s == 0:
        evidence = (f"Two reports at the same second are {flag.distance_nm:.2f} nautical miles "
                    f"apart. Even with a full second between them, that needs "
                    f"{flag.speed_kn:.0f} knots.")
    else:
        evidence = (f"Moving {flag.distance_nm:.2f} nautical miles in {flag.gap_s:.0f} seconds "
                    f"needs {flag.speed_kn:.0f} knots.")
    return f"{evidence} {limit} Possible causes: {'; '.join(POSSIBLE_CAUSES)}."
