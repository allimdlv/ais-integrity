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


def five_hours_of_two_ships(folder: Path) -> Path:
    """Two ships with a report a minute: one sails, one lies still."""
    rows = []
    for minute in range(300):
        time = f"{minute // 60:02d}:{minute % 60:02d}:00"
        rows.append(noaa_row("999000001", time, round(37.5 + minute * 0.0015, 5)))
        rows.append(noaa_row("999000002", time, 37.8, speed="0.0"))
    return write_day(folder, *rows)


def as_final_day(day_file: Path) -> Path:
    """A made-up day, renamed and with its dates changed to those of the final test day."""
    text = zstandard.ZstdDecompressor().decompressobj().decompress(day_file.read_bytes())
    path = day_file.with_name("ais-2025-10-15.csv.zst")
    path.write_bytes(zstandard.ZstdCompressor().compress(
        text.replace(b"2025-06-11", b"2025-10-15")))
    return path
