"""Tests for the settings file."""

from pathlib import Path

import pytest

from ais_integrity.settings import Area, SettingsError, load_area, load_longest_gap, load_speed_limit

GOOD = "area: {lat_min: 37.4, lat_max: 38.2, lon_min: -122.6, lon_max: -121.9}"


def write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    return path


def test_the_real_settings_file_holds_the_agreed_area():
    path = Path(__file__).parent.parent / "config.yaml"
    assert load_area(path) == Area(37.4, 38.2, -122.6, -121.9)


def test_edges_are_inside_and_just_past_them_is_outside(tmp_path):
    area = load_area(write(tmp_path, GOOD))
    assert area.contains(37.4, -122.6) and area.contains(38.2, -121.9)
    assert not area.contains(37.39999, -122.0)
    assert not area.contains(38.20001, -122.0)
    assert not area.contains(38.0, -122.60001)
    assert not area.contains(38.0, -121.89999)


@pytest.mark.parametrize("text", [
    "",
    "area: 5",
    "area: {lat_min: 37.4}",
    GOOD.replace("}", ", extra: 1}"),
    GOOD.replace("37.4", "north"),
    GOOD.replace("37.4", "true"),
    GOOD.replace("37.4", ".nan"),
    GOOD.replace("37.4", "39"),                                               # min above max
    "area: {lat_min: -122.6, lat_max: -121.9, lon_min: 37.4, lon_max: 38.2}",  # swapped
    "area: [unclosed",
])
def test_bad_settings_are_refused(tmp_path, text):
    with pytest.raises(SettingsError):
        load_area(write(tmp_path, text))


def test_the_real_settings_file_holds_the_agreed_limits():
    path = Path(__file__).parent.parent / "config.yaml"
    assert (load_longest_gap(path), load_speed_limit(path)) == (10, 50)


@pytest.mark.parametrize("value", ["", "0", "-5", "ten", "true", ".nan", ".inf"])
def test_bad_limits_are_refused(tmp_path, value):
    with pytest.raises(SettingsError, match="longest_gap_minutes"):
        load_longest_gap(write(tmp_path, f"longest_gap_minutes: {value}"))
    with pytest.raises(SettingsError, match="speed_limit_knots"):
        load_speed_limit(write(tmp_path, f"speed_limit_knots: {value}"))


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(SettingsError, match="cannot read"):
        load_area(tmp_path / "nope.yaml")
