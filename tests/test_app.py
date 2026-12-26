"""Tests for the whole app, run without a browser. Every ship is made up."""

import pytest
from streamlit.testing.v1 import AppTest

from helpers import CONFIG, day_with_one_moved_point, noaa_row, write_day


@pytest.fixture
def run_app(tmp_path):
    def run(path, config=CONFIG):
        script = ("from pathlib import Path\nfrom ais_integrity.app.main import show\n"
                  f"show(Path({str(path)!r}), Path({str(config)!r}), "
                  f"Path({str(tmp_path / 'data')!r}))")
        app = AppTest.from_string(script, default_timeout=60).run()
        assert not app.exception
        return app
    return run


def everything(app):
    return "".join(str(e.proto) for e in app.main if hasattr(e, "proto"))


def test_first_page_shows_the_counts_and_the_first_event(run_app, tmp_path):
    app = run_app(day_with_one_moved_point(tmp_path))
    assert app.title[0].value == "Position anomalies"
    assert "**1 event to review**, from 2 flags on 1 of 2 ships." in [m.value for m in app.markdown]
    assert "5 pairs of reports judged" in app.expander[0].label
    events, evidence = app.dataframe[0].value, app.dataframe[1].value
    assert list(events["Event"]) == [1]
    assert app.subheader[0].value == f"Event 1 needed {events['Knots'][0]:g} knots"
    assert len(evidence) == 2  # one row per flag


def test_no_real_id_or_name_reaches_the_screen(run_app, tmp_path):
    text = everything(run_app(day_with_one_moved_point(tmp_path)))
    assert "ship-" in text
    assert "999000001" not in text and "TEST SHIP" not in text


def pick(app, key, row):
    app.session_state[key] = {"selection": {"rows": [row], "columns": [], "cells": []}}
    app = app.run()
    assert not app.exception
    return app


def test_events_are_listed_fastest_first_and_choosing_one_shows_it(run_app, tmp_path):
    # Event 2 moves twice as far as event 1 in the same minute.
    rows = [noaa_row(f"99900000{ship}", f"0{ship}:0{minute}:00", latitude)
            for ship in (1, 2) for minute, latitude in enumerate((37.5, 37.5 + ship / 10))]
    app = run_app(write_day(tmp_path, *rows))
    assert list(app.dataframe[0].value["Event"]) == [2, 1]
    assert app.subheader[0].value.startswith("Event 2 needed")
    app = pick(app, "event", 1)
    assert app.subheader[0].value.startswith("Event 1 needed")
    assert app.subheader[1].value.startswith("Evidence for event 1,")


def test_a_choice_that_no_longer_exists_falls_back_to_the_first_row(run_app, tmp_path):
    app = pick(run_app(day_with_one_moved_point(tmp_path)), "event", 40)
    assert app.subheader[0].value.startswith("Event 1 needed")


def test_a_day_without_flags_says_what_that_means(run_app, tmp_path):
    app = run_app(write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5),
                            noaa_row("999000001", "00:01:00", 37.5)))
    assert "does not mean that every report is right" in app.info[0].value


def test_cleaning_counts_are_shown(run_app, tmp_path):
    app = run_app(write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5),
                            noaa_row("", "00:01:00", 37.5)))
    cleaning = app.expander[-1]
    assert cleaning.label == "Data cleaning: 1 of 2 reports removed"
    counts = cleaning.dataframe[0].value
    assert dict(zip(counts["Check"], counts["Reports"]))["No ship ID"] == 1


def test_an_empty_area_is_explained(run_app, tmp_path):
    app = run_app(write_day(tmp_path, noaa_row("999000001", "00:00:00", 25.0, -80.0)))
    assert "no usable reports in this area" in app.warning[0].value


def test_a_missing_file_is_explained(run_app, tmp_path):
    assert "cannot read" in run_app(tmp_path / "ais-2025-06-11.csv.zst").error[0].value


def test_bad_settings_are_explained(run_app, tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("speed_limit_knots: fast")
    app = run_app(day_with_one_moved_point(tmp_path), config=config)
    assert "is missing" in app.error[0].value


def test_a_ship_is_highlighted_only_after_choosing_one(tmp_path):
    app = AppTest.from_string(f"""
from pathlib import Path
from ais_integrity.app import ship_tracks
from ais_integrity.app.data import Source, load_day
from ais_integrity.settings import load_settings
source = Source({str(day_with_one_moved_point(tmp_path))!r}, 0.0, {str(tmp_path / 'data')!r},
                load_settings(Path({str(CONFIG)!r})))
ship_tracks.page(load_day(source))
""", default_timeout=60).run()
    assert not app.exception
    assert "Choose a ship to highlight its track." in [m.value for m in app.markdown]
    app = pick(app, "ship", 0)
    assert any("sent 5 reports" in m.value for m in app.markdown)
