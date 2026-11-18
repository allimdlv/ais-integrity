"""
Connection log: when the recorder was actually connected to the feed.

Why this exists: while the recorder is disconnected, no messages arrive. In the data that looks
exactly like every vessel going silent at once, i.e. a fleet-wide fake "dark gap". Recording
connect/disconnect times lets later analysis separate sensor outages from vessel behavior.

Limitation: "connected" means the websocket was open, not that the service was delivering
data. A stalled-but-open connection still has to be spotted from the message stream itself.

Format: one JSON object per line in <out>/connections.jsonl, e.g.
    {"event": "connected", "utc": "2026-11-19T01:02:03.456+00:00"}
Events: session_start, connected, disconnected, connect_failed, session_end.
Never write the API key or the subscription message here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

LOG_NAME = "connections.jsonl"
MAX_REASON_CHARS = 200


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ConnectionLog:
    """Append-only writer. Each event is flushed immediately so a crash loses nothing."""

    def __init__(self, path: Path, now: Callable[[], datetime] = utc_now):
        self.path = path
        self.now = now

    def event(self, name: str, **detail) -> None:
        if "reason" in detail:
            detail["reason"] = str(detail["reason"])[:MAX_REASON_CHARS]
        record = {"event": name, "utc": self.now().isoformat(), **detail}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")


def load_events(path: Path) -> list[dict]:
    """Read a connection log, skipping unreadable lines and lines without a valid time."""
    events = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                e = json.loads(line)
                e["utc"] = datetime.fromisoformat(e["utc"])
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
            if isinstance(e, dict) and isinstance(e.get("event"), str):
                events.append(e)
    events.sort(key=lambda e: e["utc"])
    return events


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    clean: bool  # False if the session ended without a disconnect record (e.g. a crash)

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


@dataclass
class ConnectionStats:
    sessions: int
    session_hours: float
    connected_hours: float
    unexpected_disconnects: int
    failed_attempts: int

    @property
    def outage_minutes(self) -> float:
        return max(self.session_hours - self.connected_hours, 0.0) * 60


def connected_windows(events: Iterable[dict]) -> list[Window]:
    """Time windows during which the feed connection was open.

    A window left open when a new session starts, or at the end of the log, is closed at the
    last event seen and marked clean=False: its true end is unknown, so this is a lower bound.
    """
    windows: list[Window] = []
    open_at: datetime | None = None
    last_seen: datetime | None = None
    for e in events:
        name, t = e["event"], e["utc"]
        if name == "session_start" and open_at is not None:
            windows.append(Window(open_at, last_seen, clean=False))
            open_at = None
        if name == "connected":
            if open_at is not None:  # two connects in a row: close the first one uncertainly
                windows.append(Window(open_at, last_seen, clean=False))
            open_at = t
        elif name in ("disconnected", "session_end") and open_at is not None:
            windows.append(Window(open_at, t, clean=(name == "disconnected")))
            open_at = None
        last_seen = t
    if open_at is not None:
        windows.append(Window(open_at, last_seen, clean=False))
    return windows


def is_connected(windows: Iterable[Window], t: datetime) -> bool:
    """True if time t falls inside a connected window."""
    return any(w.start <= t <= w.end for w in windows)


def summarize_connections(events: list[dict]) -> ConnectionStats:
    sessions, session_seconds = 0, 0.0
    start: datetime | None = None
    last_seen: datetime | None = None
    for e in events:
        if e["event"] == "session_start":
            if start is not None:  # previous session never logged session_end
                session_seconds += (last_seen - start).total_seconds()
            sessions += 1
            start = e["utc"]
        elif e["event"] == "session_end" and start is not None:
            session_seconds += (e["utc"] - start).total_seconds()
            start = None
        last_seen = e["utc"]
    if start is not None:
        session_seconds += (last_seen - start).total_seconds()

    return ConnectionStats(
        sessions=sessions,
        session_hours=session_seconds / 3600,
        connected_hours=sum(w.seconds for w in connected_windows(events)) / 3600,
        unexpected_disconnects=sum(
            1 for e in events if e["event"] == "disconnected" and not e.get("expected", False)),
        failed_attempts=sum(1 for e in events if e["event"] == "connect_failed"),
    )
