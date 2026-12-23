"""
Load one NOAA Marine Cadastre 2025 daily file and keep only the test area.

Usage:
    ais-load-noaa data/noaa/ais-2025-06-11.csv.zst

Prints counts only, never ship names or IDs.

This step only decides whether a line can be read and whether it is inside the area. Judging
whether a readable value is *plausible* is the cleaning step's job, not this one's.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

import pandas as pd
import zstandard

from ais_integrity.loaders import COMMON_COLUMNS, LoadError
from ais_integrity.settings import Area, Settings, SettingsError, load_settings

SOURCE_NAME = "noaa-marine-cadastre"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
FILE_NAME = re.compile(r"ais-(\d{4}-\d{2}-\d{2})\.csv\.zst", re.ASCII)
# The AIS standard uses this value to say "speed not available". Read as a speed, it would make a
# ship look faster than any real one.
SPEED_NOT_AVAILABLE = 102.3
SHIP_ID = re.compile(r"\d{9}", re.ASCII)
# Limits against files made to use up all memory. Real daily files are well under each of them.
# Compressed data can grow 30,000 times, so it is unpacked in small steps.
CHUNK_BYTES = 4 * 1024
MAX_UNPACKED_BYTES = 4 * 1024**3   # real files: about 0.9 GB
MAX_WINDOW_BYTES = 128 * 1024**2   # memory the .zst format may ask for
MAX_KEPT_REPORTS = 2_000_000       # real days in the Bay: about 160,000
MAX_LINE_BYTES = 64 * 1024  # real lines are about 100 bytes

# Columns are looked up by name, never by position: NOAA renamed and reordered them for 2025,
# and longitude now comes before latitude.
REQUIRED_COLUMNS = ["mmsi", "base_date_time", "longitude", "latitude", "sog", "cog",
                    "vessel_type"]


@dataclass
class LoadReport:
    """Where every line went. The four line counts always add up to rows_read."""

    source_file: str
    sha256: str
    rows_read: int = 0          # lines after the header
    malformed: int = 0          # wrong number of columns or broken quoting
    unusable_position: int = 0  # latitude or longitude missing, not a number, or off the globe
    outside_area: int = 0
    kept: int = 0
    # Counted among kept lines. The value is stored as missing and the line stays.
    unreadable_values: int = 0


def _decompress(path: Path) -> Iterator[bytes]:
    """Yield the decompressed file in pieces, so the whole file never sits in memory.

    Raises LoadError if the file is damaged or stops early. An interrupted download would
    otherwise look like a quiet day with fewer ships.
    """
    with open(path, "rb") as f:
        unpacker = zstandard.ZstdDecompressor(max_window_size=MAX_WINDOW_BYTES)
        frame = unpacker.decompressobj()
        finished = False
        size = 0
        while data := f.read(CHUNK_BYTES):
            while data:
                if finished:  # another compressed frame follows the last one
                    frame = unpacker.decompressobj()
                try:
                    piece = frame.decompress(data)
                except zstandard.ZstdError as e:
                    raise LoadError(f"{path.name} is damaged or not a .zst file") from e
                size += len(piece)
                if size > MAX_UNPACKED_BYTES:
                    raise LoadError(f"{path.name} unpacks to far more data than a NOAA daily file")
                yield piece
                finished = frame.eof
                data = frame.unused_data if finished else b""
        if not finished:
            raise LoadError(f"{path.name} is incomplete. Download it again.")


def _lines(path: Path) -> Iterator[str]:
    pending = b""
    for piece in _decompress(path):
        *complete, pending = (pending + piece).split(b"\n")
        if len(pending) > MAX_LINE_BYTES:
            raise LoadError(f"{path.name} has an impossibly long line. Is it a CSV file?")
        for line in complete:
            yield line.decode("utf-8", errors="replace").rstrip("\r")
    if pending:  # last line without a line ending
        yield pending.decode("utf-8", errors="replace").rstrip("\r")


def _split(line: str) -> list[str] | None:
    """Split one CSV line into fields. None if its quoting is broken.

    Each line is parsed by itself. With a normal CSV reader, one stray quote mark could swallow
    the lines after it, silently losing reports.
    """
    if '"' not in line:
        return line.split(",")
    try:
        return next(csv.reader([line], strict=True))
    except csv.Error:
        return None


def _number(text: str) -> float | None:
    """A finite number, or None.

    float() also accepts 'nan', 'inf', '1_000' and digits from other alphabets. None of them belong
    in a NOAA file.
    """
    if "_" in text or not text.isascii():
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _time(text: str) -> datetime | None:
    if not text.isascii():
        return None
    try:
        return datetime.strptime(text, TIME_FORMAT)
    except ValueError:
        return None


def day_in_name(path: Path) -> date:
    """The day a NOAA file covers, from its name. Any other kind of name is refused.

    Names end up on screens and in exported files, so a strict pattern also keeps unwanted text out
    of both.
    """
    match = FILE_NAME.fullmatch(path.name)
    try:
        return date.fromisoformat(match[1])
    except (TypeError, ValueError):  # no match, or a day that doesn't exist
        raise LoadError("the file name must look like ais-2025-06-11.csv.zst. "
                        "Keep the name that NOAA gave it.") from None


def open_day(path: Path, settings: Settings) -> tuple[pd.DataFrame, LoadReport]:
    """Load one day, but refuse the final test day until the limit is locked.

    Looking at that day early would spoil the test, because the limit could then be tuned to it.
    Every command and screen loads files through here.
    """
    final, locked_out = settings.test_days.final_test, LoadError(
        f"{settings.test_days.final_test} is the final test day. It stays closed until the speed "
        "limit is confirmed and limit_locked is true in the settings file.")
    day = day_in_name(path)
    if day == final and not settings.limit_locked:
        raise locked_out  # before the file is opened
    table, report = load_noaa(path, settings.area)
    dates = set(table["time_utc"].dropna().dt.date)
    if final in dates and not settings.limit_locked:
        raise locked_out  # the final day under another name
    if dates - {day}:
        raise LoadError(f"{path.name} holds reports from another day than its name says")
    return table, report


def load_noaa(path: Path, area: Area) -> tuple[pd.DataFrame, LoadReport]:
    """Return the area's reports as common records, sorted by ship and time, plus the counts."""
    try:
        if path.exists() and not path.is_file():  # a folder, or a pipe that would wait forever
            raise LoadError(f"{path} is not a normal file")
        with open(path, "rb") as f:
            sha256 = hashlib.file_digest(f, "sha256").hexdigest()
    except OSError as e:
        raise LoadError(f"cannot read {path}: {e.strerror}") from e
    report = LoadReport(source_file=path.name, sha256=sha256)

    lines = _lines(path)
    header = _split(next(lines, "")) or []
    missing = [c for c in REQUIRED_COLUMNS if c not in header]
    if missing:
        raise LoadError(f"{path.name} is missing expected columns: {', '.join(missing)}")
    if len(set(header)) != len(header):
        raise LoadError(f"{path.name} has two columns with the same name")
    ship, when, lon, lat, speed, course, ship_type = (header.index(c) for c in REQUIRED_COLUMNS)

    records = []
    for row_number, line in enumerate(lines, start=2):  # the header is line 1
        report.rows_read += 1
        fields = _split(line)
        if fields is None or len(fields) != len(header):
            report.malformed += 1
            continue
        latitude, longitude = _number(fields[lat]), _number(fields[lon])
        if (latitude is None or longitude is None
                or abs(latitude) > 90 or abs(longitude) > 180):
            report.unusable_position += 1
            continue
        if not area.contains(latitude, longitude):
            report.outside_area += 1
            continue

        if report.kept == MAX_KEPT_REPORTS:
            raise LoadError(f"{path.name} has more than {MAX_KEPT_REPORTS:,} reports in the area. "
                            "Choose a smaller area in the settings file.")
        ship_id = fields[ship] if SHIP_ID.fullmatch(fields[ship]) else None
        time_utc = _time(fields[when])
        optional = [_number(fields[i]) for i in (speed, course, ship_type)]
        # Empty is normal. Text that isn't empty but can't be read is worth counting.
        report.unreadable_values += (fields[when] != "" and time_utc is None) + (
            fields[ship] != "" and ship_id is None) + sum(
            fields[i] != "" and value is None
            for i, value in zip((speed, course, ship_type), optional))
        if optional[0] == SPEED_NOT_AVAILABLE:
            optional[0] = None
        records.append((ship_id, time_utc, latitude, longitude, *optional,
                        SOURCE_NAME, path.name, row_number))
        report.kept += 1

    table = pd.DataFrame.from_records(records, columns=COMMON_COLUMNS)
    # Set types explicitly, so an empty result has the same column types as a full one.
    table["time_utc"] = pd.to_datetime(table["time_utc"], utc=True).astype("datetime64[us, UTC]")
    table = table.astype({
        "ship_id": "string", "latitude": "float64", "longitude": "float64",
        "reported_speed_kn": "float64", "course_deg": "float64", "ship_type": "float64",
        "source_name": "string", "source_file": "string", "source_row": "int64",
    })
    # NOAA files are not in time order. Rule 1 compares consecutive reports, so order matters.
    # source_row breaks ties, which keeps the result identical on every run.
    table = table.sort_values(["ship_id", "time_utc", "source_row"], ignore_index=True)
    return table, report


