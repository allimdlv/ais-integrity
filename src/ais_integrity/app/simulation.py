"""The simulation page. Python tests the reports, and the player in player/ draws the answers."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache
from pathlib import Path

import pandas as pd
import streamlit as st

from ais_integrity.rules.impossible_speed import round_speed
from ais_integrity.settings import Settings
from ais_integrity.simulate import SCENARIOS, Run, Scenario, run_scenario
from ais_integrity.simulate.earth import to_kml
from ais_integrity.simulate.run import CAUGHT, FALSE_ALARM, MISSED
from ais_integrity.simulate.scenarios import (LENGTH_S, MIDDLE_LATITUDE, MIDDLE_LONGITUDE, OWN,
                                              OWN_REPORT, REACH_NM, START, fake_position,
                                              place_at)

PLAYER = Path(__file__).with_name("player")
FIRST = "harbor"
LIMITS = (5, 150)  # knots, the lowest and highest limit to try
TRACK_EVERY_S = 4
PACE = 40  # simulated seconds that pass in one second
VIEW = {"x": -0.7, "y": 0.7, "width": 11.4, "height": 9.8}  # what the map shows, nautical miles

# What can lie under the ships. The simple coast comes with the app. The other two are public US
# government maps, loaded from the internet only when the reader picks them. `url` is where the
# square map tiles are. `sharper` asks for more detail than the screen needs, `most` is the most
# detail there is, and `less` is there because NOAA counts zoom from 2.
BACKGROUNDS = [
    {"key": "simple", "name": "Simple", "credit": "real coast"},
    {"key": "aerial", "name": "Aerial", "credit": "photo: USGS, USDA", "sharper": 0, "most": 16, "less": 0,
     "url": "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/"},
    {"key": "chart", "name": "Chart", "credit": "NOAA chart, not for navigation",
     "sharper": 1, "most": 16, "less": 2, "url": "https://gis.charttools.noaa.gov/arcgis/rest/services/"
                                   "MarineChart_Services/NOAACharts/MapServer/tile/"},
]

# The page fills the window, so it needs none of the usual space around it.
FULL_PAGE = """<style>
[data-testid="stMainBlockContainer"] { padding: 3.75rem 0 0; max-width: none; }
</style>"""

_player = st.components.v2.component(
    "simulation_player", html=(PLAYER / "player.html").read_text(encoding="utf-8"),
    css=(PLAYER / "player.css").read_text(encoding="utf-8"),
    js=(PLAYER / "player.js").read_text(encoding="utf-8"))


def choose(scenario: str, limit: float | None = None, faked: Scenario | None = None) -> None:
    """Remember what to simulate. Without a limit, the one in the settings file is used.

    `faked` is the reader's own version of the scenario, with the position they faked.
    """
    st.session_state["simulation"] = {"scenario": scenario, "limit": limit, "faked": faked}


def page(settings: Settings) -> None:
    st.html(FULL_PAGE)
    chosen = st.session_state.get("simulation", {"scenario": FIRST, "limit": None, "faked": None})
    scenario = chosen["faked"] or SCENARIOS[chosen["scenario"]]
    data = player_data(scenario, settings, chosen["limit"])
    # Set by the links on the other pages. Used once, so that coming back does not start it again.
    data["play"] = st.session_state.pop("play", False)
    play(key="player", data=data, on_change=_changed)


def play(key: str, data: dict, on_change: Callable[[], None]) -> None:
    """Show the player. `on_change` runs when the reader chooses something in it."""
    _player(key=key, data=data, on_choice_change=on_change)


def _changed() -> None:
    """The reader picked another simulation or limit in the player."""
    choice = st.session_state["player"]["choice"]
    # This comes from the browser, so check it.
    if choice and choice.get("scenario") in list(SCENARIOS):
        limit = min(max(float(choice["limit"]), LIMITS[0]), LIMITS[1])
        choose(choice["scenario"], limit, _faked(choice))


def _faked(choice: dict) -> Scenario | None:
    """The position the reader faked, or None if there is none or it makes no sense."""
    fake = choice.get("fake")
    if choice["scenario"] != OWN or not fake:
        return None
    try:
        return fake_position(fake["ship"], float(fake["x"]), float(fake["y"]))
    except (KeyError, TypeError, ValueError):
        return None


def player_data(scenario: Scenario, settings: Settings, limit: float | None = None) -> dict:
    """Everything the player draws, already tested. It works nothing out by itself."""
    own_limit = settings.speed_limit_knots
    limit = own_limit if limit is None else limit
    run = run_scenario(scenario, limit, settings.longest_gap_minutes)
    kinds = {ship.ref: ship.kind for ship in scenario.ships}
    if limit == own_limit:
        note = limit_note(settings)
    else:
        note = f"Only for this simulation. The project's limit is {own_limit:g} knots."
    counts = [run.count(result) for result in (CAUGHT, MISSED, FALSE_ALARM)]
    own = _own(scenario, run) if scenario.key == OWN else None
    return {
        "scenario": scenario.key, "own": own, "limit": limit, "limits": LIMITS, "limit_note": note,
        "menu": [{"key": s.key, "name": s.name, "group": s.group, "about": s.about}
                 for s in SCENARIOS.values()],
        "start": START.timestamp() * 1000, "track_every": TRACK_EVERY_S, "land": land(),
        "middle": [MIDDLE_LATITUDE, MIDDLE_LONGITUDE], "backgrounds": BACKGROUNDS,
        "view": VIEW, "pace": PACE, "who": "Made-up ships", "real": False, "note": "",
        "earth": {"name": f"{scenario.name.lower().replace(' ', '-')}-simulation.kml", "text": to_kml(scenario, run, limit)},
        "ships": [{"ref": ship.ref, "kind": ship.kind, "size": ship.size,
                   "track": [[round(value, 4) for value in place_at(ship, second)[:3]]
                             for second in range(0, LENGTH_S + 1, TRACK_EVERY_S)]}
                  for ship in scenario.ships],
        "steps": player_steps(run.steps, limit), "events": player_events(run.steps, limit, kinds),
        "totals": list(zip(counts, (
            "caught", "missed", "false alarm" if counts[2] == 1 else "false alarms"))),
        "findings": [{
            "step": finding.step, "result": finding.result, "title": kinds[finding.ship],
            "detail": f"{finding.truth} {_evidence(finding.needed_kn, limit)}",
        } for finding in run.findings],
    }


@cache
def land() -> list:
    """The coast in nautical miles, simplified from NOAA's public shoreline. For drawing only."""
    return json.loads((PLAYER / "bay.json").read_text(encoding="utf-8"))


