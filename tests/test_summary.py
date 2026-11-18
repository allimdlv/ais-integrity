"""Tests for the coverage summary. All fixtures are synthetic: MMSIs in the 999xxxxxx range are
not assigned to real vessels, and names are made up."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from ais_integrity.summary import (
    coverage_verdict,
    format_report,
    iter_records,
    main,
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


# --- coverage_verdict ------------------------------------------------------------------------

@pytest.mark.parametrize("vessels, expected", [
    (40, "GOOD"), (39, "THIN"), (10, "THIN"), (9, "WEAK"),
])
def test_verdict_boundaries_at_one_hour(vessels, expected):
    assert coverage_verdict(vessels, hours=1.0).startswith(expected)


def test_verdict_short_runs_are_floored_at_half_an_hour():
    # 20 vessels in 6 minutes would be 200/h unfloored; floored at 0.5 h it is 40/h -> GOOD.
    assert coverage_verdict(20, hours=0.1).startswith("GOOD")
    assert coverage_verdict(19, hours=0.1).startswith("THIN")


def test_no_verdict_without_a_time_span():
    assert coverage_verdict(100, hours=0.0) is None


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
    assert main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Files read:        2" in out
    assert "Unique vessels:    2" in out
    assert "Time span:         1.00 h" in out
    assert "TEST VESSEL B" in out
    assert "Coverage verdict:  WEAK" in out


def test_main_exits_nonzero_on_empty_folder(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main([str(tmp_path)])
    assert exc.value.code == 1


def test_format_report_omits_rate_and_verdict_without_time_span():
    report = format_report(summarize([{"MessageType": "PositionReport", "MetaData": {"MMSI": 999000001}}]))
    assert "Avg msgs/hour" not in report
    assert "Coverage verdict" not in report
