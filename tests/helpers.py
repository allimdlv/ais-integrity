"""Shared made-up data for the tests. No ship here is real."""

from __future__ import annotations

from pathlib import Path

import zstandard

CONFIG = Path(__file__).parent.parent / "config.yaml"
HEADER = "mmsi,base_date_time,longitude,latitude,sog,cog,vessel_type,vessel_name"


def noaa_row(ship: str, time: str, latitude: float, longitude: float = -122.4,
             speed: str = "10.0") -> str:
    return f"{ship},2025-06-11 {time},{longitude},{latitude},{speed},90,60,TEST SHIP"


def write_day(folder: Path, *rows: str, day: str = "2025-06-11") -> Path:
    path = folder / f"ais-{day}.csv.zst"
    text = "\n".join([HEADER, *rows]) + "\n"
    path.write_bytes(zstandard.ZstdCompressor().compress(text.encode()))
    return path


def day_with_one_moved_point(folder: Path) -> Path:
    """One ship moves slowly north, but its third report is about 6 nautical miles away."""
    return write_day(folder,
                     noaa_row("999000001", "00:00:00", 37.80),
                     noaa_row("999000001", "00:01:00", 37.801),
                     noaa_row("999000001", "00:02:00", 37.90),
                     noaa_row("999000001", "00:03:00", 37.803),
                     noaa_row("999000001", "00:04:00", 37.804),
                     noaa_row("999000002", "00:00:30", 37.70),
                     noaa_row("999000002", "00:01:30", 37.70))
