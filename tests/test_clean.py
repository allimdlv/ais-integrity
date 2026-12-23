"""Tests for the cleaning step. Every ship is made up."""

import pandas as pd

from ais_integrity.clean import clean_reports


def table(*rows):
    """Each row: ship, seconds after midnight (or None), latitude, reported speed (or None)."""
    midnight = pd.Timestamp("2025-06-11", tz="UTC")
    return pd.DataFrame({
        "ship_id": pd.array([r[0] for r in rows], dtype="string"),
        "time_utc": pd.to_datetime([None if r[1] is None else midnight + pd.Timedelta(seconds=r[1])
                                    for r in rows], utc=True),
        "latitude": pd.array([r[2] for r in rows], dtype="float64"), "longitude": -122.4,
        "reported_speed_kn": pd.array([r[3] for r in rows], dtype="float64"),
        "source_row": range(2, len(rows) + 2),
    })


def clean(*rows):
    before = table(*rows)
    untouched = before.copy()
    kept, report = clean_reports(before, speed_limit_kn=50)
    # True for every run: no report disappears uncounted, and the input is not changed.
    assert report.received == (report.missing_ship + report.missing_time + report.exact_repeat
                               + report.kept)
    assert (report.received, report.kept) == (len(before), len(kept))
    pd.testing.assert_frame_equal(before, untouched)
    return kept, report


def test_good_reports_pass_through_unchanged():
    kept, report = clean(("A", 0, 37.5, 10.0), ("A", 60, 37.6, 10.0), ("B", 0, 37.5, 0.0))
    assert list(kept["source_row"]) == [2, 3, 4]
    assert (report.same_time_different_place, report.reported_speed_above_limit) == (0, 0)


def test_missing_ship_is_removed_and_counted():
    kept, report = clean((None, 0, 37.5, 1.0), ("A", 0, 37.5, 1.0))
    assert (report.missing_ship, list(kept["source_row"])) == (1, [3])


def test_missing_time_is_removed_and_counted():
    kept, report = clean(("A", None, 37.5, 1.0), ("A", 0, 37.5, 1.0))
    assert (report.missing_time, list(kept["source_row"])) == (1, [3])


def test_a_report_missing_both_is_counted_once():
    _, report = clean((None, None, 37.5, 1.0))
    assert (report.missing_ship, report.missing_time) == (1, 0)


def test_exact_repeats_keep_the_first_copy():
    kept, report = clean(*[("A", 0, 37.5, 1.0)] * 3)
    assert (report.exact_repeat, list(kept["source_row"])) == (2, [2])


def test_similar_reports_are_not_repeats():
    # Same place at another time, and another ship at the same time and place.
    _, report = clean(("A", 0, 37.5, 1.0), ("A", 60, 37.5, 1.0), ("B", 0, 37.5, 1.0))
    assert (report.exact_repeat, report.kept) == (0, 3)


def test_same_time_in_two_places_is_kept_and_counted():
    _, report = clean(("A", 0, 37.5, 1.0), ("A", 0, 38.0, 1.0))
    assert (report.same_time_different_place, report.kept) == (2, 2)


def test_two_places_can_differ_in_longitude_only():
    before = table(("A", 0, 37.5, 1.0), ("A", 0, 37.5, 1.0)).assign(longitude=[-122.4, -122.3])
    _, report = clean_reports(before, speed_limit_kn=50)
    assert (report.exact_repeat, report.same_time_different_place) == (0, 2)


def test_a_repeat_is_not_also_counted_as_a_conflict():
    _, report = clean(("A", 0, 37.5, 1.0), ("A", 0, 37.5, 1.0))
    assert (report.exact_repeat, report.same_time_different_place) == (1, 0)


def test_only_speeds_above_the_limit_are_counted_and_all_are_kept():
    _, report = clean(("A", 0, 37.5, 50.0), ("A", 60, 37.5, 50.1), ("A", 120, 37.5, None))
    assert (report.reported_speed_above_limit, report.kept) == (1, 3)


def test_a_large_jump_is_never_removed():
    # Finding this is the speed rule's job. Cleaning must not hide it.
    kept, _ = clean(("A", 0, 37.5, 1.0), ("A", 60, 38.1, 1.0), ("A", 120, 37.5, 1.0))
    assert len(kept) == 3


def test_result_is_in_ship_and_time_order():
    kept, _ = clean(("B", 60, 37.5, 1.0), ("A", 60, 37.5, 1.0), ("A", 0, 37.5, 1.0))
    assert list(kept["source_row"]) == [4, 3, 2]


def test_no_reports_is_fine():
    _, report = clean()
    assert (report.received, report.kept) == (0, 0)
