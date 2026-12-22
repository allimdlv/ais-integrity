"""Tests for the speed rule. Every ship is made up.

One minute of latitude is about one nautical mile, so 1/60 of a degree north in 60 seconds needs
about 60 knots. That makes the expected answers easy to check by hand.
"""

import pandas as pd
import pytest
import zstandard

from ais_integrity.check import main
from ais_integrity.rules.impossible_speed import explain, find_impossible_speeds

MILE = 1 / 60  # degrees of latitude


def table(*rows):
    """Each row: ship, seconds after midnight, nautical miles north of a start point."""
    midnight = pd.Timestamp("2025-06-11", tz="UTC")
    return pd.DataFrame({
        "ship_id": pd.array([r[0] for r in rows], dtype="string"),
        "time_utc": pd.to_datetime([midnight + pd.Timedelta(seconds=r[1]) for r in rows],
                                   utc=True),
        "latitude": pd.array([37.5 + r[2] * MILE for r in rows], dtype="float64"),
        "longitude": pd.array([-122.4] * len(rows), dtype="float64"),
        "reported_speed_kn": pd.array([10.0] * len(rows), dtype="float64"),
        "source_file": pd.array(["made-up.csv"] * len(rows), dtype="string"),
        "source_row": pd.array(range(2, len(rows) + 2), dtype="int64"),
    })


def check(*rows, limit=50, longest_gap=10):
    before = table(*rows)
    untouched = before.copy()
    flags, report = find_impossible_speeds(before, limit, longest_gap)
    # True for every run: no pair goes uncounted, and the input is not changed.
    assert report.pairs == report.judged + report.over_longest_gap
    assert report.flags == len(flags)
    pd.testing.assert_frame_equal(before, untouched)
    return flags, report


def test_normal_movement_is_not_flagged():
    _, report = check(("A", 0, 0), ("A", 60, 0.5), ("A", 120, 1.0))  # about 30 knots
    assert (report.pairs, report.flags, report.events) == (2, 0, 0)


def test_the_documents_example_needs_300_knots():
    flags, _ = check(("A", 0, 0), ("A", 60, 5))
    flag = flags.iloc[0]
    assert flag.distance_nm == pytest.approx(5, rel=0.005)
    assert (flag.gap_s, flag.speed_kn) == (60, pytest.approx(300, rel=0.005))


def test_distance_matches_a_known_value():
    # One degree of longitude on the WGS 84 equator is 111,319.49 metres.
    rows = table(("A", 0, 0), ("A", 60, 0))
    rows["latitude"], rows["longitude"] = 0.0, [0.0, 1.0]
    flags, _ = find_impossible_speeds(rows, 50, 10)
    assert flags.distance_nm[0] * 1852 == pytest.approx(111_319.49, abs=0.01)


def test_speed_must_be_above_the_limit_not_equal_to_it():
    rows = [("A", 0, 0), ("A", 60, 1)]
    exact = check(*rows)[0].speed_kn[0]
    assert check(*rows, limit=exact)[1].flags == 0
    assert check(*rows, limit=exact - 0.001)[1].flags == 1


def test_one_moved_point_gives_two_flags_in_one_event():
    flags, report = check(("A", 0, 0), ("A", 60, 0), ("A", 120, 5), ("A", 180, 0), ("A", 240, 0))
    assert (report.flags, report.events) == (2, 1)
    assert list(flags["event"]) == [1, 1]
    assert list(zip(flags["source_row_start"], flags["source_row_end"])) == [(3, 4), (4, 5)]


def test_flags_with_a_normal_pair_between_them_are_two_events():
    # The ship appears elsewhere, stays for a while, then comes back.
    _, report = check(("A", 0, 0), ("A", 60, 5), ("A", 120, 5), ("A", 180, 0))
    assert (report.flags, report.events) == (2, 2)


