"""Tests for replaying flagged events. Every ship is made up."""

import json

import pytest

from helpers import CONFIG, day_with_one_moved_point, noaa_row, write_day

from ais_integrity.app import replay
from ais_integrity.app.data import Source, load_day
from ais_integrity.settings import load_settings
from ais_integrity.simulate.scenarios import to_degrees, to_map


@pytest.fixture
def load(tmp_path):
    def run(path):
        return load_day(Source(str(path), 0.0, str(tmp_path), load_settings(CONFIG)))
    return run


def one_event(day):
    menu = replay.event_menu(day)
    return replay.replay_data(day, int(menu[0]["key"]), menu)


def test_the_replay_shows_the_same_flags_as_the_day(load, tmp_path):
    day = load(day_with_one_moved_point(tmp_path))
    data = one_event(day)
    flagged = [step for step in data["steps"] if step["verdict"] == "flagged"]
    assert [step["speed"] for step in flagged] == pytest.approx(list(day.flags["speed_kn"]))
    assert len(data["events"]) == 1  # the jump away and the jump back


def test_a_real_event_is_never_called_caught_or_missed(load, tmp_path):
    data = one_event(load(day_with_one_moved_point(tmp_path)))
    assert data["real"] and data["findings"] == [] and data["totals"] == []
    assert all(step["really"] is None for step in data["steps"])
    assert "no answer key" in data["note"] and "GPS interference" in data["note"]
    assert data["limits"] is None  # another limit would not be the project's result


def test_no_real_id_reaches_the_player(load, tmp_path):
    text = json.dumps(one_event(load(day_with_one_moved_point(tmp_path))), allow_nan=False)
    assert "999000001" not in text and "TEST SHIP" not in text


def test_a_ship_waits_and_jumps_over_a_flagged_pair(load, tmp_path):
    data = one_event(load(day_with_one_moved_point(tmp_path)))
    ship, steps = data["ships"][0], [s for s in data["steps"] if s["ship"] == data["ships"][0]["ref"]]
    heights = {round(point[1], 2) for point in ship["track"]}
    away = steps[2]["y"]
    assert steps[2]["verdict"] == "flagged" and round(away, 2) in heights
    assert not any(steps[1]["y"] + 0.5 < height < away - 0.5 for height in heights)


def test_a_missing_reported_speed_stays_missing(load, tmp_path):
    day = load(write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.80, speed=""),
                         noaa_row("999000001", "00:01:00", 37.90, speed="")))
    assert [step["reported"] for step in one_event(day)["steps"]] == [None, None]


def test_only_moving_ships_in_view_are_added_to_compare(load, tmp_path):
    rows = []
    for minute in range(5):
        time = f"00:0{minute}:00"
        rows += [noaa_row("999000001", time, 37.90 if minute == 2 else 37.80 + minute / 1000),
                 noaa_row("999000002", time, 37.82 + minute / 200, -122.41),  # moving
                 noaa_row("999000003", time, 37.82, -122.42),  # still
                 noaa_row("999000004", time, 37.45 + minute / 200, -122.1)]  # far away
    day = load(write_day(tmp_path, *rows))
    data = one_event(day)
    assert len(data["ships"]) == 2
    shown = next(s for s in data["steps"] if s["ship"] == data["ships"][1]["ref"])
    assert to_degrees(shown["x"], shown["y"]) == pytest.approx((37.82, -122.41))


def test_the_highest_confidence_comes_first(load, tmp_path):
    rows = [noaa_row("999000001", "00:00:00", 37.80, speed="40"),
            noaa_row("999000001", "00:01:00", 37.8135, speed="40"),  # 49 knots, reported 40
            noaa_row("999000002", "05:00:00", 37.60), noaa_row("999000002", "05:01:00", 37.90)]
    menu = replay.event_menu(load(write_day(tmp_path, *rows)))
    assert [event["group"] for event in menu] == ["High confidence", "Low confidence"]
    assert [event["name"][:5] for event in menu] == ["05:00", "00:00"]


def test_map_places_and_degrees_agree():
    assert to_map(*to_degrees(3.5, -2.25)) == pytest.approx((3.5, -2.25), abs=0.001)


@pytest.mark.parametrize("choice", [None, {}, {"scenario": "99"}, {"scenario": ["1"]}, "1"])
def test_a_choice_that_does_not_exist_shows_the_first_event(load, tmp_path, monkeypatch, choice):
    day, shown = load(day_with_one_moved_point(tmp_path)), []
    monkeypatch.setattr(replay.st, "session_state", {"replay": {"choice": choice}})
    monkeypatch.setattr(replay, "play", lambda key, data, on_change: shown.append(data["scenario"]))
    replay._changed()
    replay.page(day)
    assert shown == ["1"]
