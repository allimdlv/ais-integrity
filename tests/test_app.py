"""Tests for the whole app, run without a browser. Every ship is made up."""

import pytest
from streamlit.testing.v1 import AppTest

from helpers import CONFIG, day_with_one_moved_point, noaa_row, write_day

from ais_integrity.simulate import SCENARIOS


@pytest.fixture
def run_app(tmp_path):
    def run(path):
        """Open the position anomalies page for one day."""
        script = f"""
from pathlib import Path
from ais_integrity.app import anomalies
from ais_integrity.app.main import day_page
from ais_integrity.settings import load_settings
day_page(Path({str(path)!r}), load_settings(Path({str(CONFIG)!r})), Path({str(tmp_path / 'data')!r}),
         lambda source, day: anomalies.page(day))
"""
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


def open_app(path=None, config=CONFIG):
    app = AppTest.from_string(f"""
from pathlib import Path
from ais_integrity.app.main import show
show({f"Path({str(path)!r})" if path else None}, Path({str(config)!r}))
""", default_timeout=60).run()
    assert not app.exception
    return app


def test_bad_settings_are_explained(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("speed_limit_knots: fast")
    assert "is missing" in open_app(config=config).error[0].value


def test_the_app_opens_on_home_and_offers_every_simulation():
    app = open_app()
    assert app.title[0].value == "Can one rule spot the wrong ship reports?"
    assert {f"open-{key}" for key in SCENARIOS} <= {button.key for button in app.button}
    assert "ais-app data/noaa/" in app.code[0].value


def test_opening_the_app_does_not_load_the_day(tmp_path):
    # A missing file is only noticed, and explained, on the pages that need it.
    app = open_app(tmp_path / "ais-2025-06-11.csv.zst")
    assert not app.error and not app.code


def test_choosing_a_simulation_remembers_it_and_starts_it():
    app = open_app()
    app.button(key="open-drift").click().run()
    assert not app.exception
    assert app.session_state["simulation"]["scenario"] == "drift"


def test_the_rules_page_explains_the_limit_and_its_marks():
    app = AppTest.from_string(f"""
from pathlib import Path
from ais_integrity.app import rules
from ais_integrity.settings import load_settings
rules.page(load_settings(Path({str(CONFIG)!r})), lambda key: None)
""", default_timeout=60).run()
    assert not app.exception
    text = " ".join(m.value for m in app.markdown)
    assert "more than 45 knots" in text and "not locked yet" in text
    assert "nothing here has tested them" in text