def test_two_ships_are_never_compared_or_grouped():
    # Without the ship check, A's last point and B's first would look like a jump.
    _, report = check(("A", 0, 0), ("A", 60, 5), ("B", 120, 50), ("B", 180, 55))
    assert (report.pairs, report.flags, report.events, report.ships_flagged) == (2, 2, 2, 2)


def test_order_in_the_file_does_not_matter():
    flags, _ = check(("A", 120, 0), ("A", 0, 0), ("A", 60, 5))
    assert list(zip(flags["source_row_start"], flags["source_row_end"])) == [(3, 4), (4, 2)]


# --- Time gaps -------------------------------------------------------------------------------

def test_a_gap_at_the_limit_is_judged_and_a_longer_one_is_only_counted():
    assert check(("A", 0, 0), ("A", 600, 20))[1].flags == 1
    _, report = check(("A", 0, 0), ("A", 601, 20))
    assert (report.flags, report.over_longest_gap) == (0, 1)


def test_same_second_in_two_places_is_flagged():
    flags, report = check(("A", 0, 0), ("A", 0, 1))
    assert (report.same_second, report.flags) == (1, 1)
    assert flags.gap_s[0] == 0                                  # the evidence shows the real gap
    assert flags.speed_kn[0] == pytest.approx(3600, rel=0.005)  # one mile in one second


@pytest.mark.parametrize("metres, flags", [(3, 0), (25, 0), (27, 1)])
def test_same_second_allows_about_26_metres_at_50_knots(metres, flags):
    assert check(("A", 0, 0), ("A", 0, metres / 1852))[1].flags == flags


# --- Edge cases ------------------------------------------------------------------------------

@pytest.mark.parametrize("rows", [[], [("A", 0, 0)], [("A", 0, 0), ("B", 0, 5)]])
def test_no_pairs_is_fine(rows):
    flags, report = check(*rows)
    assert (report.pairs, report.flags, report.events, len(flags)) == (0, 0, 0, 0)


def test_uncleaned_reports_are_refused():
    rows = table(("A", 0, 0), ("A", 60, 5))
    rows.loc[1, "time_utc"] = pd.NaT
    with pytest.raises(ValueError, match="clean the reports first"):
        find_impossible_speeds(rows, 50, 10)


# --- Words -----------------------------------------------------------------------------------

def test_explanation_gives_the_evidence_and_causes_without_blame():
    text = explain(check(("A", 0, 0), ("A", 60, 5))[0].iloc[0])
    assert "in 60 seconds needs 300 knots" in text or "in 60 seconds needs 299 knots" in text
    assert "The limit is 50 knots." in text
    assert "data fault" in text and "GPS interference" in text
    assert "spoof" not in text.lower()


def test_explanation_of_a_same_second_pair():
    text = explain(check(("A", 0, 0), ("A", 0, 1))[0].iloc[0])
    assert "at the same second are 1.00 nautical miles apart" in text


def test_command_prints_counts_but_no_ship_ids(tmp_path, capsys):
    header = "mmsi,base_date_time,longitude,latitude,sog,cog,vessel_type"
    rows = [f"999000001,2025-06-11 00:0{i}:00,-122.4,{lat},1,2,60"
            for i, lat in enumerate((37.5, 37.6, 37.5))]
    day = tmp_path / "ais-2025-06-11.csv.zst"
    day.write_bytes(zstandard.ZstdCompressor().compress("\n".join([header, *rows]).encode()))
    config = tmp_path / "config.yaml"
    config.write_text("area: {lat_min: 37.4, lat_max: 38.2, lon_min: -122.6, lon_max: -121.9}\n"
                      "longest_gap_minutes: 10\nspeed_limit_knots: 50\n")
    assert main([str(day), "--config", str(config)]) == 0
    out = capsys.readouterr().out
    assert "Flags above 50 knots:       2" in out
    assert "Grouped into events:      1" in out
    assert "999000001" not in out
