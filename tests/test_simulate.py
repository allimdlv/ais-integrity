"""Tests for the simulation. Every ship is made up, and the real speed rule does the testing."""

import json
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest

from helpers import CONFIG

from ais_integrity.app import rules, simulation
from ais_integrity.settings import load_settings
from ais_integrity.simulate import SCENARIOS, Fault, make_reports, run_scenario
from ais_integrity.simulate.earth import to_kml
from ais_integrity.simulate.run import CAUGHT, FALSE_ALARM, MISSED, describe
from ais_integrity.simulate.scenarios import FLEET, LENGTH_S, OWN_REPORT, TANKER, Scenario, fake_position, place_at

SETTINGS = load_settings(CONFIG)


def results(key, limit=45):
    return [finding.result for finding in run_scenario(SCENARIOS[key], limit, 10).findings]


@pytest.mark.parametrize("key, expected", [
    ("harbor", [CAUGHT, CAUGHT, MISSED, MISSED, FALSE_ALARM]), ("big-jump", [CAUGHT]),
    ("small-jump", [MISSED]), ("drift", [MISSED]), ("same-second", [CAUGHT]),
    ("silence", [MISSED]), ("backwards", [MISSED]), ("stuck", [MISSED]), ("clock", [CAUGHT]),
    ("fast-boat", [FALSE_ALARM]), ("own", [])])
def test_each_simulation_ends_as_its_page_says(key, expected):
    assert results(key) == expected


def test_every_simulation_is_checked_above():
    checked = test_each_simulation_ends_as_its_page_says.pytestmark[0].args[1]
    assert {key for key, _ in checked} == set(SCENARIOS)


def test_the_examples_on_the_rules_page_are_true():
    wanted = {"Catches": CAUGHT, "Misses": MISSED, "Wrongly flags": FALSE_ALARM}
    for word, key in rules.EXAMPLES.items():
        assert set(results(key)) == {wanted[word]}


def test_a_lower_limit_catches_more_and_a_higher_one_less():
    assert results("small-jump", limit=30) == [CAUGHT, *[FALSE_ALARM] * (
        len(results("small-jump", limit=30)) - 1)]
    assert FALSE_ALARM in results("small-jump", limit=30)  # the ferry does 34 knots
    assert results("fast-boat", limit=60) == []


def test_without_faults_only_the_fast_boat_is_flagged():
    calm = Scenario("calm", "", "", "", FLEET)
    assert run_scenario(calm, 45, 10).findings == []
    assert (make_reports(calm)["faults"].str.len() == 0).all()


def test_the_rule_never_sees_the_answer_key(monkeypatch):
    seen = []
    real = run_scenario.__globals__["measure_pairs"]
    monkeypatch.setitem(run_scenario.__globals__, "measure_pairs",
                        lambda reports, gap: seen.extend(reports.columns) or real(reports, gap))
    run_scenario(SCENARIOS["harbor"], 45, 10)
    assert seen and not {"faults", "true_x", "true_y", "x", "y"} & set(seen)


def test_a_simulation_is_the_same_every_time():
    assert make_reports(SCENARIOS["harbor"]).equals(make_reports(SCENARIOS["harbor"]))


def on_land(x, y):
    """Count the coastlines crossed going east from a point. An odd number means land."""
    crossed = 0
    for ring in (ring for shape in simulation.land() for ring in shape):
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                crossed += 1
    return crossed % 2 == 1


def test_no_ship_really_sails_over_land():
    assert on_land(-1.5, -2)  # San Francisco
    ships = {ship for scenario in SCENARIOS.values() for ship in scenario.ships}
    for ship in ships:
        for second in range(0, LENGTH_S + 1, 10):
            assert not on_land(*place_at(ship, second)[:2]), (ship.kind, second)


def test_an_unknown_fault_is_refused():
    fault = Fault("typo", TANKER.ref, 3)
    with pytest.raises(ValueError, match="typo"):
        make_reports(Scenario("x", "", "", "", FLEET, (fault,)))
    with pytest.raises(ValueError, match="typo"):
        describe(fault)


# --- What the player is given --------------------------------------------------------------

@pytest.mark.parametrize("key", SCENARIOS)
def test_the_player_gets_the_same_answers_as_the_rule(key):
    data = simulation.player_data(SCENARIOS[key], SETTINGS)
    json.dumps(data, allow_nan=False)  # a missing value must arrive as null, not as NaN
    for step in data["steps"]:
        flagged = step["speed"] is not None and step["speed"] > data["limit"]
        assert (step["verdict"] == "flagged") == flagged
    times = [step["time"] for step in data["steps"]]
    assert times == sorted(times)


def test_events_do_not_give_away_whether_the_rule_was_right():
    data = simulation.player_data(SCENARIOS["harbor"], SETTINGS)
    assert len(data["events"]) == 3
    assert all(set(event) == {"step", "title", "detail"} for event in data["events"])