def format_report(table: pd.DataFrame, report: LoadReport) -> str:
    out = [
        f"File:                {report.source_file}",
        f"SHA-256:             {report.sha256}",
        f"Rows read:           {report.rows_read:,}",
        f"  Malformed:         {report.malformed:,}",
        f"  Unusable position: {report.unusable_position:,}",
        f"  Outside the area:  {report.outside_area:,}",
        f"  Kept:              {report.kept:,}",
        f"Unreadable values:   {report.unreadable_values:,}  (in kept rows, stored as missing)",
        f"Ships:               {table['ship_id'].nunique():,}",
    ]
    if table["time_utc"].notna().any():
        out.append(f"Time range (UTC):    {table['time_utc'].min():%Y-%m-%d %H:%M:%S} to "
                   f"{table['time_utc'].max():%Y-%m-%d %H:%M:%S}")
    for column in ("reported_speed_kn", "course_deg", "ship_type"):
        out.append(f"Missing {column + ':':<20} {table[column].isna().sum():,}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Load one NOAA daily AIS file and report the counts")
    p.add_argument("file", type=Path, help="A NOAA daily file, ais-YYYY-MM-DD.csv.zst")
    p.add_argument("--config", type=Path, default=Path("config.yaml"),
                   help="Settings file (default: config.yaml)")
    args = p.parse_args(argv)
    try:
        table, report = open_day(args.file, load_settings(args.config))
    except (LoadError, SettingsError, OSError) as e:
        p.exit(1, f"Error: {e}\n")
    print(format_report(table, report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
