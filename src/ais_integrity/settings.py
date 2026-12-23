"""Read and check the settings file (config.yaml).

Every limit lives in that file. A wrong setting stops the program with a clear message, because a
quiet mistake here would change every result.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import yaml


class SettingsError(ValueError):
    """The settings file is missing something or holds a value that can't be right."""


def _number(value: object, name: str) -> float:
    # bool counts as a number in Python, so reject it by name.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SettingsError(f"{name} must be a number, got {value!r}")
    if not math.isfinite(value):
        raise SettingsError(f"{name} must be a finite number")
    return float(value)


def _above_zero(value: object, name: str) -> float:
    number = _number(value, name)
    if number <= 0:
        raise SettingsError(f"{name} must be a number above 0")
    return number


@dataclass(frozen=True)
class Area:
    """A rectangle in decimal degrees. Reports exactly on an edge are inside."""

    lat_min: float
    lat_max: float
    lon_min: float
    lon_max: float

    def __post_init__(self):
        for name in ("lat_min", "lat_max", "lon_min", "lon_max"):
            _number(getattr(self, name), f"area: {name}")
        # Range checks also catch most swapped latitude and longitude values.
        if not -90 <= self.lat_min < self.lat_max <= 90:
            raise SettingsError("area: need -90 <= lat_min < lat_max <= 90")
        if not -180 <= self.lon_min < self.lon_max <= 180:
            raise SettingsError("area: need -180 <= lon_min < lon_max <= 180")

    def contains(self, latitude: float, longitude: float) -> bool:
        return (self.lat_min <= latitude <= self.lat_max
                and self.lon_min <= longitude <= self.lon_max)


@dataclass(frozen=True)
class Settings:
    area: Area
    longest_gap_minutes: float
    speed_limit_knots: float


def _section(data: object, name: str, expected: set[str]) -> dict:
    """Check that a section holds exactly the expected settings.

    An unknown name is refused, not ignored: it is usually a typing mistake, and ignoring it would
    leave the old value in force without anyone noticing.
    """
    if not isinstance(data, dict):
        raise SettingsError(f"{name} has no settings in it")
    missing, unknown = expected - set(data), set(data) - expected
    if missing:
        raise SettingsError(f"{name} is missing: {', '.join(sorted(missing))}")
    if unknown:
        raise SettingsError(f"{name} has unknown settings: {', '.join(sorted(map(str, unknown)))}")
    return data


def load_settings(path: Path) -> Settings:
    try:
        # safe_load only builds plain values. yaml.load could run code from the file.
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise SettingsError(f"cannot read {path}: {e.strerror}") from e
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise SettingsError(f"{path} is not valid YAML") from e

    data = _section(raw, str(path), {"area", "longest_gap_minutes", "speed_limit_knots"})
    return Settings(
        area=Area(**_section(data["area"], "area", {"lat_min", "lat_max", "lon_min", "lon_max"})),
        longest_gap_minutes=_above_zero(data["longest_gap_minutes"], "longest_gap_minutes"),
        speed_limit_knots=_above_zero(data["speed_limit_knots"], "speed_limit_knots"),
    )
