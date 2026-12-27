"""The replay page: real flagged events, played back in the same player as the simulations.

Real reports have no answer key. So this page shows what the rule flagged and why, and never says
whether that was right.
"""

from __future__ import annotations

import json
import math
from functools import cache

import pandas as pd
import streamlit as st

from ais_integrity.app.data import ScreenDay
from ais_integrity.app.simulation import (BACKGROUNDS, FULL_PAGE, PLAYER, TRACK_EVERY_S, play,
                                          limit_note, player_events, player_steps)
from ais_integrity.rules.impossible_speed import POSSIBLE_CAUSES, round_speed
from ais_integrity.simulate.run import check_in_order
from ais_integrity.simulate.scenarios import MIDDLE_LATITUDE, MIDDLE_LONGITUDE, to_map

MINUTES = 10  # shown before and after an event
OTHER_SHIPS = 3  # moving ships nearby, to compare with
MOVING_NM = 0.2
SMALLEST_VIEW_NM = 2
SECONDS_TO_PLAY = 25  # about how long a replay lasts, without the pauses
SHIP_SIZE = 11
CONFIDENCE = ("high", "medium", "low")


def page(day: ScreenDay) -> None:
    if day.flags.empty:
        st.title("Nothing to replay")
        st.info(f"No pair of reports in {day.source_file} needed more than "
                f"{day.settings.speed_limit_knots:g} knots. That does not mean that every report "
                "is right.")
        return
    st.html(FULL_PAGE)
    menu = event_menu(day)
    chosen = st.session_state.get("replay_event")
    if chosen not in [event["key"] for event in menu]:  # it comes from the browser
        chosen = menu[0]["key"]
    play(key="replay", data=replay_data(day, int(chosen), menu), on_change=_changed)


def _changed() -> None:
    """The reader picked another event. page() checks that it exists."""
    choice = st.session_state["replay"]["choice"]
    if isinstance(choice, dict):
        st.session_state["replay_event"] = choice.get("scenario")


def event_menu(day: ScreenDay) -> list[dict]:
    """Every event, the ones that are hardest to explain first."""
    limit = day.settings.speed_limit_knots
    events = []
    for number, flags in day.flags.groupby("event"):
        largest = flags["speed_kn"].idxmax()
        flag = flags.loc[largest]
        events.append((CONFIDENCE.index(day.alerts[largest]["confidence"]), -flag["speed_kn"], {
            "key": str(number), "name": f"{flags['time_start'].iloc[0]:%H:%M} {flag['vessel_ref']}",
            "about": f"Needed {round_speed(flag['speed_kn'], limit):g} knots."}))
    events.sort(key=lambda event: event[:2])
    return [{**event, "group": f"{CONFIDENCE[level].capitalize()} confidence"}
            for level, _, event in events]


