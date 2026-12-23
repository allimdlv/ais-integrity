"""Tests for the scoring and the ais-score command. Every ship is made up."""

import json

import pandas as pd
import pytest
import yaml
import zstandard

from helpers import CONFIG, noaa_row, write_day

from ais_integrity.pipeline import analyze_day
from ais_integrity.rules.impossible_speed import flag_pairs, measure_pairs
from ais_integrity.score import (ALREADY_FLAGGED, CAUGHT, NOT_JUDGED, TOO_SLOW, mark_outcomes,
                                 score_day)
from ais_integrity.score.command import main
from ais_integrity.settings import load_settings

MILE = 1 / 60  # degrees of latitude


def outcomes(rows, planted_row, moved_to, limit=50):
    """rows: seconds and miles north. The report at planted_row is moved. Returns its outcome."""
    midnight = pd.Timestamp("2025-06-11", tz="UTC")
    reports = pd.DataFrame({
        "ship_id": pd.array(["A"] * len(rows), dtype="string"),
        "time_utc": [midnight + pd.Timedelta(seconds=s) for s, _ in rows],
        "latitude": [37.5 + miles * MILE for _, miles in rows], "longitude": -122.4,
        "reported_speed_kn": 10.0, "source_file": "made-up", "source_row": range(len(rows))})
    altered = reports.copy()
    altered.loc[planted_row, "latitude"] = 37.5 + moved_to * MILE
    key = pd.DataFrame({"source_row": [planted_row]})
    marked = mark_outcomes(key, measure_pairs(altered, 10),
                           flag_pairs(measure_pairs(reports, 10), limit), limit)
    return marked["outcome"][0], marked["needed_speed_kn"][0]


def test_a_large_jump_is_caught():
    outcome, needed = outcomes([(0, 0), (60, 0), (120, 0)], 1, moved_to=5)
    assert (outcome, needed) == (CAUGHT, pytest.approx(300, rel=0.005))


def test_a_small_jump_is_missed_because_it_is_too_slow():
    outcome, needed = outcomes([(0, 0), (60, 0), (120, 0)], 1, moved_to=0.5)
    assert (outcome, needed) == (TOO_SLOW, pytest.approx(30, rel=0.005))


def test_one_close_neighbour_is_enough_to_catch_a_jump():
    outcome, _ = outcomes([(0, 0), (3600, 0), (3660, 0)], 1, moved_to=5)
    assert outcome == CAUGHT


def test_a_jump_with_no_close_neighbour_is_not_judged():
    assert outcomes([(0, 0), (3600, 0), (7200, 0)], 1, moved_to=20)[0] == NOT_JUDGED
    assert outcomes([(0, 0)], 0, moved_to=20)[0] == NOT_JUDGED  # the only report of its ship


def test_a_report_that_was_already_flagged_is_left_out():
    # Without this, the rule would get credit for something it flagged anyway.
    outcome, _ = outcomes([(0, 0), (60, 9), (120, 0)], 1, moved_to=5)
    assert outcome == ALREADY_FLAGGED


def test_a_flag_elsewhere_does_not_count_as_catching_the_jump():
    outcome, _ = outcomes([(0, 0), (60, 0), (120, 0), (180, 0), (240, 9)], 1, moved_to=0.1)
    assert outcome == TOO_SLOW


# --- A whole day ------------------------------------------------------------------------------

@pytest.fixture
def day_file(tmp_path):
    """Two ships for five hours, a report a minute: one sails, one lies still."""
    rows = []
    for minute in range(300):
        time = f"{minute // 60:02d}:{minute % 60:02d}:00"
        rows.append(noaa_row("999000001", time, round(37.5 + minute * 0.0015, 5)))
        rows.append(noaa_row("999000002", time, 37.8, speed="0.0"))
    return write_day(tmp_path, *rows)


@pytest.fixture
def config(tmp_path):
    def write(**changes):
        data = yaml.safe_load(CONFIG.read_text())
        data["planting"]["jumps_per_size"] = 5
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(data | changes))
        return path
    return write


