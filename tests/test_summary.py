"""Tests for the coverage summary. All fixtures are synthetic: MMSIs in the 999xxxxxx range are
not assigned to real vessels, and names are made up."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from ais_integrity.connections import ConnectionStats
from ais_integrity.summary import (
    coverage_verdict,
    format_report,
    iter_records,
    main,
    observed_hours,
    percentile,
    summarize,
)

T0 = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)


def msg(mmsi, mtype="PositionReport", minutes=0, name=None, lat=14.5, lon=120.8, lower=True):
    md = {"MMSI": mmsi}
    if name is not None:
        md["ShipName"] = name
    if lower:
        md["latitude"], md["longitude"] = lat, lon
    else:
        md["Latitude"], md["Longitude"] = lat, lon
    return {
        "MessageType": mtype,
        "MetaData": md,
        "Message": {mtype: {}},
        "_received_utc": (T0 + timedelta(minutes=minutes)).isoformat(),
    }


# --- summarize -------------------------------------------------------------------------------

def test_counts_types_and_unique_vessels():
    s = summarize([
        msg(999000001),
        msg(999000001, minutes=2),
        msg(999000002, mtype="ShipStaticData"),
        msg(999000003, mtype="StandardClassBPositionReport"),
    ])
    assert s.messages == 4
    assert s.types == {"PositionReport": 2, "ShipStaticData": 1, "StandardClassBPositionReport": 1}
    assert len(s.per_vessel) == 3
    assert s.per_vessel[999000001] == 2


def test_lowercase_and_capitalized_position_keys_both_count():
    s = summarize([
        msg(999000001, lat=14.0, lon=120.0, lower=True),
        msg(999000002, lat=15.0, lon=121.0, lower=False),
    ])
    assert s.lat_range == (14.0, 15.0)
    assert s.lon_range == (120.0, 121.0)


def test_out_of_range_and_non_numeric_positions_are_ignored():
    s = summarize([
        msg(999000001, lat=91.0, lon=181.0),   # 91/181 = AIS "not available" sentinels
        msg(999000002, lat=True, lon=120.0),   # bool must not be treated as a number
        msg(999000003, lat="14.5", lon=120.0),
    ])
    assert s.lat_range is None and s.lon_range is None


def test_time_span_uses_earliest_and_latest_regardless_of_order():
    s = summarize([msg(999000001, minutes=30), msg(999000002, minutes=0), msg(999000003, minutes=15)])
    assert s.hours == pytest.approx(0.5)


def test_bad_records_are_counted_not_fatal():
    bad_time = msg(999000001)
    bad_time["_received_utc"] = "not-a-time"
    s = summarize([None, {"MetaData": "junk"}, bad_time])
    assert s.unreadable == 1
    assert s.messages == 2
    assert s.hours == 0.0


def test_null_or_blank_ship_name_does_not_crash_or_overwrite():
    s = summarize([
        msg(999000001, name="TEST VESSEL A"),
        msg(999000001, name="   "),
        msg(999000001, name=None),
    ])
    s2 = summarize([{"MessageType": "PositionReport", "MetaData": {"MMSI": 999000002, "ShipName": None}}])
    assert s.names[999000001] == "TEST VESSEL A"
    assert 999000002 not in s2.names


# --- trackable vessels and report intervals -------------------------------------------------

def test_trackable_counts_only_vessels_with_enough_position_reports():
    records = [msg(999000001, minutes=m) for m in range(5)]                 # 5 fixes: trackable
    records += [msg(999000002, minutes=m) for m in range(4)]                # 4 fixes: not
    records += [msg(999000003, mtype="ShipStaticData", minutes=m) for m in range(9)]  # static only
    records += [msg(999000004, mtype="StandardClassBPositionReport", minutes=2 * m) for m in range(5)]
    s = summarize(records)
    assert s.trackable_vessels() == 2
    assert s.position_reports == 5 + 4 + 5


def test_report_intervals_are_per_vessel_and_order_independent():
    s = summarize([
        msg(999000001, minutes=10), msg(999000001, minutes=0), msg(999000001, minutes=4),
        msg(999000002, minutes=1),   # interleaved other vessel must not create a gap
        msg(999000003, minutes=0),   # single report: contributes no gap
    ])
    assert sorted(s.report_intervals_minutes()) == pytest.approx([4.0, 6.0])


@pytest.mark.parametrize("values, pct, expected", [
    ([1, 2, 3, 4], 50, 2),
    ([1, 2, 3, 4], 95, 4),
    ([7], 95, 7),
    ([], 50, None),
])
def test_percentile_nearest_rank(values, pct, expected):
    assert percentile(values, pct) == expected


# --- observed time and verdict ---------------------------------------------------------------

def test_observed_hours_prefers_connection_log():
    s = summarize([msg(999000001, minutes=0), msg(999000002, minutes=12)])
    conn = ConnectionStats(sessions=1, session_hours=0.55, connected_hours=0.5,
                           unexpected_disconnects=0, failed_attempts=0)
    assert observed_hours(s, conn) == (0.5, "connected time from connection log")
    hours, source = observed_hours(s, None)
    assert hours == pytest.approx(0.2) and "no connection log" in source


@pytest.mark.parametrize("trackable, expected", [
    (20, "GOOD"), (19, "THIN"), (5, "THIN"), (4, "WEAK"), (0, "WEAK"),
])
def test_verdict_boundaries_at_one_hour(trackable, expected):
    assert coverage_verdict(trackable, hours=1.0).startswith(expected)


def test_verdict_is_rate_based():
    assert coverage_verdict(10, hours=0.5).startswith("GOOD")   # 20 per hour
    assert coverage_verdict(10, hours=2.0).startswith("THIN")   # 5 per hour


def test_short_observation_is_insufficient_not_scaled_up():
    # The old verdict floored time at 0.5 h, which let 6 one-off vessels read as THIN.
    assert coverage_verdict(100, hours=0.24).startswith("INSUFFICIENT")
    assert coverage_verdict(0, hours=0.0).startswith("INSUFFICIENT")


# --- file reading and CLI --------------------------------------------------------------------

def write_jsonl(path, lines):
    path.write_text("".join(l if isinstance(l, str) else json.dumps(l) + "\n" for l in lines),
                    encoding="utf-8")


def test_iter_records_flags_bad_lines_and_skips_blank_ones(tmp_path):
    f = tmp_path / "a.jsonl"
    write_jsonl(f, [msg(999000001), "{truncated\n", "\n", "[1, 2]\n"])
    records = list(iter_records([f]))
    assert len(records) == 3
    assert records[0]["MetaData"]["MMSI"] == 999000001
    assert records[1] is None and records[2] is None


def test_main_prints_report_across_multiple_files(tmp_path, capsys):
    write_jsonl(tmp_path / "ais_1.jsonl", [msg(999000001, minutes=0)])
    write_jsonl(tmp_path / "ais_2.jsonl", [msg(999000002, minutes=60, name="TEST VESSEL B")])
    write_jsonl(tmp_path / "other.jsonl", ["{not an ais file\n"])   # ignored: not ais_*
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Files read:        2" in out
    assert "unreadable lines: 0" in out
    assert "Unique vessels:    2" in out
    assert "Observed time:     1.00 h  (first-to-last message span; no connection log)" in out
    assert "TEST VESSEL B" in out
    assert "Report interval:   n/a" in out
    assert "Coverage verdict:  WEAK" in out


def test_main_uses_connection_log_when_present(tmp_path, capsys):
    write_jsonl(tmp_path / "ais_1.jsonl", [msg(999000001, minutes=m) for m in range(0, 30, 2)])
    start = T0 - timedelta(minutes=1)
    write_jsonl(tmp_path / "connections.jsonl", [
        {"event": "session_start", "utc": start.isoformat()},
        {"event": "connected", "utc": start.isoformat()},
        {"event": "disconnected", "utc": (start + timedelta(minutes=10)).isoformat(), "expected": False},
        {"event": "connected", "utc": (start + timedelta(minutes=13)).isoformat()},
        {"event": "disconnected", "utc": (start + timedelta(minutes=33)).isoformat(), "expected": True},
        {"event": "session_end", "utc": (start + timedelta(minutes=33)).isoformat()},
    ])
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Observed time:     0.50 h  (connected time from connection log)" in out
    assert "1 unexpected disconnect(s)" in out and "3.0 min not connected" in out
    assert "Trackable vessels: 1" in out
    assert "Report interval:   median 2.0 min, p95 2.0 min" in out


def test_main_exits_nonzero_on_empty_folder(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main([str(tmp_path)])
    assert exc.value.code == 1


def test_format_report_without_time_span_is_insufficient():
    report = format_report(summarize([{"MessageType": "PositionReport", "MetaData": {"MMSI": 999000001}}]))
    assert "Avg msgs/hour" not in report
    assert "Coverage verdict:  INSUFFICIENT" in report


def test_longest_silence_spans_all_vessels():
    # Two bursts 15 minutes apart, like two recording runs appended to one file.
    s = summarize([msg(999000001, minutes=0), msg(999000002, minutes=1),
                   msg(999000001, minutes=16), msg(999000003, minutes=17)])
    assert s.longest_silence_minutes() == pytest.approx(15.0)
    assert summarize([msg(999000001)]).longest_silence_minutes() is None
    assert "Longest silence:   15.0 min" in format_report(s)