def replay_data(day: ScreenDay, number: int, menu: list[dict]) -> dict:
    """Everything the player draws for one event."""
    settings = day.settings
    limit = settings.speed_limit_knots
    flags = day.flags[day.flags["event"] == number]
    ref = flags["vessel_ref"].iloc[0]
    margin = pd.Timedelta(minutes=MINUTES)
    start, end = flags["time_start"].min() - margin, flags["time_end"].max() + margin

    reports = day.reports[day.reports["time_utc"].between(start, end)].copy()
    reports["x"], reports["y"] = to_map(reports["latitude"], reports["longitude"])
    own = reports[reports["vessel_ref"] == ref]
    view = _view(own)
    refs = [ref, *_others(reports[reports["vessel_ref"] != ref], view)]
    reports = reports[reports["vessel_ref"].isin(refs)].rename(columns={"vessel_ref": "ship_id"})
    # Nobody knows where the ship really was, so nothing is marked as moved.
    reports = reports.assign(second=(reports["time_utc"] - start).dt.total_seconds(),
                             true_x=reports["x"], true_y=reports["y"])
    tested = check_in_order(reports, limit, settings.longest_gap_minutes)

    length = (end - start).total_seconds()
    alert = day.alerts[flags["speed_kn"].idxmax()]
    return {
        "scenario": str(number), "own": None, "limit": limit, "limits": None,
        "limit_note": limit_note(settings), "menu": menu,
        "start": start.timestamp() * 1000, "track_every": TRACK_EVERY_S, "land": wide_land(),
        "middle": [MIDDLE_LATITUDE, MIDDLE_LONGITUDE], "backgrounds": BACKGROUNDS,
        "view": view, "pace": length / SECONDS_TO_PLAY, "who": "Real reports, masked IDs",
        "real": True, "earth": None, "totals": [], "findings": [],
        "note": f"The {flags['time_start'].iloc[0]:%H:%M} event has {alert['confidence']} confidence. "
                f"{alert['confidence_reason']} "
                "Real reports have no answer key, so nobody can say here which report is wrong, or "
                f"why. Possible causes, in no order: {', '.join(POSSIBLE_CAUSES)}.",
        "ships": [{"ref": ship, "kind": ship, "size": SHIP_SIZE,
                   "track": _track(tested[tested["ship_id"] == ship], length)} for ship in refs],
        "steps": player_steps(tested, limit),
        "events": player_events(tested, limit, {ship: ship for ship in refs}),
    }


def _view(own: pd.DataFrame) -> dict:
    """The part of the map that holds every report of the flagged ship, with room around it."""
    (left, right), (bottom, top) = ((own[side].min(), own[side].max()) for side in ("x", "y"))
    return {"x": (left + right) / 2, "y": (bottom + top) / 2,
            "width": max((right - left) * 1.4, SMALLEST_VIEW_NM),
            "height": max((top - bottom) * 1.4, SMALLEST_VIEW_NM)}


def _others(reports: pd.DataFrame, view: dict) -> list[str]:
    """The moving ships with the most reports in view."""
    seen = reports[((reports["x"] - view["x"]).abs() < view["width"] / 2)
                   & ((reports["y"] - view["y"]).abs() < view["height"] / 2)]
    ships = seen.groupby("vessel_ref")[["x", "y"]].agg(["min", "max", "size"])
    moved = pd.concat([ships[side]["max"] - ships[side]["min"] for side in ("x", "y")],
                      axis=1).max(axis=1)
    counts = ships["x"]["size"][moved > MOVING_NM]
    return list(counts.sort_values(ascending=False, kind="stable").index[:OTHER_SHIPS])


def _track(reports: pd.DataFrame, length: float) -> list[list[float]]:
    """Where to draw a ship every few seconds: x, y and heading.

    Between two reports that fit together it moves in a straight line. Over a flagged pair, or a
    long silence, it waits and then jumps, because nobody knows where it was.
    """
    rows = list(reports.itertuples())
    track, at, heading = [], 0, 0.0
    for second in range(0, math.ceil(length) + TRACK_EVERY_S, TRACK_EVERY_S):
        while at + 1 < len(rows) and rows[at + 1].second <= second:
            at += 1
        here, x, y = rows[at], rows[at].x, rows[at].y
        if at + 1 < len(rows) and rows[at + 1].verdict == "passes" and second > here.second:
            after = rows[at + 1]
            part = (second - here.second) / (after.second - here.second)
            x, y = x + (after.x - x) * part, y + (after.y - y) * part
        if pd.notna(here.course_deg):
            heading = float(here.course_deg)
        track.append([round(x, 4), round(y, 4), heading])
    return track


@cache
def wide_land() -> list:
    """The coast of the whole test area, in nautical miles. For drawing only."""
    shapes = json.loads((PLAYER / "coast.json").read_text(encoding="utf-8"))
    return [[[[round(value, 3) for value in to_map(latitude, longitude)]
              for longitude, latitude in ring] for ring in shape] for shape in shapes]
