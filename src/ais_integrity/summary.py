"""
Coverage report for a folder written by the recorder.

Usage:
    ais-summary                    # reads data/raw/
    ais-summary data/manila_30min

Answers one question: is this feed dense enough to run track-based detections on?
Those detections need several position fixes per vessel, so the verdict counts *trackable*
vessels (enough position reports to form a track), not every MMSI seen once.

Raw output can include real vessel names. Keep it local; don't paste it into public material.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator

from ais_integrity.connections import LOG_NAME, ConnectionStats, load_events, summarize_connections

POSITION_TYPES = frozenset({
    "PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport",
})

# A vessel is "trackable" with at least this many position reports. Kinematic checks need
# pairs of fixes; 5 fixes give 4 consecutive pairs. Judgment call, not a standard.
MIN_TRACK_REPORTS = 5

# Verdict thresholds in trackable vessels per observed hour. Judgment calls, not a standard.
GOOD_TRACKABLE_PER_HOUR = 20
THIN_TRACKABLE_PER_HOUR = 5
# Below this much observed time there is not enough evidence for any verdict.
MIN_OBSERVED_HOURS = 0.25


@dataclass
class Summary:
    files: int = 0
    messages: int = 0
    unreadable: int = 0
    types: Counter = field(default_factory=Counter)
    per_vessel: Counter = field(default_factory=Counter)
    names: dict = field(default_factory=dict)
    position_times: dict = field(default_factory=lambda: defaultdict(list))
    lat_range: tuple[float, float] | None = None
    lon_range: tuple[float, float] | None = None
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    receive_times: list = field(default_factory=list)

    @property
    def hours(self) -> float:
        """First-to-last message span. Not the same as observed time; see observed_hours()."""
        if self.first_seen is None or self.last_seen is None:
            return 0.0
        return (self.last_seen - self.first_seen).total_seconds() / 3600

    @property
    def position_reports(self) -> int:
        return sum(len(v) for v in self.position_times.values())

    def trackable_vessels(self, min_reports: int = MIN_TRACK_REPORTS) -> int:
        return sum(1 for v in self.position_times.values() if len(v) >= min_reports)

    def longest_silence_minutes(self) -> float | None:
        """Longest gap between any two consecutive messages, across all vessels.

        On a busy feed a long fleet-wide silence usually means the recorder or the service was
        down, not that every ship went quiet. Without a connection log this is the only hint.
        """
        ordered = sorted(self.receive_times)
        if len(ordered) < 2:
            return None
        return max((b - a).total_seconds() for a, b in zip(ordered, ordered[1:])) / 60

    def report_intervals_minutes(self) -> list[float]:
        """Gaps between consecutive position reports of the same vessel, in minutes."""
        gaps = []
        for times in self.position_times.values():
            ordered = sorted(times)
            gaps.extend((b - a).total_seconds() / 60 for a, b in zip(ordered, ordered[1:]))
        return gaps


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


def _time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def summarize(records: Iterable[dict | None]) -> Summary:
    """Aggregate parsed messages into coverage statistics. Pure function: no I/O."""
    s = Summary()
    for m in records:
        if m is None:
            s.unreadable += 1
            continue
        s.messages += 1
        mtype = m.get("MessageType", "?")
        s.types[mtype] += 1

        md = m.get("MetaData")
        md = md if isinstance(md, dict) else {}
        received = _time(m.get("_received_utc"))

        mmsi = md.get("MMSI")
        if mmsi:
            s.per_vessel[mmsi] += 1
            name = md.get("ShipName")
            if isinstance(name, str) and name.strip():
                s.names[mmsi] = name.strip()
            if mtype in POSITION_TYPES and received is not None:
                s.position_times[mmsi].append(received)

        lat = _number(md.get("latitude", md.get("Latitude")))
        lon = _number(md.get("longitude", md.get("Longitude")))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            s.lat_range = _widen(s.lat_range, lat)
            s.lon_range = _widen(s.lon_range, lon)

        if received is not None:
            s.receive_times.append(received)
            if s.first_seen is None or received < s.first_seen:
                s.first_seen = received
            if s.last_seen is None or received > s.last_seen:
                s.last_seen = received
    return s


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile: always an actual observed value, never interpolated."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(math.ceil(pct / 100 * len(ordered)), 1)
    return ordered[rank - 1]


def observed_hours(s: Summary, conn: ConnectionStats | None) -> tuple[float, str]:
    """Hours the feed was actually observed, and where that number came from.

    With a connection log, this is connected time. Without one (older recordings), the best
    available proxy is the first-to-last message span, which undercounts on a sparse feed.
    """
    if conn is not None and conn.sessions > 0:
        return conn.connected_hours, "connected time from connection log"
    return s.hours, "first-to-last message span; no connection log"


def coverage_verdict(trackable: int, hours: float) -> str:
    """GOOD / THIN / WEAK from trackable vessels per observed hour, or INSUFFICIENT."""
    if hours < MIN_OBSERVED_HOURS:
        return (f"INSUFFICIENT - under {MIN_OBSERVED_HOURS * 60:.0f} min observed; "
                "record at least 30 minutes")
    rate = trackable / hours
    if rate >= GOOD_TRACKABLE_PER_HOUR:
        return "GOOD - enough tracks for a field-test dataset"
    if rate >= THIN_TRACKABLE_PER_HOUR:
        return "THIN - a few usable tracks; widen the box or record longer"
    return "WEAK - too few tracks for track-based detections; try another area or use NOAA data"


def format_report(s: Summary, conn: ConnectionStats | None = None) -> str:
    hours, hours_source = observed_hours(s, conn)
    trackable = s.trackable_vessels()
    gaps = s.report_intervals_minutes()

    out = [
        f"Files read:        {s.files}",
        f"Messages:          {s.messages}  (unreadable lines: {s.unreadable})",
        f"Observed time:     {hours:.2f} h  ({hours_source})",
        f"Message span:      {s.hours:.2f} h",
    ]
    if conn is not None and conn.sessions > 0:
        out.append(f"Connection:        {conn.sessions} session(s), "
                   f"{conn.unexpected_disconnects} unexpected disconnect(s), "
                   f"{conn.failed_attempts} failed attempt(s), "
                   f"{conn.outage_minutes:.1f} min not connected")
    silence = s.longest_silence_minutes()
    if silence is not None:
        out.append(f"Longest silence:   {silence:.1f} min  (gap between any two messages; "
                   "long silences are often outages, not vessel behavior)")
    if hours > 0:
        out.append(f"Avg msgs/hour:     {s.messages / hours:.0f}")
    out += [
        f"Unique vessels:    {len(s.per_vessel)}",
        f"Position reports:  {s.position_reports}",
        f"Trackable vessels: {trackable}  (>= {MIN_TRACK_REPORTS} position reports)",
    ]
    if gaps:
        out.append(f"Report interval:   median {percentile(gaps, 50):.1f} min, "
                   f"p95 {percentile(gaps, 95):.1f} min  "
                   f"({len(gaps)} gaps across {sum(1 for v in s.position_times.values() if len(v) > 1)} vessels)")
    else:
        out.append("Report interval:   n/a (no vessel reported its position twice)")
    if s.lat_range and s.lon_range:
        out.append(f"Position spread:   lat {s.lat_range[0]:.3f}..{s.lat_range[1]:.3f}, "
                   f"lon {s.lon_range[0]:.3f}..{s.lon_range[1]:.3f}")
    out.append("\nMessages by type:")
    for t, n in s.types.most_common():
        out.append(f"  {t:32s} {n}")
    out.append("\nTop 10 most-reported vessels (MMSI, name, messages):")
    for mmsi, n in s.per_vessel.most_common(10):
        out.append(f"  {mmsi!s:<11} {s.names.get(mmsi, '(no name yet)'):<28} {n}")
    out.append(f"\nCoverage verdict:  {coverage_verdict(trackable, hours)}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Coverage report for a folder of recorded AIS data")
    p.add_argument("folder", nargs="?", default="data/raw", type=Path,
                   help="Folder written by ais-record (default: data/raw)")
    args = p.parse_args(argv)

    files = sorted(args.folder.glob("ais_*.jsonl"))
    if not files:
        p.exit(1, f"No ais_*.jsonl files found in {args.folder}/\n")

    summary = summarize(iter_records(files))
    summary.files = len(files)
    log_path = args.folder / LOG_NAME
    conn = summarize_connections(load_events(log_path)) if log_path.exists() else None
    print(format_report(summary, conn))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
