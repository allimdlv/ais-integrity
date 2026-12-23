"""Read and check the settings file (config.yaml).

Every limit lives in that file. A wrong setting stops the program with a clear message, because a
quiet mistake here would change every result.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

MAX_SETTINGS_BYTES = 64 * 1024


class SettingsError(ValueError):
    """The settings file is missing something or holds a value that can't be right."""


def _number(value: object, name: str) -> float:
    # bool counts as a number in Python, so reject it by name.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SettingsError(f"{name} must be a number")
    try:
        number = float(value)
    except OverflowError:  # a whole number with hundreds of digits
        number = math.inf
    if not math.isfinite(number):
        raise SettingsError(f"{name} must be a finite number")
    return number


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
class Planting:
    """How the fake jumps are planted. The same values always give the same fakes."""

    seed: int
    jump_sizes_nm: tuple[float, ...]
    jumps_per_size: int  # for moving ships, and as many again for still ones
    moving_above_knots: float


@dataclass(frozen=True)
class Confidence:
    """The rules behind the low, medium and high labels on alerts."""

    high_from_times_limit: float
    small_time_fault_s: float


@dataclass(frozen=True)
class TestDays:
    __test__ = False  # the name starts with "Test", so tell pytest that this isn't one

    build: date
    set_limit: date
    final_test: date

    def role_of(self, day: date | None) -> str:
        return {self.build: "build", self.set_limit: "set_limit",
                self.final_test: "final_test"}.get(day, "other")


@dataclass(frozen=True)
class Settings:
    area: Area
    longest_gap_minutes: float
    speed_limit_knots: float
    limit_locked: bool
    test_days: TestDays
    planting: Planting
    confidence: Confidence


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


def _whole(value: object, name: str, lowest: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < lowest:
        raise SettingsError(f"{name} must be a whole number, {lowest} or more")
    return value


def _planting(data: object) -> Planting:
    data = _section(data, "planting",
                    {"seed", "jump_sizes_nm", "jumps_per_size", "moving_above_knots"})
    sizes = data["jump_sizes_nm"]
    if not isinstance(sizes, list) or not sizes:
        raise SettingsError("planting: jump_sizes_nm must be a list of numbers")
    sizes = tuple(_above_zero(size, "planting: jump_sizes_nm") for size in sizes)
    if len(set(sizes)) != len(sizes):
        raise SettingsError("planting: jump_sizes_nm lists a size twice")
    return Planting(
        seed=_whole(data["seed"], "planting: seed", 0), jump_sizes_nm=sizes,
        jumps_per_size=_whole(data["jumps_per_size"], "planting: jumps_per_size", 1),
        moving_above_knots=_above_zero(data["moving_above_knots"], "planting: moving_above_knots"))


def _confidence(data: object) -> Confidence:
    data = _section(data, "confidence", {"high_from_times_limit", "small_time_fault_s"})
    values = {name: _above_zero(value, f"confidence: {name}") for name, value in data.items()}
    if values["high_from_times_limit"] < 1:
        raise SettingsError("confidence: high_from_times_limit must be 1 or more")
    return Confidence(**values)


def _test_days(data: object) -> TestDays:
    data = _section(data, "test_days", {"build", "set_limit", "final_test"})
    # type(), because a date with a time also counts as a date in Python.
    if not all(type(day) is date for day in data.values()):
        raise SettingsError("test_days must be dates, such as 2025-06-11")
    if len(set(data.values())) != 3:
        raise SettingsError("test_days must be three different days")
    return TestDays(**data)


def load_settings(path: Path) -> Settings:
    try:
        # safe_load only builds plain values. yaml.load could run code from the file.
        with open(path, "rb") as f:
            text = f.read(MAX_SETTINGS_BYTES + 1)
        if len(text) > MAX_SETTINGS_BYTES:
            raise SettingsError(f"{path} is too large to be a settings file")
        raw = yaml.safe_load(text.decode("utf-8"))
    except OSError as e:
        raise SettingsError(f"cannot read {path}: {e.strerror}") from e
    except (yaml.YAMLError, UnicodeDecodeError, RecursionError, ValueError) as e:
        if isinstance(e, SettingsError):
            raise
        raise SettingsError(f"{path} is not valid YAML") from e

    data = _section(raw, str(path), {
        "area", "longest_gap_minutes", "speed_limit_knots", "limit_locked", "test_days",
        "planting", "confidence"})
    if not isinstance(data["limit_locked"], bool):
        raise SettingsError("limit_locked must be true or false")
    return Settings(
        area=Area(**_section(data["area"], "area", {"lat_min", "lat_max", "lon_min", "lon_max"})),
        longest_gap_minutes=_above_zero(data["longest_gap_minutes"], "longest_gap_minutes"),
        speed_limit_knots=_above_zero(data["speed_limit_knots"], "speed_limit_knots"),
        limit_locked=data["limit_locked"], test_days=_test_days(data["test_days"]),
        planting=_planting(data["planting"]), confidence=_confidence(data["confidence"]),
    )
