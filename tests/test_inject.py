"""Tests for the planted fakes. Every ship is made up."""

from dataclasses import replace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from pyproj import Geod

from ais_integrity.inject import ROWS_APART, PlantingError, plant_jumps
from ais_integrity.settings import Area, Planting

BAY = Area(37.4, 38.2, -122.6, -121.9)
SMALL = Planting(seed=7, jump_sizes_nm=(0.25, 5.0, 20.0), jumps_per_size=5, moving_above_knots=1)


@pytest.fixture
def reports():
    count = 400
    return pd.DataFrame({
        "ship_id": pd.array(["A"] * 200 + ["B"] * 200, dtype="string"),
        "time_utc": pd.date_range("2025-06-11", periods=count, freq="min", tz="UTC"),
        "latitude": 37.8, "longitude": -122.4,
        "reported_speed_kn": [12.0] * 200 + [0.0] * 190 + [None] * 10,
        "source_row": range(2, count + 2),
    })


def test_same_seed_gives_the_same_fakes_and_another_seed_does_not(reports):
    first, second = plant_jumps(reports, SMALL, BAY), plant_jumps(reports, SMALL, BAY)
    assert_frame_equal(first[0], second[0])
    assert_frame_equal(first[1], second[1])
    other = plant_jumps(reports, replace(SMALL, seed=8), BAY)[1]
    assert list(other["source_row"]) != list(first[1]["source_row"])


def test_the_fakes_are_these_exact_ones(reports):
    """Fails if a new Python or pyproj version, or a code change, would plant other fakes."""
    key = plant_jumps(reports, SMALL, BAY)[1]
    assert list(key["source_row"][:5]) == [66, 132, 109, 13, 9]


def test_the_original_is_untouched_and_only_positions_change(reports):
    before = reports.copy()
    altered, key = plant_jumps(reports, SMALL, BAY)
    assert_frame_equal(reports, before)
    places = ["latitude", "longitude"]
    assert_frame_equal(altered.drop(columns=places), reports.drop(columns=places))
    changed = (altered[places] != reports[places]).any(axis=1)
    assert set(altered.loc[changed, "source_row"]) == set(key["source_row"])


def test_the_key_matches_the_altered_copy_and_the_planned_distance(reports):
    altered, key = plant_jumps(reports, SMALL, BAY)
    placed = altered.set_index("source_row").loc[key["source_row"]]
    assert list(placed["latitude"]) == list(key["latitude_planted"])
    assert list(placed["longitude"]) == list(key["longitude_planted"])
    metres = Geod(ellps="WGS84").inv(
        key["longitude_original"], key["latitude_original"],
        key["longitude_planted"], key["latitude_planted"])[2]
    assert metres == pytest.approx(key["jump_nm"] * 1852, abs=1)  # rounding moves it under 1 m


def test_every_size_is_planted_equally_for_moving_and_still_ships(reports):
    key = plant_jumps(reports, SMALL, BAY)[1]
    assert (key.groupby(["jump_nm", "group"]).size() == 5).all()
    assert len(key) == 3 * 2 * 5
    speeds = reports.set_index("source_row")["reported_speed_kn"].loc[key["source_row"]]
    # A report without a speed is neither moving nor still, so it is never used.
    assert speeds.notna().all()
    assert list(speeds > 1) == list(key["group"] == "moving")


def test_fakes_stay_inside_the_area_and_apart_from_each_other(reports):
    key = plant_jumps(reports, SMALL, BAY)[1]
    assert all(BAY.contains(*place) for place in
               key[["latitude_planted", "longitude_planted"]].itertuples(index=False))
    assert key["source_row"].sort_values().diff().min() >= ROWS_APART


@pytest.mark.parametrize("rows", [0, 3, 40])
def test_too_few_reports_is_an_error_and_never_an_endless_loop(reports, rows):
    with pytest.raises(PlantingError, match="too few reports"):
        plant_jumps(reports.head(rows), SMALL, BAY)
