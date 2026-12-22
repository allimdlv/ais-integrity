"""Tests for the tracks and the map screen. Every ship is made up."""

import json

import pandas as pd
import pytest
import zstandard
from streamlit.testing.v1 import AppTest

from ais_integrity.app.map import build_deck
from ais_integrity.app.tracks import build_pieces, summarize_ships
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


# --- Map -------------------------------------------------------------------------------------

def test_background_map_is_off_unless_asked_for():
    pieces = build_pieces(reports(("ship-0001", 0, 37.5)), 10)
    off = json.loads(build_deck(pieces, BAY).to_json())
    # A missing or empty style is not enough: Streamlit then loads an online map by itself.
    assert off["mapStyle"].startswith("data:")
    assert "http" not in json.dumps(off)
    assert "cartocdn" in build_deck(pieces, BAY, street_map=True).to_json()


def test_single_reports_are_dots_and_the_chosen_ship_is_drawn_apart():
    pieces = build_pieces(reports(("ship-0001", 0, 37.5), ("ship-0001", 1, 37.6),
                                  ("ship-0002", 0, 37.5)), 10)
    layers = {layer["id"]: layer["data"]
              for layer in json.loads(build_deck(pieces, BAY, "ship-0001").to_json())["layers"]}
    assert [d["vessel_ref"] for d in layers["all-dots"]] == ["ship-0002"]
    assert [d["vessel_ref"] for d in layers["chosen-lines"]] == ["ship-0001"]
    assert layers["all-lines"] == layers["chosen-dots"] == []


# --- Whole screen ----------------------------------------------------------------------------

@pytest.fixture
def run_screen(tmp_path):
    def run(*lines):
        header = "mmsi,base_date_time,longitude,latitude,sog,cog,vessel_type,vessel_name"
        day = tmp_path / "ais-2025-06-11.csv.zst"
        text = "\n".join([header, *lines]) + "\n"
        day.write_bytes(zstandard.ZstdCompressor().compress(text.encode()))
        config = tmp_path / "config.yaml"
        config.write_text("area: {lat_min: 37.4, lat_max: 38.2, lon_min: -122.6, "
                          "lon_max: -121.9}\nlongest_gap_minutes: 10\n"
                          "speed_limit_knots: 50\n")
        script = ("from pathlib import Path\nfrom ais_integrity.app.map import show\n"
                  f"show(Path({str(day)!r}), Path({str(config)!r}), "
                  f"Path({str(tmp_path / 'refs.csv')!r}))")
        screen = AppTest.from_string(script, default_timeout=30).run()
        assert not screen.exception
        return screen
    return run


def test_screen_shows_the_counts_and_no_real_ids(run_screen):
    screen = run_screen("999000001,2025-06-11 00:00:00,-122.4,37.8,1,2,60,TEST SHIP",
                        "999000001,2025-06-11 00:01:00,-122.4,37.81,1,2,60,TEST SHIP")
    assert "2 reports · 1 ships" in screen.caption[0].value
    everything = str(screen.main) + "".join(
        str(element.proto) for element in screen.main if hasattr(element, "proto"))
    assert "ship-" in everything
    assert "999000001" not in everything and "TEST SHIP" not in everything


def test_screen_shows_what_cleaning_removed(run_screen):
    screen = run_screen("999000001,2025-06-11 00:00:00,-122.4,37.8,1,2,60,A",
                        ",2025-06-11 00:00:00,-122.4,37.8,1,2,60,A")
    assert "1 reports" in screen.caption[0].value
    assert screen.expander[0].label == "Data cleaning: 1 of 2 reports removed"
    counts = screen.expander[0].dataframe[0].value
    assert dict(zip(counts["Check"], counts["Reports"]))["No ship ID"] == 1


def test_screen_explains_an_empty_area(run_screen):
    screen = run_screen("999000001,2025-06-11 00:00:00,-80.0,25.0,1,2,60,A")
    assert "no usable reports in this area" in screen.warning[0].value


def test_screen_explains_a_missing_file():
    screen = AppTest.from_string(
        "from pathlib import Path\nfrom ais_integrity.app.map import show\n"
        "show(Path('nope.csv.zst'))", default_timeout=30).run()
    assert "cannot read" in screen.error[0].value
