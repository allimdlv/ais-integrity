"""Tests for the settings file."""

from datetime import date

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
    assert (settings.longest_gap_minutes, settings.speed_limit_knots) == (10, 45)
    assert settings.planting.jump_sizes_nm == (0.25, 0.5, 1, 2, 5, 10, 20)
    days = settings.test_days
    assert [days.role_of(date(2025, month, day)) for month, day in
            ((6, 11), (8, 13), (10, 15), (1, 1))] == ["build", "set_limit", "final_test", "other"]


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


@pytest.mark.parametrize("name, value", [
    ("seed", 1.5), ("seed", True), ("seed", -1), ("jumps_per_size", 0), ("jumps_per_size", "ten"),
    ("jump_sizes_nm", []), ("jump_sizes_nm", 5), ("jump_sizes_nm", [1, -2]),
    ("jump_sizes_nm", [1, 1]), ("moving_above_knots", 0)])
def test_bad_planting_settings_are_refused(tmp_path, name, value):
    planting = yaml.safe_load(CONFIG.read_text())["planting"]
    with pytest.raises(SettingsError, match=name):
        load_settings(changed(tmp_path, planting=planting | {name: value}))


@pytest.mark.parametrize("value", ["2025-13-45", None, 20251015, date(2025, 6, 11)])
def test_bad_or_repeated_test_days_are_refused(tmp_path, value):
    days = yaml.safe_load(CONFIG.read_text())["test_days"]
    with pytest.raises(SettingsError, match="test_days"):
        load_settings(changed(tmp_path, test_days=days | {"final_test": value}))


@pytest.mark.parametrize("value", ["yes please", 1, None])
def test_the_lock_must_be_exactly_true_or_false(tmp_path, value):
    with pytest.raises(SettingsError, match="limit_locked"):
        load_settings(changed(tmp_path, limit_locked=value))


@pytest.mark.parametrize("name, value", [("small_time_fault_s", 0), ("small_time_fault_s", "x"),
                                         ("high_from_times_limit", 0.5)])
def test_bad_confidence_rules_are_refused(tmp_path, name, value):
    rules = yaml.safe_load(CONFIG.read_text())["confidence"]
    with pytest.raises(SettingsError, match=name):
        load_settings(changed(tmp_path, confidence=rules | {name: value}))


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