def test_trying_another_limit_never_looks_like_the_projects_own():
    own = simulation.player_data(SCENARIOS["harbor"], SETTINGS)
    tried = simulation.player_data(SCENARIOS["harbor"], SETTINGS, 60.0)
    assert "not locked yet" in own["limit_note"]
    assert "The project's limit is 45 knots" in tried["limit_note"]
    locked = simulation.player_data(SCENARIOS["harbor"], replace(SETTINGS, limit_locked=True))
    assert "It is locked" in locked["limit_note"]


@pytest.mark.parametrize("choice, expected", [
    ({"scenario": "drift", "limit": 60}, {"scenario": "drift", "limit": 60}),
    ({"scenario": "drift", "limit": 9999}, {"scenario": "drift", "limit": 150}),
    ({"scenario": "nope", "limit": 60}, None), (None, None)])
def test_a_choice_from_the_browser_is_checked(monkeypatch, choice, expected):
    state = {"player": {"choice": choice}}
    monkeypatch.setattr(simulation.st, "session_state", state)
    simulation._changed()
    assert state.get("simulation") == (expected and {**expected, "faked": None})


KML = "{http://www.opengis.net/kml/2.2}"


@pytest.mark.parametrize("key", SCENARIOS)
def test_the_google_earth_file_shows_every_report_where_it_was(key):
    run = run_scenario(SCENARIOS[key], 45, 10)
    marks = list(ET.fromstring(to_kml(SCENARIOS[key], run, 45)).iter(f"{KML}Placemark"))
    points = {(mark.find(f"{KML}styleUrl").text, mark.find(f"{KML}Point/{KML}coordinates").text)
              for mark in marks if mark.find(f"{KML}Point") is not None}
    for step in run.steps.itertuples():
        style = "#flagged" if step.verdict == "flagged" else "#passed"
        assert (style, f"{step.longitude:.5f},{step.latitude:.5f}") in points  # longitude first
    moved = sum((step.x, step.y) != (step.true_x, step.true_y) for step in run.steps.itertuples())
    assert sum(mark.find(f"{KML}styleUrl").text == "#truth" for mark in marks) == 2 * moved


def test_the_google_earth_file_says_the_ships_are_made_up():
    text = to_kml(SCENARIOS["harbor"], run_scenario(SCENARIOS["harbor"], 45, 10), 45)
    assert "Busy harbor (made-up ships)" in text and "No real ship is shown" in text


def test_only_the_simple_map_works_offline_and_it_comes_first():
    simple, *online = simulation.player_data(SCENARIOS["harbor"], SETTINGS)["backgrounds"]
    assert "url" not in simple
    for background in online:
        assert background["url"].startswith("https://") and ".gov/" in background["url"]


def true_place(ref):
    reports = make_reports(SCENARIOS["own"]).query("ship_id == @ref")
    return reports.iloc[OWN_REPORT][["true_x", "true_y"]]


@pytest.mark.parametrize("east, north, expected", [
    (0.3, 0.2, MISSED), (3, 2, CAUGHT), (0, -4, CAUGHT)])
def test_a_faked_position_is_moved_where_the_reader_put_it_and_tested(east, north, expected):
    x, y = true_place(TANKER.ref)
    faked = fake_position(TANKER.ref, x + east, y + north)
    steps = run_scenario(faked, 45, 10).steps
    moved = steps[(steps["x"] != steps["true_x"]) | (steps["y"] != steps["true_y"])]
    assert len(moved) == 1 and moved["ship_id"].item() == TANKER.ref
    assert (moved["x"].item(), moved["y"].item()) == pytest.approx((x + east, y + north), abs=0.01)
    assert [f.result for f in run_scenario(faked, 45, 10).findings] == [expected]
    own = simulation.player_data(faked, SETTINGS)["own"]
    assert own["moved"] == TANKER.ref and own["reports"][TANKER.ref]["step"] == moved.index.item()


def test_a_position_put_back_is_no_longer_fake():
    assert fake_position(TANKER.ref, *true_place(TANKER.ref)).faults == ()


@pytest.mark.parametrize("fake", [
    {"ship": "nobody", "x": 0, "y": 0}, {"ship": TANKER.ref, "x": 99, "y": 0},
    {"ship": TANKER.ref, "x": "nan", "y": 0}, {"ship": TANKER.ref, "x": 0, "y": float("inf")},
    {"ship": TANKER.ref, "x": None, "y": 0}, {"ship": TANKER.ref}, {"ship": [], "x": 0, "y": 0},
    "text", 7])
def test_a_fake_that_makes_no_sense_is_ignored(monkeypatch, fake):
    choice = {"scenario": "own", "limit": 45, "fake": fake}
    state = {"player": {"choice": choice}}
    monkeypatch.setattr(simulation.st, "session_state", state)
    simulation._changed()
    assert state["simulation"]["faked"] is None


def test_a_fake_only_counts_in_the_readers_own_simulation(monkeypatch):
    x, y = true_place(TANKER.ref)
    fake = {"ship": TANKER.ref, "x": x + 3, "y": y}
    for key, kept in (("own", True), ("harbor", False)):
        state = {"player": {"choice": {"scenario": key, "limit": 45, "fake": fake}}}
        monkeypatch.setattr(simulation.st, "session_state", state)
        simulation._changed()
        assert (state["simulation"]["faked"] is not None) == kept
