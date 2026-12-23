"""Tests for the settings file."""

import pytest
import yaml

from helpers import CONFIG

from ais_integrity.settings import Area, SettingsError, load_settings


def write(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    return path


def changed(tmp_path, **changes):
    """The real settings file with some values replaced."""
    return write(tmp_path, yaml.safe_dump(yaml.safe_load(CONFIG.read_text()) | changes))


def changed_area(tmp_path, **changes):
    area = yaml.safe_load(CONFIG.read_text())["area"]
    return changed(tmp_path, area=area | changes)


def test_the_real_settings_file_holds_the_agreed_values():
    settings = load_settings(CONFIG)
    assert settings.area == Area(37.4, 38.2, -122.6, -121.9)
    assert (settings.longest_gap_minutes, settings.speed_limit_knots) == (10, 50)


def test_edges_are_inside_and_just_past_them_is_outside():
    area = load_settings(CONFIG).area
    assert area.contains(37.4, -122.6) and area.contains(38.2, -121.9)
    assert not area.contains(37.39999, -122.0)
    assert not area.contains(38.20001, -122.0)
    assert not area.contains(38.0, -122.60001)
    assert not area.contains(38.0, -121.89999)


@pytest.mark.parametrize("value", ["north", True, None, float("nan"), float("inf"), 39, -91])
def test_bad_area_values_are_refused(tmp_path, value):
    with pytest.raises(SettingsError, match="area"):
        load_settings(changed_area(tmp_path, lat_min=value))


def test_swapped_latitude_and_longitude_are_refused(tmp_path):
    with pytest.raises(SettingsError, match="lat_min"):
        load_settings(changed_area(tmp_path, lat_min=-122.6, lat_max=-121.9, lon_min=37.4,
                                   lon_max=38.2))


@pytest.mark.parametrize("name", ["longest_gap_minutes", "speed_limit_knots"])
@pytest.mark.parametrize("value", [None, 0, -5, "ten", True, float("nan"), float("inf")])
def test_bad_limits_are_refused(tmp_path, name, value):
    with pytest.raises(SettingsError, match=name):
        load_settings(changed(tmp_path, **{name: value}))


def test_an_unknown_setting_is_refused_by_name(tmp_path):
    # A typing mistake must not be ignored while the old value stays in force.
    with pytest.raises(SettingsError, match="unknown settings: speed_limit_knot"):
        load_settings(changed(tmp_path, speed_limit_knot=60))


@pytest.mark.parametrize("text", ["", "area: 5", "- a list", "area: [unclosed", "just words"])
def test_files_that_are_not_settings_are_refused(tmp_path, text):
    with pytest.raises(SettingsError):
        load_settings(write(tmp_path, text))


def test_missing_file_is_refused(tmp_path):
    with pytest.raises(SettingsError, match="cannot read"):
        load_settings(tmp_path / "nope.yaml")
