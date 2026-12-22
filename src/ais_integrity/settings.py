"""Read and check the settings file (config.yaml)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml


class SettingsError(ValueError):
    """The settings file is missing something or holds a value that can't be right."""


@dataclass(frozen=True)
class Area:
    """A rectangle in decimal degrees. Reports exactly on an edge are inside."""

    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    def __post_init__(self):
        for name in ("lat_min", "lat_max", "lon_min", "lon_max"):
            value = getattr(self, name)
            # bool counts as a number in Python, so reject it by name.
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise SettingsError(f"area: {name} must be a number, got {value!r}")
            if not math.isfinite(value):
                raise SettingsError(f"area: {name} must be a finite number")
        # Range checks also catch most swapped latitude and longitude values.
        if not -90 <= self.lat_min < self.lat_max <= 90:
            raise SettingsError("area: need -90 <= lat_min < lat_max <= 90")
        if not -180 <= self.lon_min < self.lon_max <= 180:
            raise SettingsError("area: need -180 <= lon_min < lon_max <= 180")

    def contains(self, latitude: float, longitude: float) -> bool:
        return (self.lat_min <= latitude <= self.lat_max
                and self.lon_min <= longitude <= self.lon_max)


def _read(path: Path) -> dict:
    try:
        # safe_load only builds plain values. yaml.load could run code from the file.
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise SettingsError(f"cannot read {path}: {e.strerror}") from e
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise SettingsError(f"{path} is not valid YAML") from e
    if not isinstance(data, dict):
        raise SettingsError(f"{path} has no settings in it")
    return data


def load_area(path: Path) -> Area:
    """Read the test area from the settings file."""
    values = _read(path).get("area")
    if not isinstance(values, dict):
        raise SettingsError(f"{path} has no 'area' section")
    expected = {"lat_min", "lat_max", "lon_min", "lon_max"}
    if set(values) != expected:
        raise SettingsError(f"area needs exactly these settings: {', '.join(sorted(expected))}")
    return Area(**values)


def _positive_number(path: Path, name: str) -> float:
    value = _read(path).get(name)
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value <= 0):
        raise SettingsError(f"{name} must be a number above 0")
    return float(value)


def load_longest_gap(path: Path) -> float:
    """Read the longest time between two reports that still count as consecutive, in minutes."""
    return _positive_number(path, "longest_gap_minutes")


def load_speed_limit(path: Path) -> float:
    """Read the speed limit, in knots."""
    return _positive_number(path, "speed_limit_knots")
