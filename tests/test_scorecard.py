"""Tests for the scorecard page, run without a browser. Every ship is made up."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
import yaml
from streamlit.testing.v1 import AppTest

from helpers import CONFIG, as_final_day, five_hours_of_two_ships, noaa_row, write_day

from ais_integrity.app import scorecard
from ais_integrity.app.data import Source, load_day
from ais_integrity.score.command import main as ais_score
from ais_integrity.score.hand_check import build_sheet, sheet_path
from ais_integrity.settings import load_settings


@pytest.fixture
def config(tmp_path):
    def write(per_size=5, **changes):
        settings = yaml.safe_load(CONFIG.read_text()) | changes
        settings["planting"]["jumps_per_size"] = per_size
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(settings))
        return path
    return write


@pytest.fixture
def open_page(tmp_path):
    def run(path, config):
        app = AppTest.from_string(f"""
            from pathlib import Path
            from ais_integrity.app import scorecard
            from ais_integrity.app.data import Source, load_day
            from ais_integrity.settings import load_settings
            source = Source({str(path)!r}, 0.0, {str(tmp_path / 'data')!r},
                            load_settings(Path({str(config)!r})))
            scorecard.page(source, load_day(source))
        """.replace("\n            ", "\n"), default_timeout=60).run()
        assert not app.exception
        return app
    return run


def metrics(app):
    return {m.label: m.value for m in app.metric}


def test_caught_and_missed_get_equal_room_and_add_up(open_page, config, tmp_path):
    app = open_page(five_hours_of_two_ships(tmp_path), config())
    shown = metrics(app)
    assert int(shown["Planted jumps caught"]) + int(shown["Planted jumps missed"]) == 7 * 2 * 5
    table = app.dataframe[0].value
    assert table.filter(like="caught").to_numpy().sum() == int(shown["Planted jumps caught"])
    assert table.filter(like="missed").to_numpy().sum() == int(shown["Planted jumps missed"])


def test_a_practice_day_is_never_presented_as_the_test_result(open_page, config, tmp_path):
    app = open_page(five_hours_of_two_ships(tmp_path), config())
    assert "not the test result" in app.info[0].value and "not locked yet" in app.info[0].value


def test_missed_jumps_come_first_and_caught_ones_are_one_click_away(open_page, config, tmp_path):
    app = open_page(five_hours_of_two_ships(tmp_path), config())
    assert "Missed" in [s.value for s in app.subheader]
    # A row far down the missed list may not exist in the caught list.
    missed_rows = len(app.dataframe[1].value)
    app.session_state["plant"] = {"selection": {"rows": [missed_rows - 1], "columns": [],
                                                "cells": []}}
    app.button_group(key="plant-show").set_value("Caught").run()
    assert not app.exception
    assert "Caught" in [s.value for s in app.subheader]
    assert "999000" not in "".join(str(e.proto) for e in app.main if hasattr(e, "proto"))


@pytest.mark.parametrize("caught, missed, shown", [
    (999, 1, "99% caught"), (1, 999, "0% caught"), (10, 0, "100% caught"), (1, 1, "50% missed")])
def test_the_share_bar_never_rounds_a_miss_away(caught, missed, shown):
    assert shown in scorecard.share_bar(caught, missed)


def test_too_little_data_is_explained(open_page, config, tmp_path):
    app = open_page(five_hours_of_two_ships(tmp_path), config(per_size=1000))
    assert "too few reports" in app.warning[0].value and not app.metric


def test_a_sheet_for_other_flags_is_not_counted(open_page, config, tmp_path):
    sheet = sheet_path(tmp_path / "data", "2025-06-11")
    sheet.parent.mkdir(parents=True)
    sheet.write_text(build_sheet([], 1) + "1,r1-000001,,,,,,,,,1; 2,wrong,\n")
    app = open_page(five_hours_of_two_ships(tmp_path), config())
    assert "does not match" in app.warning[0].value


def test_the_final_result_shows_only_if_it_is_the_one_that_was_saved(open_page, config, tmp_path):
    final = as_final_day(five_hours_of_two_ships(tmp_path))
    app = open_page(final, config(limit_locked=True))
    assert "has not been run" in app.warning[0].value and not app.metric

    ais_score([str(final), "--config", str(config(limit_locked=True)),
               "--data", str(tmp_path / "data")])
    app = open_page(final, config(limit_locked=True))
    assert "Final test" in app.info[0].value

    app = open_page(final, config(limit_locked=True, speed_limit_knots=30))
    assert "already run" in app.warning[0].value and not app.metric


def test_the_pairs_shown_reach_as_far_as_the_rule_does(tmp_path):
    settings = replace(load_settings(CONFIG), longest_gap_minutes=30)
    path = write_day(tmp_path, *(noaa_row("999000001", f"00:{minute}:00", 37.8)
                                 for minute in ("00", "20", "40")))
    day = load_day(Source(str(path), 0.0, str(tmp_path / "data"), settings))
    middle = day.reports.iloc[1]
    plant = SimpleNamespace(vessel_ref=middle.vessel_ref, time_utc=middle.time_utc,
                            source_row=middle.source_row, latitude_planted=37.9,
                            longitude_planted=-122.4)
    assert len(day.pairs_after_planting(plant)) == 2