def _own(scenario: Scenario, run: Run) -> dict:
    """What the reader can move: one report of each ship, and the one that they moved."""
    movable = run.steps.groupby("ship_id").nth(OWN_REPORT)
    moved = scenario.faults[0].ship if scenario.faults else None
    return {"reach": REACH_NM, "moved": moved, "reports": {
        step.ship_id: {"step": step.Index, "x": step.true_x, "y": step.true_y}
        for step in movable.itertuples()}}


def limit_note(settings: Settings) -> str:
    return f"The project's limit. It is {'locked' if settings.limit_locked else 'not locked yet'}."


def player_steps(tested: pd.DataFrame, limit: float) -> list[dict]:
    at = tested.set_index("source_row")[["x", "y"]]
    steps = []
    for step in tested.itertuples():
        judged = pd.notna(step.speed_kn)
        moved = (step.x, step.y) != (step.true_x, step.true_y)
        steps.append({
            "time": step.second, "ship": step.ship_id, "x": step.x, "y": step.y,
            "from": None if step.verdict == "first" else at.loc[step.source_row_start].to_dict(),
            "really": {"x": step.true_x, "y": step.true_y} if moved else None,
            "verdict": step.verdict,
            "reported": step.reported_speed_kn if pd.notna(step.reported_speed_kn) else None,
            "speed": step.speed_kn if judged else None,
            "shown": f"{round_speed(step.speed_kn, limit):g}" if judged else None,
            "distance": f"{step.distance_nm:.2f} nm" if judged else None,
            "gap": _gap(step) if judged else None, "working": _working(step, limit),
        })
    return steps


def _gap(step) -> str:
    return f"{step.gap_s:.0f} s" if step.gap_s else "0 s, counted as 1"


def _working(step, limit: float) -> str:
    if step.verdict == "first":
        return "first report, nothing to compare"
    if step.verdict == "not judged":
        return f"silent for {step.gap_s / 60:.1f} minutes, too long to judge"
    return f"{step.distance_nm:.2f} nm in {_gap(step)}{'' if step.gap_s else ','} needs {round_speed(step.speed_kn, limit):g} knots"


def player_events(tested: pd.DataFrame, limit: float, kinds: dict[str, str]) -> list[dict]:
    """What the rule flagged, without saying whether it was right. Flags in a row are one event.

    Only the first flag is described, because the list grows while the reader is still watching.
    """
    events = []
    for _, flags in tested[tested["verdict"] == "flagged"].groupby("event"):
        first = flags.iloc[0]
        events.append({
            "step": int(flags.index[0]), "title": kinds[first["ship_id"]],
            "detail": f"Needed {round_speed(first['speed_kn'], limit):g} knots at "
                      f"{first['time_utc']:%H:%M:%S}"})
    return sorted(events, key=lambda event: event["step"])


def _evidence(needed_kn: float | None, limit: float) -> str:
    if needed_kn is None:
        return "The gap was too long to judge."
    return f"Needed {round_speed(needed_kn, limit):g} knots at most."
