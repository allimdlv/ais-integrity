"""Tests for the hand-check sheet. Every ship is made up."""

import csv

import pytest

from helpers import CONFIG, day_with_one_moved_point, noaa_row, write_day

from ais_integrity.score.hand_check import SHEET_SIZE, main, pick_flags


def alerts(count):
    return [{"alert_id": f"r1-{n:06d}"} for n in range(1, count + 1)]


def test_all_flags_are_picked_when_there_are_few_and_fifty_when_there_are_many():
    assert pick_flags(alerts(7), seed=1) == alerts(7)
    many = pick_flags(alerts(500), seed=1)
    assert len({a["alert_id"] for a in many}) == SHEET_SIZE == 50
    assert many == pick_flags(alerts(500), seed=1) != pick_flags(alerts(500), seed=2)


@pytest.fixture
def run(tmp_path, capsys):
    path = day_with_one_moved_point(tmp_path)

    def run():
        code = main([str(path), "--config", str(CONFIG), "--data", str(tmp_path / "data")])
        return code, capsys.readouterr().out
    run.sheet = tmp_path / "data/review/hand-check-2025-06-11.csv"
    return run


def fill(sheet, *verdicts, encoding="utf-8"):
    rows = list(csv.DictReader(sheet.open()))
    for row, verdict in zip(rows, verdicts, strict=True):
        row["verdict"] = verdict
    with sheet.open("w", encoding=encoding, newline="") as f:
        writer = csv.DictWriter(f, rows[0])
        writer.writeheader()
        writer.writerows(rows)


def test_a_new_sheet_has_no_verdicts_and_no_hints(run):
    run()
    rows = list(csv.DictReader(run.sheet.open()))
    assert [row["verdict"] for row in rows] == ["", ""]
    assert "confidence" not in rows[0]
    assert "999000001" not in run.sheet.read_text()


def test_verdicts_are_counted_and_the_sheet_is_never_overwritten(run):
    run()
    fill(run.sheet, " Wrong", "can’t tell", encoding="utf-8-sig")  # as a spreadsheet saves it
    before = run.sheet.read_bytes()
    _, out = run()
    assert run.sheet.read_bytes() == before
    counts = dict(line.strip().split(":") for line in out.splitlines()[1:])
    assert {name: int(n) for name, n in counts.items()} == {
        "wrong": 1, "false alarm": 0, "can't tell": 1, "not checked": 0}


@pytest.mark.parametrize("damage, message", [
    (lambda sheet: fill(sheet, "yes", ""), "must be one of"),
    (lambda sheet: sheet.write_text(sheet.read_text().replace("r1-000001", "r1-000009")),
     "does not match"),
    (lambda sheet: sheet.write_bytes(b"\xff\xfe\x00"), "cannot read"),
    (lambda sheet: sheet.write_text(""), "does not match"),
])
def test_a_damaged_sheet_is_explained(run, capsys, damage, message):
    run()
    damage(run.sheet)
    with pytest.raises(SystemExit) as stop:
        run()
    assert stop.value.code == 1
    assert message in capsys.readouterr().err


def test_a_day_without_flags_makes_no_sheet(tmp_path, capsys):
    path = write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5))
    assert main([str(path), "--config", str(CONFIG), "--data", str(tmp_path / "data")]) == 0
    assert "no flags" in capsys.readouterr().out
    assert not (tmp_path / "data/review").exists()
