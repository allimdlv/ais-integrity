"""
Coverage report for JSON Lines files written by the recorder.

Usage:
    ais-summary                    # reads data/raw/*.jsonl
    ais-summary data/check_manila

Raw output can include real vessel names. Keep it local; don't paste it into public material.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

# Verdict thresholds in unique vessels per hour. Rough judgment calls, not a standard.
GOOD_VPH = 40
THIN_VPH = 10
# A short check (e.g. 30 min) is scaled as if it lasted at least this long, so a few minutes
# of data can't inflate the per-hour rate.
MIN_HOURS_FOR_RATE = 0.5


@dataclass
class Summary:
    files: int = 0
    messages: int = 0
    unreadable: int = 0
    types: Counter = field(default_factory=Counter)
    per_vessel: Counter = field(default_factory=Counter)
    names: dict = field(default_factory=dict)
    lat_range: tuple[float, float] | None = None
    lon_range: tuple[float, float] | None = None
    first_seen: datetime | None = None
    last_seen: datetime | None = None

    @property
    def hours(self) -> float:
        if self.first_seen is None or self.last_seen is None:
            return 0.0
        return (self.last_seen - self.first_seen).total_seconds() / 3600


def iter_records(paths: Iterable[Path]) -> Iterator[dict | None]:
    """Yield one parsed message per line. Yields None for lines that aren't a JSON object."""
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    yield None
                    continue
                yield obj if isinstance(obj, dict) else None


def _number(value) -> float | None:
    # bool is a subclass of int in Python; a True latitude is junk, not 1.0.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _widen(rng: tuple[float, float] | None, value: float) -> tuple[float, float]:
    return (value, value) if rng is None else (min(rng[0], value), max(rng[1], value))


def summarize(records: Iterable[dict | None]) -> Summary:
    """Aggregate parsed messages into coverage statistics. Pure function: no I/O."""
    s = Summary()
    for m in records:
        if m is None:
            s.unreadable += 1
            continue
        s.messages += 1
        s.types[m.get("MessageType", "?")] += 1

        md = m.get("MetaData")
        md = md if isinstance(md, dict) else {}

        mmsi = md.get("MMSI")
        if mmsi:
            s.per_vessel[mmsi] += 1
            name = md.get("ShipName")
            if isinstance(name, str) and name.strip():
                s.names[mmsi] = name.strip()

        lat = _number(md.get("latitude", md.get("Latitude")))
        lon = _number(md.get("longitude", md.get("Longitude")))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            s.lat_range = _widen(s.lat_range, lat)
            s.lon_range = _widen(s.lon_range, lon)

        received = m.get("_received_utc")
        if isinstance(received, str):
            try:
                t = datetime.fromisoformat(received)
            except ValueError:
                continue
            if s.first_seen is None or t < s.first_seen:
                s.first_seen = t
            if s.last_seen is None or t > s.last_seen:
                s.last_seen = t
    return s


def coverage_verdict(unique_vessels: int, hours: float) -> str | None:
    """GOOD / THIN / WEAK from unique vessels per hour. None if there is no time span."""
    if hours <= 0:
        return None
    vph = unique_vessels / max(hours, MIN_HOURS_FOR_RATE)
    if vph >= GOOD_VPH:
        return "GOOD - enough traffic for a field-test dataset"
    if vph >= THIN_VPH:
        return "THIN - usable for a small field test; widen the box or record longer"
    return "WEAK - coverage too sparse here; try another area or rely on NOAA data"


def format_report(s: Summary) -> str:
    hours = s.hours
    out = [
        f"Files read:        {s.files}",
        f"Messages:          {s.messages}  (unreadable lines: {s.unreadable})",
        f"Time span:         {hours:.2f} h",
        f"Unique vessels:    {len(s.per_vessel)}",
    ]
    if hours > 0:
        out.append(f"Avg msgs/hour:     {s.messages / hours:.0f}")
    if s.lat_range and s.lon_range:
        out.append(f"Position spread:   lat {s.lat_range[0]:.3f}..{s.lat_range[1]:.3f}, "
                   f"lon {s.lon_range[0]:.3f}..{s.lon_range[1]:.3f}")
    out.append("\nMessages by type:")
    for t, n in s.types.most_common():
        out.append(f"  {t:32s} {n}")
    out.append("\nTop 10 most-reported vessels (MMSI, name, messages):")
    for mmsi, n in s.per_vessel.most_common(10):
        out.append(f"  {mmsi!s:<11} {s.names.get(mmsi, '(no name yet)'):<28} {n}")
    verdict = coverage_verdict(len(s.per_vessel), hours)
    if verdict:
        out.append(f"\nCoverage verdict:  {verdict}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Coverage report for recorded AIS JSON Lines files")
    p.add_argument("folder", nargs="?", default="data/raw", type=Path,
                   help="Folder of .jsonl files (default: data/raw)")
    args = p.parse_args(argv)

    files = sorted(args.folder.glob("*.jsonl"))
    if not files:
        p.exit(1, f"No .jsonl files found in {args.folder}/\n")

    summary = summarize(iter_records(files))
    summary.files = len(files)
    print(format_report(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
