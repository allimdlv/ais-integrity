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
                   "two ships sharing one ID", "vessel carried over land, such as on a trailer",
                   "falsification")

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


def measure_pairs(cleaned: pd.DataFrame, longest_gap_minutes: float) -> pd.DataFrame:
    """Return one row per pair of consecutive reports from one ship. Expects cleaned reports.

    Distance and speed are only worked out for pairs that are close enough in time to judge. For
    the others they stay missing.
    """
    if cleaned[["ship_id", "time_utc"]].isna().any(axis=None):
        raise ValueError("clean the reports first: some have no ship or no time")

    after = cleaned.sort_values(["ship_id", "time_utc", "source_row"], ignore_index=True)
    before = after.shift()  # the row above: the previous report, if it is the same ship
    is_pair = after["ship_id"].eq(before["ship_id"]).fillna(False).astype(bool)
    a, b = before[is_pair], after[is_pair]

    gap_s = (b["time_utc"] - a["time_utc"]).dt.total_seconds()
    judged = gap_s <= longest_gap_minutes * 60
    # inv() gives two directions and the distance in metres. Only the distance is needed.
    distance_nm = pd.Series(float("nan"), index=b.index)
    distance_nm[judged] = _EARTH.inv(*(
        side.loc[judged, column].to_numpy("float64")
        for side in (a, b) for column in ("longitude", "latitude")))[2] / METRES_PER_NAUTICAL_MILE

    return pd.DataFrame({
        "ship_id": b["ship_id"],
        "time_start": a["time_utc"], "time_end": b["time_utc"],
        "latitude_start": a["latitude"], "longitude_start": a["longitude"],
        "latitude_end": b["latitude"], "longitude_end": b["longitude"],
        "distance_nm": distance_nm, "gap_s": gap_s,
        "speed_kn": distance_nm / (gap_s.clip(lower=SHORTEST_GAP_S) / 3600),
        "reported_speed_start_kn": a["reported_speed_kn"],
        "reported_speed_end_kn": b["reported_speed_kn"],
        "source_file": b["source_file"],
        "source_row_start": a["source_row"].astype("int64"), "source_row_end": b["source_row"],
        "judged": judged,
    }).reset_index(drop=True)


def flag_pairs(pairs: pd.DataFrame, speed_limit_kn: float) -> pd.DataFrame:
    """Return the pairs that need more than the limit, with an event number for each.

    One moved point usually gives two flags in a row: the jump away and the jump back. Flags in a
    row share an event number, so one problem isn't counted as two.
    """
    # A pair that was not judged has no speed, and comparing with a missing value gives False.
    flagged = pairs["speed_kn"] > speed_limit_kn
    same_ship = pairs["ship_id"].eq(pairs["ship_id"].shift()).fillna(False).astype(bool)
    starts_event = flagged & ~(flagged.shift(fill_value=False) & same_ship)

    flags = pairs[flagged].drop(columns="judged").reset_index(drop=True)
    flags.insert(0, "event", starts_event.cumsum()[flagged].to_numpy())
    flags["speed_limit_kn"] = float(speed_limit_kn)
    return _number_events_by_time(flags)


def find_impossible_speeds(cleaned: pd.DataFrame, speed_limit_kn: float,
                           longest_gap_minutes: float) -> tuple[pd.DataFrame, RuleReport]:
    """Return one row per flagged pair, plus the counts. Expects cleaned reports."""
    pairs = measure_pairs(cleaned, longest_gap_minutes)
    flags = flag_pairs(pairs, speed_limit_kn)
    judged = pairs["judged"]
    return flags, RuleReport(
        pairs=len(pairs), judged=int(judged.sum()), over_longest_gap=int((~judged).sum()),
        same_second=int((judged & (pairs["gap_s"] == 0)).sum()), flags=len(flags),
        events=int(flags["event"].nunique()), ships_flagged=int(flags["ship_id"].nunique()))


def _number_events_by_time(flags: pd.DataFrame) -> pd.DataFrame:
    """Number events 1, 2, 3 by when they start, and sort the flags to match.

    Until here they are in ship ID order. Keeping that would hint at the real IDs after masking.
    """
    first = flags.groupby("event").agg(time=("time_start", "min"), row=("source_row_start", "min"))
    order = first.sort_values(["time", "row"]).index
    flags["event"] = flags["event"].map({old: new for new, old in enumerate(order, start=1)})
    return flags.sort_values(["event", "time_start", "source_row_start"], ignore_index=True)


def round_speed(speed_kn: float, limit_kn: float) -> float:
    """Round to whole knots, unless that would move the speed to, or across, the limit.

    A flag at 50.4 knots shown as "50 knots, the limit is 50" would look like a mistake.
    """
    for decimals in range(4):
        rounded = round(speed_kn, decimals)
        if (rounded > limit_kn, rounded < limit_kn) == (speed_kn > limit_kn, speed_kn < limit_kn):
            return rounded
    return speed_kn


def explain(flag) -> str:
    """Say in plain language why one row of the flags table was flagged."""
    needed = f"{round_speed(flag.speed_kn, flag.speed_limit_kn):g}"
    limit = f"The limit is {flag.speed_limit_kn:g} knots."
    if flag.gap_s == 0:
        evidence = (f"Two reports at the same second are {flag.distance_nm:.2f} nautical miles "
                    f"apart. Even with a full second between them, that needs "
                    f"{needed} knots.")
    else:
        evidence = (f"Moving {flag.distance_nm:.2f} nautical miles in {flag.gap_s:.0f} seconds "
                    f"needs {needed} knots.")
    return f"{evidence} {limit} Possible causes: {'; '.join(POSSIBLE_CAUSES)}."
