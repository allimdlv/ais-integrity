"""Made-up ships, and the faults planted in their reports.

Positions are in nautical miles east (x) and north (y) of a point in the middle of San Francisco
Bay. The coast is real. Every ship, track and report is made up.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

import pandas as pd

MIDDLE_LATITUDE, MIDDLE_LONGITUDE = 37.82, -122.41
START = pd.Timestamp("2031-01-01T14:00:00Z")  # a date that can't be a real NOAA file
LENGTH_S = 960  # each simulation covers 16 minutes
SILENCE_S = 610  # just over the longest gap that the rule judges


@dataclass(frozen=True)
class Ship:
    ref: str
    kind: str
    knots: float
    size: int  # how large to draw it
    path: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Fault:
    """One thing that goes wrong. `report` says where in the ship's reports it starts."""

    kind: str  # jump, drift, clock, twin, silence, backwards or stuck
    ship: str
    report: int
    distance_nm: float = 0
    direction: float = 0  # degrees, 0 is north
    seconds: int = 0  # only for a wrong clock


@dataclass(frozen=True)
class Scenario:
    key: str
    name: str
    group: str
    about: str
    ships: tuple[Ship, ...]
    faults: tuple[Fault, ...] = ()


TANKER = Ship("ship-0101", "Tanker", 11, 15, ((-4.8, -0.2), (-2.6, -0.15), (0.6, -0.3)))
FERRY = Ship("ship-0102", "Ferry", 34, 11, ((0.4, 5.6), (0.5, 0.6), (1.2, -0.9), (2.0, -4.2)))
CARGO = Ship("ship-0103", "Cargo ship", 14, 14, ((3.1, -1.5), (1.5, -1.35), (0.3, 0.6), (0.1, 3)))
TUG = Ship("ship-0104", "Tug", 7, 9, ((2.9, 3.2), (1.0, 2.7)))
FLEET = (TANKER, FERRY, CARGO, TUG)
SPRINTER = Ship("ship-0105", "Fast boat", 56, 8, ((-2.9, 1.2), (0.0, 1.3)))
# Gentle turns only: cutting a sharp corner would hide part of the distance from the rule.
RACER = Ship("ship-0105", "Fast boat", 56, 8, (
    (-6.8, -0.5), (-3.4, -0.2), (-1.0, 1.1), (0.8, 2.0), (1.4, 3.6), (0.7, 5.4)))

OWN = "own"  # the scenario that starts without a fault, for the reader to add one
OWN_REPORT = 5  # the report of each ship that the reader can move
REACH_NM = 10  # how far from the middle of the map it can be moved

SCENARIOS = {s.key: s for s in (
    Scenario(OWN, "Fake a position", "Your turn",
             "Drag a ship to fake one of its reports. Does the rule notice?", FLEET),
    Scenario("harbor", "Busy harbor", "Mixed",
             "Four faults, and one ship that only looks wrong. What gets through?",
             (*FLEET, SPRINTER), (
                 Fault("jump", CARGO.ref, 4, 3, 20), Fault("clock", FERRY.ref, 6, seconds=-30),
                 Fault("jump", TUG.ref, 8, 0.4, 0), Fault("drift", TANKER.ref, 6, 1.4, 170))),
    Scenario("big-jump", "Big jump", "Wrong position",
             "One report puts the tanker 4 nautical miles away.", FLEET,
             (Fault("jump", TANKER.ref, 5, 4, 70),)),
    Scenario("small-jump", "Small jump", "Wrong position",
             "A half-mile error. Is it too small for the speed limit?", FLEET,
             (Fault("jump", CARGO.ref, 5, 0.5, 180),)),
    Scenario("drift", "Slow drift", "Wrong position",
             "The position slides off course, a little at a time.", FLEET,
             (Fault("drift", CARGO.ref, 4, 2.2, 170),)),
    Scenario("same-second", "Same second", "Wrong position",
             "One ID is in two places at the same second.", FLEET,
             (Fault("twin", TUG.ref, 5, 0.3, 30),)),
    Scenario("silence", "Long silence", "Wrong position",
             "A ship goes quiet for over 10 minutes and comes back somewhere else.", FLEET,
             (Fault("silence", TANKER.ref, 2, 3.5, 60),)),
    Scenario("backwards", "Moves backwards", "Wrong position",
             "The position turns around, but the ship didn't.", FLEET,
             (Fault("backwards", CARGO.ref, 4),)),
    Scenario("stuck", "Stuck position", "Wrong position",
             "The ship keeps moving, but its position stops changing.", FLEET,
             (Fault("stuck", TANKER.ref, 4),)),
    Scenario("clock", "Wrong clock", "Wrong time",
             "The position is right, but one report has the wrong time.", FLEET,
             (Fault("clock", FERRY.ref, 5, seconds=-35),)),
    Scenario("fast-boat", "Fast boat", "Nothing wrong",
             "A boat that really does 56 knots.", (*FLEET, RACER)),
)}


