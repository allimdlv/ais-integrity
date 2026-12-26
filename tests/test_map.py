"""Tests for the tracks and the maps. Every ship is made up."""

import json

import pandas as pd
import pytest

from ais_integrity.app import map as maps
from ais_integrity.app.tracks import build_pieces, summarize_ships, thin_path
from ais_integrity.settings import Area

BAY = Area(37.4, 38.2, -122.6, -121.9)


def reports(*rows):
    """Each row: ship, minutes after midnight (or None), latitude."""
    return pd.DataFrame({
        "vessel_ref": pd.array([r[0] for r in rows], dtype="string"),
        "time_utc": pd.to_datetime([None if r[1] is None else
                                    pd.Timestamp("2025-06-11", tz="UTC")
                                    + pd.Timedelta(minutes=r[1]) for r in rows], utc=True),
        "latitude": [r[2] for r in rows], "longitude": -122.4,
        "source_row": range(2, len(rows) + 2),
    })


# --- Tracks ----------------------------------------------------------------------------------

def test_points_are_joined_in_time_order_with_longitude_first():
    pieces = build_pieces(reports(("ship-0001", 2, 37.7), ("ship-0001", 0, 37.5),
                                  ("ship-0001", 1, 37.6)), 10)
    assert pieces["path"].tolist() == [[[-122.4, 37.5], [-122.4, 37.6], [-122.4, 37.7]]]


def test_a_silence_longer_than_the_limit_breaks_the_line():
    at_limit = build_pieces(reports(("ship-0001", 0, 37.5), ("ship-0001", 10, 37.6)), 10)
    past_limit = build_pieces(reports(("ship-0001", 0, 37.5), ("ship-0001", 10.1, 37.6)), 10)
    assert list(at_limit["reports"]) == [2]
    assert list(past_limit["reports"]) == [1, 1]


def test_a_flagged_pair_breaks_the_line():
    pieces = build_pieces(reports(("ship-0001", 0, 37.5), ("ship-0001", 1, 37.6),
                                  ("ship-0001", 2, 37.6)), 10, flagged_rows={3})
    assert list(pieces["reports"]) == [1, 2]


def test_two_ships_are_never_joined():
    pieces = build_pieces(reports(("ship-0001", 0, 37.5), ("ship-0002", 1, 37.6)), 10)
    assert list(pieces["vessel_ref"]) == ["ship-0001", "ship-0002"]


def test_reports_without_a_ship_or_time_are_left_out():
    pieces = build_pieces(reports((None, 0, 37.5), ("ship-0001", None, 37.5),
                                  ("ship-0001", 1, 37.6)), 10)
    assert pieces["reports"].sum() == 1


def test_no_reports_gives_no_pieces():
    assert build_pieces(reports(), 10).empty


def test_ship_table_adds_up_its_pieces():
    ships = summarize_ships(build_pieces(reports(
        ("ship-0001", 0, 37.5), ("ship-0002", 0, 37.5), ("ship-0002", 1, 37.5),
        ("ship-0002", 60, 37.5)), 10))
    assert ships[["vessel_ref", "reports", "pieces"]].values.tolist() == [
        ["ship-0002", 3, 2], ["ship-0001", 1, 1]]


def test_thinning_keeps_both_ends_and_drops_only_points_too_close_to_see():
    still = [[-122.4, 37.5 + n / 1_000_000] for n in range(100)]
    assert thin_path(still) == [still[0], still[-1]]
    moving = [[-122.4, 37.5 + n / 100] for n in range(100)]
    assert thin_path(moving) == moving
    assert thin_path(still[:1]) == still[:1]


# --- Maps ------------------------------------------------------------------------------------

def layers_of(layers):
    deck = json.loads(maps.make_deck(layers, maps.view_of_area(BAY)).to_json())
    return {layer["id"]: layer["data"] for layer in deck["layers"]}


def flags(*events):
    return pd.DataFrame({
        "event": events, "vessel_ref": "ship-0001", "speed_kn": 80.0, "speed_limit_kn": 50.0,
        "latitude_start": 37.5, "longitude_start": -122.4,
        "latitude_end": 37.6, "longitude_end": -122.3})


