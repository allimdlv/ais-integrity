"""
Plant fake jumps in a copy of the data, and keep an answer key.

One fake is one report whose position is moved by a known distance in a random direction. Its time
and reported speed stay as they were. The altered copy carries no mark, so the rule can't tell
which reports were changed. Only the answer key knows.

Everything here stays in memory and in files. Nothing is ever transmitted.

LIMIT: fakes always stay inside the test area. The loader drops reports outside it, so a jump that
leaves the area could never reach the rule.
"""

from __future__ import annotations

import random

import pandas as pd
from pyproj import Geod

from ais_integrity.rules.impossible_speed import METRES_PER_NAUTICAL_MILE
from ais_integrity.settings import Area, Planting

DECIMALS = 5  # as in the NOAA files, about 1 metre
# Fakes stay at least this many rows apart, so that no pair of reports holds two of them.
ROWS_APART = 3
TRIES_PER_FAKE = 1000

_EARTH = Geod(ellps="WGS84")


class PlantingError(ValueError):
    """The fakes can't be planted as the settings ask."""


def plant_jumps(cleaned: pd.DataFrame, planting: Planting, area: Area
                ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return an altered copy of the reports, and the answer key with one row per fake.

    Reports are picked at random from all that have a reported speed, so some fakes land on
    reports with no neighbour close in time. The rule can't judge those, and the score says so.
    """
    # Only random() is promised to give the same numbers in every Python version, so nothing else
    # from the random module is used.
    # This is for repeatable tests, not for secrets. Masking uses the secrets module instead.
    dice = random.Random(planting.seed)
    speed = cleaned["reported_speed_kn"]
    moving = speed > planting.moving_above_knots
    groups = {"moving": cleaned.index[moving].tolist(),
              "still": cleaned.index[speed.notna() & ~moving].tolist()}

    altered = cleaned.copy()
    used: set[int] = set()
    key = []
    for size_nm in planting.jump_sizes_nm:
        for group, rows in groups.items():
            for _ in range(planting.jumps_per_size):
                row, latitude, longitude = _pick(dice, rows, used, cleaned, size_nm, area)
                used.add(row)
                altered.loc[row, ["latitude", "longitude"]] = latitude, longitude
                original = cleaned.loc[row]
                key.append({
                    "plant_id": f"plant-{len(key) + 1:04d}", "group": group, "jump_nm": size_nm,
                    "ship_id": original["ship_id"], "time_utc": original["time_utc"],
                    "source_row": original["source_row"],
                    "latitude_original": original["latitude"],
                    "longitude_original": original["longitude"],
                    "latitude_planted": latitude, "longitude_planted": longitude,
                })
    return altered, pd.DataFrame(key)


def _pick(dice: random.Random, rows: list[int], used: set[int], cleaned: pd.DataFrame,
          size_nm: float, area: Area) -> tuple[int, float, float]:
    """Pick one unused report and a new position for it inside the area."""
    for _ in range(TRIES_PER_FAKE if rows else 0):
        row = rows[int(dice.random() * len(rows))]
        direction = dice.random() * 360
        if any(row + step in used for step in range(1 - ROWS_APART, ROWS_APART)):
            continue
        longitude, latitude, _ = _EARTH.fwd(
            cleaned.at[row, "longitude"], cleaned.at[row, "latitude"], direction,
            size_nm * METRES_PER_NAUTICAL_MILE)
        latitude, longitude = round(latitude, DECIMALS), round(longitude, DECIMALS)
        if area.contains(latitude, longitude):
            return row, latitude, longitude
    raise PlantingError(f"There are too few reports to plant every {size_nm:g} nautical mile jump. "
                        "Lower jumps_per_size, or use a file with more reports.")
