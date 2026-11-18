"""Tests for the connection log reader and uptime windows. Synthetic timelines only."""

from datetime import datetime, timedelta, timezone

import pytest

from ais_integrity.connections import (
    ConnectionLog,
    connected_windows,
    is_connected,
    load_events,
    summarize_connections,
)

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def ev(name, minute, **detail):
    return {"event": name, "utc": T0 + timedelta(minutes=minute), **detail}


def test_writer_and_reader_round_trip_and_truncate_long_reasons(tmp_path):
    clock = iter([T0, T0 + timedelta(minutes=1)])
    log = ConnectionLog(tmp_path / "connections.jsonl", now=lambda: next(clock))
    log.event("session_start", minutes=30)
    log.event("connect_failed", reason="x" * 500)
    (tmp_path / "connections.jsonl").open("a").write("{garbage\n")  # must be skipped

    events = load_events(tmp_path / "connections.jsonl")
    assert [e["event"] for e in events] == ["session_start", "connect_failed"]
    assert events[0]["utc"] == T0 and events[0]["minutes"] == 30
    assert len(events[1]["reason"]) == 200


def test_windows_for_drop_and_reconnect():
    events = [
        ev("session_start", 0),
        ev("connect_failed", 0.5),
        ev("connected", 1),
        ev("disconnected", 11, expected=False),   # drop
        ev("connected", 14),
        ev("disconnected", 30, expected=True),
        ev("session_end", 30),
    ]
    windows = connected_windows(events)
    assert [(w.start, w.end, w.clean) for w in windows] == [
        (T0 + timedelta(minutes=1), T0 + timedelta(minutes=11), True),
        (T0 + timedelta(minutes=14), T0 + timedelta(minutes=30), True),
    ]
    assert is_connected(windows, T0 + timedelta(minutes=5))
    assert not is_connected(windows, T0 + timedelta(minutes=12))   # the outage

    stats = summarize_connections(events)
    assert stats.sessions == 1
    assert stats.session_hours == pytest.approx(0.5)
    assert stats.connected_hours == pytest.approx(26 / 60)
    assert stats.outage_minutes == pytest.approx(4)
    assert stats.unexpected_disconnects == 1
    assert stats.failed_attempts == 1


def test_crashed_session_window_is_closed_at_last_event_and_marked_unclean():
    events = [
        ev("session_start", 0), ev("connected", 1),
        # crash: no disconnect, no session_end; a new session starts later
        ev("session_start", 60), ev("connected", 61), ev("session_end", 90),
    ]
    windows = connected_windows(events)
    assert windows[0].clean is False
    assert windows[0].end == T0 + timedelta(minutes=1)   # lower bound: true end unknown
    assert windows[1].clean is False                      # closed by session_end, not a disconnect
    assert summarize_connections(events).sessions == 2


def test_empty_log():
    assert connected_windows([]) == []
    stats = summarize_connections([])
    assert stats.sessions == 0 and stats.connected_hours == 0 and stats.outage_minutes == 0