def test_background_map_is_off_unless_asked_for():
    view = maps.view_of_area(BAY)
    off = json.loads(maps.make_deck([maps.place_layer()], view).to_json())
    # A missing or empty style is not enough: Streamlit then loads an online map by itself.
    assert off["mapStyle"].startswith("data:")
    assert "http" not in json.dumps(off)
    assert "cartocdn" in maps.make_deck([], view, street_map=True).to_json()


def test_land_is_drawn_under_everything_but_not_over_a_street_map():
    view = maps.view_of_area(BAY)
    plain = json.loads(maps.make_deck([maps.place_layer()], view).to_json())
    street = json.loads(maps.make_deck([maps.place_layer()], view, street_map=True).to_json())
    assert [layer["id"] for layer in plain["layers"]] == ["land", "places"]
    assert [layer["id"] for layer in street["layers"]] == ["places"]


def _on_land(longitude, latitude):
    def inside(ring):
        crossings = 0
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > latitude) != (y2 > latitude):
                crossings += longitude < x1 + (latitude - y1) * (x2 - x1) / (y2 - y1)
        return crossings % 2 == 1
    return any(inside(shape[0]) and not any(map(inside, shape[1:]))
               for shape in json.loads(maps.COAST.read_text()))


@pytest.mark.parametrize("place, longitude, latitude, land", [
    ("middle of the Bay", -122.33, 37.70, False), ("Golden Gate", -122.478, 37.815, False),
    ("open ocean", -122.58, 37.70, False), ("San Pablo Bay", -122.40, 38.06, False),
    ("San Francisco", -122.44, 37.76, True), ("Oakland hills", -122.20, 37.82, True),
    ("Angel Island", -122.43, 37.861, True)])
def test_the_coast_puts_land_and_water_in_the_right_places(place, longitude, latitude, land):
    assert _on_land(longitude, latitude) is land


def test_single_reports_are_dots_and_the_chosen_ship_is_drawn_apart():
    pieces = build_pieces(reports(("ship-0001", 0, 37.5), ("ship-0001", 1, 37.6),
                                  ("ship-0002", 0, 37.5)), 10)
    drawn = layers_of(maps.ship_layers(pieces, pieces[pieces["vessel_ref"] == "ship-0001"]))
    assert ["ship-0002" in d["tip"] for d in drawn["all-dots"]] == [True]
    assert ["ship-0001" in d["tip"] for d in drawn["chosen-lines"]] == [True]
    assert drawn["chosen-dots"] == []


def test_a_ship_lying_still_gets_a_dot_even_after_thinning():
    still = [("ship-0001", minute, 37.5 + minute % 2 / 10_000) for minute in range(300)]
    moving = [("ship-0002", minute, 37.5 + minute / 1000) for minute in range(9)]
    pieces = build_pieces(reports(*still, *moving), 10)
    pieces["path"] = pieces["path"].map(thin_path)
    drawn = layers_of(maps.ship_layers(pieces, pieces))
    for name in ("all-dots", "chosen-dots"):
        assert ["ship-0001" in d["tip"] for d in drawn[name]] == [True]


def test_the_chosen_event_is_drawn_apart_from_other_flags():
    drawn = layers_of(maps.flag_layers(flags(1, 2, 2), chosen_event=2))
    assert (len(drawn["flags-lines"]), len(drawn["event-lines"])) == (1, 2)
    assert drawn["event-lines"][0]["start"] == [-122.4, 37.5]  # longitude first
    assert drawn["event-label"][0]["text"] == "Event 2"
    assert drawn["event-label"][0]["point"][1] == 37.6  # above the northernmost ring


@pytest.mark.parametrize("north, east", [(0.8, 0.7), (0.1, 0.001), (0.001, 0.1)])
def test_view_fits_all_points(north, east):
    view = maps.view_of([37.4, 37.4 + north], [-122.6, -122.6 + east])
    pixels_per_degree = 512 / 360 * 2 ** view.zoom
    assert east * pixels_per_degree < maps.MAP_WIDTH
    assert north * pixels_per_degree / 0.79 < maps.MAP_HEIGHT * 1.01  # 0.79 is cos(38 degrees)


def test_view_of_one_point_is_not_infinitely_close():
    assert maps.view_of([37.4, 37.4], [-122.6, -122.6]).zoom == 13