def fake_position(ref: str, x: float, y: float) -> Scenario:
    """The reader's own scenario: one report of one ship, moved to x, y.

    Raises ValueError if there is no such ship or the place is off the map.
    """
    own = SCENARIOS[OWN]
    if ref not in {ship.ref for ship in own.ships}:
        raise ValueError(f"unknown ship: {ref}")
    if not (abs(x) <= REACH_NM and abs(y) <= REACH_NM):  # also refuses "not a number"
        raise ValueError(f"off the map: {x}, {y}")
    report = make_reports(own).query("ship_id == @ref").iloc[OWN_REPORT]
    east, north = x - report["true_x"], y - report["true_y"]
    distance = round(math.hypot(east, north), 2)
    if not distance:
        return own  # put back where it was
    direction = math.degrees(math.atan2(east, north))
    return replace(own, faults=(Fault("jump", ref, OWN_REPORT, distance, direction),))


def place_at(ship: Ship, seconds: float) -> tuple[float, float, float, bool]:
    """Where the ship really is: x, y, its heading in degrees, and whether it has arrived."""
    left = ship.knots * max(0, seconds) / 3600
    for (x1, y1), (x2, y2) in zip(ship.path, ship.path[1:]):
        length = math.dist((x1, y1), (x2, y2))
        heading = math.degrees(math.atan2(x2 - x1, y2 - y1))
        if left < length:
            part = left / length
            return x1 + (x2 - x1) * part, y1 + (y2 - y1) * part, heading, False
        left -= length
    return x2, y2, heading, True


def to_degrees(x: float, y: float) -> tuple[float, float]:
    """Latitude and longitude, rounded to 5 decimals like the NOAA files."""
    shrink = math.cos(math.radians(MIDDLE_LATITUDE))  # a degree east is shorter than one north
    return round(MIDDLE_LATITUDE + y / 60, 5), round(MIDDLE_LONGITUDE + x / 60 / shrink, 5)


def to_map(latitude, longitude):
    """The reverse of to_degrees, for numbers or for whole columns: x and y in nautical miles."""
    shrink = math.cos(math.radians(MIDDLE_LATITUDE))
    return (longitude - MIDDLE_LONGITUDE) * 60 * shrink, (latitude - MIDDLE_LATITUDE) * 60


def make_reports(scenario: Scenario) -> pd.DataFrame:
    """Every report the ships send, in the common record, plus the answer key.

    The answer key is three extra columns: `faults` holds the numbers of the faults that changed
    the report, and `true_x` and `true_y` say where the ship really was.
    """
    rows = []
    for number, ship in enumerate(scenario.ships):
        rows += _reports_of(ship, number, scenario.faults)
    reports = pd.DataFrame(rows)
    places = [to_degrees(x, y) for x, y in zip(reports["x"], reports["y"])]
    reports["latitude"], reports["longitude"] = zip(*places)
    reports["time_utc"] = START + pd.to_timedelta(reports["second"], unit="s")
    reports["source_file"] = "simulation"
    reports["source_row"] = range(1, len(reports) + 1)
    return reports


def _reports_of(ship: Ship, number: int, faults: tuple[Fault, ...]) -> list[dict]:
    # A fixed seed for each ship, so that a scenario is the same every time.
    clock = random.Random(71 + number)
    rows, second = [], 4 + number * 13
    while second <= LENGTH_S:
        x, y, _, arrived = place_at(ship, second)
        rows.append({"ship_id": ship.ref, "sent": second, "second": second, "x": x, "y": y,
                     "true_x": x, "true_y": y, "reported_speed_kn": 0.0 if arrived else ship.knots,
                     "faults": ()})
        second += 60 + clock.randrange(14)
    for index, fault in enumerate(faults):
        if fault.ship == ship.ref:
            rows = _plant(rows, index, fault)
    return rows


def _plant(rows: list[dict], index: int, fault: Fault) -> list[dict]:
    """Return the ship's reports with one fault planted in them."""
    first = rows[fault.report]
    before, after = rows[:fault.report], rows[fault.report + 1:]
    east = fault.distance_nm * math.sin(math.radians(fault.direction))
    north = fault.distance_nm * math.cos(math.radians(fault.direction))

    def changed(row: dict, **values) -> dict:
        return {**row, **values, "faults": (*row["faults"], index)}

    def moved(row: dict, part: float = 1) -> dict:
        return changed(row, x=row["x"] + east * part, y=row["y"] + north * part)

    match fault.kind:
        case "jump":
            return [*before, moved(first), *after]
        case "clock":
            return [*before, changed(first, second=first["second"] + fault.seconds), *after]
        case "twin":
            return [*before, first, moved(first), *after]
        case "drift":
            late = [first, *after]
            return [*before, *(moved(row, n / len(late)) for n, row in enumerate(late, start=1))]
        case "silence":
            return [*before, first, *(moved(row) for row in after
                                      if row["sent"] > first["sent"] + SILENCE_S)]
        case "backwards":
            return [*before, first, *(changed(row, x=2 * first["x"] - row["x"],
                                              y=2 * first["y"] - row["y"]) for row in after)]
        case "stuck":
            return [*before, first, *(changed(row, x=first["x"], y=first["y"]) for row in after)]
    raise ValueError(f"unknown fault: {fault.kind}")
