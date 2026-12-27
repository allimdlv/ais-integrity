"""The home page: what this is, and a way straight into every simulation."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from ais_integrity.app import drawings
from ais_integrity.app.shared import READING_WIDTH
from ais_integrity.settings import Settings
from ais_integrity.simulate import SCENARIOS
from ais_integrity.simulate.scenarios import OWN


def page(settings: Settings, simulate: Callable[[str], None], has_day: bool) -> None:
    """`simulate` opens a simulation by its key. `has_day` says if a NOAA file was opened."""
    st.html(READING_WIDTH)
    text, picture = st.columns([5, 6], gap="large", vertical_alignment="center")
    with text:
        st.title("Can one rule spot the wrong ship reports?")
        st.write("Ships report their position by radio, and receivers generally believe them. "
                 "Send made-up ships past a speed rule and see what it catches, what it misses "
                 "and what it flags by mistake.")
        if st.button("Run a busy harbor", type="primary", key="start"):
            simulate("harbor")
        if st.button("Fake a position yourself", key="fake"):
            simulate(OWN)
    picture.html(drawings.big_jump(settings))

    st.subheader("Choose a simulation")
    groups = {}
    for scenario in SCENARIOS.values():
        groups.setdefault(scenario.group, []).append(scenario)
    for group, scenarios in groups.items():
        name, choices = st.columns([1, 5], gap="medium")
        name.caption(group)
        with choices:
            for start in range(0, len(scenarios), 2):
                for column, scenario in zip(st.columns(2), scenarios[start:start + 2]):
                    with column.container(gap=None):
                        if st.button(f":blue[**{scenario.name}**]", type="tertiary", key=f"open-{scenario.key}"):
                            simulate(scenario.key)
                        st.caption(scenario.about)

    st.divider()
    st.subheader("Real ship data")
    if has_day:
        st.write("One day of real reports is open. Replay what the rule flagged, or see the ship "
                 "tracks and the scorecard, under **Real data** in the menu.")
    else:
        st.write("To test one real day, close this and start the app with a NOAA file:")
        st.code("ais-app data/noaa/ais-2025-06-11.csv.zst", language=None)
