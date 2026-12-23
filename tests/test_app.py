"""Tests for the whole app, run without a browser. Every ship is made up."""

import pytest
from streamlit.testing.v1 import AppTest

from helpers import CONFIG, day_with_one_moved_point, noaa_row, write_day


@pytest.fixture
def run_app(tmp_path):
    def run(path, config=CONFIG):
        script = ("from pathlib import Path\nfrom ais_integrity.app.main import show\n"
                  f"show(Path({str(path)!r}), Path({str(config)!r}), "
                  f"Path({str(tmp_path / 'refs.csv')!r}))")
        app = AppTest.from_string(script, default_timeout=60).run()
        assert not app.exception
        return app
    return run


def metrics(app):
    return {m.label: m.value for m in app.metric}


def everything(app):
    return "".join(str(e.proto) for e in app.main if hasattr(e, "proto"))


def test_first_page_shows_the_counts_and_the_first_event(run_app, tmp_path):
    app = run_app(day_with_one_moved_point(tmp_path))
    assert app.title[0].value == "Position anomalies"
    assert metrics(app) == {"Events to review": "1", "Flags": "2", "Ships with a flag": "1",
                            "Pairs judged": "5"}
    assert app.subheader[0].value == "Why event 1 was flagged"
    assert len(app.dataframe[0].value) == 2  # the evidence: one row per flag


def test_no_real_id_or_name_reaches_the_screen(run_app, tmp_path):
    text = everything(run_app(day_with_one_moved_point(tmp_path)))
    assert "ship-" in text
    assert "999000001" not in text and "TEST SHIP" not in text


def test_next_and_previous_stop_at_the_ends(run_app, tmp_path):
    rows = [noaa_row(f"99900000{ship}", f"0{ship}:0{minute}:00", latitude)
            for ship in (1, 2) for minute, latitude in enumerate((37.5, 37.6))]
    app = run_app(write_day(tmp_path, *rows))
    previous, following = app.button
    assert (previous.disabled, following.disabled) == (True, False)
    app = following.click().run()
    assert app.subheader[0].value == "Why event 2 was flagged"
    previous, following = app.button
    assert (previous.disabled, following.disabled) == (False, True)


def test_a_day_without_flags_says_what_that_means(run_app, tmp_path):
    app = run_app(write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5),
                            noaa_row("999000001", "00:01:00", 37.5)))
    assert "does not mean that every report is right" in app.info[0].value


def test_cleaning_counts_are_shown(run_app, tmp_path):
    app = run_app(write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5),
                            noaa_row("", "00:01:00", 37.5)))
    assert app.expander[0].label == "Data cleaning: 1 of 2 reports removed"
    counts = app.expander[0].dataframe[0].value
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