def test_counts_add_up_and_a_higher_limit_never_catches_more(day_file, config):
    settings = load_settings(config())
    day = analyze_day(day_file, settings)
    scores = score_day(day, settings, [10, 50, 500])
    for score in scores:
        assert score.by_size[[CAUGHT, TOO_SLOW, NOT_JUDGED, ALREADY_FLAGGED]].sum(axis=1).eq(5).all()
        assert (score.ships, len(score.planted)) == (2, 7 * 2 * 5)
    caught = [score.by_size[CAUGHT].sum() for score in scores]
    assert caught[0] > caught[1] > caught[2]
    # At one report a minute, 50 knots is 0.83 nautical miles.
    share = scores[1].by_size.set_index(["jump_nm", "group"])["share_caught"]
    assert share[0.5, "still"] == 0 and share[1, "still"] == 1


def run(day_file, config_path, tmp_path, *more):
    return main([str(day_file), "--config", str(config_path), "--data", str(tmp_path / "data"),
                 *more])


def test_a_second_run_gives_exactly_the_same_files(day_file, config, tmp_path, capsys):
    saved = []
    for _ in range(2):
        assert run(day_file, config(), tmp_path) == 0
        saved.append([p.read_bytes() for p in sorted((tmp_path / "data").rglob("*.*"))])
    assert saved[0] == saved[1] and len(saved[0]) == 2
    out = capsys.readouterr().out
    assert "Jump (nm)" in out and "999000" not in out


def test_the_result_holds_no_ship_ids_and_the_key_is_private(day_file, config, tmp_path):
    run(day_file, config(), tmp_path)
    result = (tmp_path / "data/results/score-2025-06-11.json").read_text()
    assert "999000" not in result and "NaN" not in result
    assert json.loads(result)["untouched_data"]["flags"] == 0
    key = tmp_path / "data/private/answer-key-2025-06-11.csv"
    assert "999000001" in key.read_text()
    assert key.stat().st_mode & 0o077 == 0  # nobody else on this computer can read it


def test_comparing_limits_saves_nothing(day_file, config, tmp_path, capsys):
    assert run(day_file, config(), tmp_path, "--limits", "40", "60") == 0
    assert not (tmp_path / "data").exists()
    assert "Limit" in capsys.readouterr().out


# --- The final test ---------------------------------------------------------------------------

def as_final(day_file, tmp_path):
    """The made-up day, renamed and with its dates changed to those of the final day."""
    text = zstandard.ZstdDecompressor().decompressobj().decompress(day_file.read_bytes())
    path = tmp_path / "ais-2025-10-15.csv.zst"
    path.write_bytes(zstandard.ZstdCompressor().compress(
        text.replace(b"2025-06-11", b"2025-10-15")))
    return path


def refused(capsys, *args):
    with pytest.raises(SystemExit) as stop:
        run(*args)
    assert stop.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""  # a refused run must not show any number
    return captured.err


def test_the_final_test_waits_for_the_lock(day_file, config, tmp_path, capsys):
    final = as_final(day_file, tmp_path)
    assert "stays closed" in refused(capsys, final, config(), tmp_path)


def test_the_final_test_counts_once(day_file, config, tmp_path, capsys):
    final = as_final(day_file, tmp_path)
    assert run(final, config(limit_locked=True), tmp_path) == 0
    assert run(final, config(limit_locked=True), tmp_path) == 0  # repeating it is fine
    capsys.readouterr()
    again = refused(capsys, final, config(limit_locked=True, speed_limit_knots=45), tmp_path)
    assert "already run" in again
    limits = refused(capsys, final, config(limit_locked=True), tmp_path, "--limits", "40")
    assert "can't be compared" in limits


@pytest.mark.parametrize("limit", ["0", "-5", "nan", "inf"])
def test_limits_that_make_no_sense_are_refused(day_file, config, tmp_path, capsys, limit):
    assert "above 0" in refused(capsys, day_file, config(), tmp_path, "--limits", limit)
