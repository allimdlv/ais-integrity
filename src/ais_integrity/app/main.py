"""
The screens, in one local web app.

Usage, from the project folder:
    ais-app                                      only the simulation
    ais-app data/noaa/ais-2025-06-11.csv.zst     the simulation and one real day

Everything stays on this computer unless the street map background is switched on.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import streamlit as st

from ais_integrity.app import anomalies, home, replay, rules, scorecard, ship_tracks, simulation
from ais_integrity.app.data import ScreenDay, Source, load_day
from ais_integrity.app.shared import STYLE
from ais_integrity.loaders import LoadError
from ais_integrity.masking import MaskingError
from ais_integrity.settings import Settings, SettingsError, load_settings

BRAND = Path(__file__).with_name("brand")


def show(path: Path | None = None, config: Path = Path("config.yaml"),
         data: Path = Path("data")) -> None:
    st.set_page_config(page_title="OffPlot", page_icon=str(BRAND / "icon.svg"), layout="wide")
    st.logo(str(BRAND / "logo.svg"), size="large")
    st.html(STYLE)
    try:
        settings = load_settings(config)
    except (SettingsError, OSError) as e:
        st.title("The settings can't be read")
        st.error(str(e))
        return

    def simulate(scenario: str) -> None:
        simulation.choose(scenario)
        st.session_state["play"] = True
        st.switch_page(simulation_page)

    simulation_page = st.Page(lambda: simulation.page(settings), title="Simulation",
                              icon=":material/directions_boat:", url_path="simulation")
    pages = {"": [
        st.Page(lambda: home.page(settings, simulate, path is not None), title="Home",
                icon=":material/home:", url_path="home", default=True),
        simulation_page,
        st.Page(lambda: rules.page(settings, simulate), title="Rules",
                icon=":material/rule:", url_path="rules"),
    ]}
    if path is not None:
        # The day is only loaded when one of these is opened, because it can take half a minute.
        pages["Real data"] = _day_pages(path, settings, data)
    st.navigation(pages, position="top").run()


def _day_pages(path: Path, settings: Settings, data: Path) -> list:
    return [
        st.Page(lambda: day_page(path, settings, data, lambda _, day: replay.page(day)),
                title="Replay", icon=":material/replay:", url_path="replay"),
        st.Page(lambda: day_page(path, settings, data, lambda _, day: anomalies.page(day)),
                title="Position anomalies", icon=":material/flag:", url_path="anomalies"),
        st.Page(lambda: day_page(path, settings, data, lambda _, day: ship_tracks.page(day)),
                title="Ship tracks", icon=":material/route:", url_path="tracks"),
        st.Page(lambda: day_page(path, settings, data, scorecard.page),
                title="Scorecard", icon=":material/scoreboard:", url_path="scorecard"),
    ]


def day_page(path: Path, settings: Settings, data: Path,
             draw: Callable[[Source, ScreenDay], None]) -> None:
    """Load the day and draw one page about it, or say why that can't be done."""
    try:
        modified = path.stat().st_mtime if path.exists() else 0.0
        source = Source(str(path), modified, str(data), settings)
        day = load_day(source)
    except (LoadError, MaskingError, SettingsError, OSError) as e:
        st.title("This day can't be shown")
        st.error(str(e))
        return
    if day.pieces.empty:
        st.title("Nothing to show")
        st.warning(f"{day.source_file} has no usable reports in this area.")
        return
    draw(source, day)


if __name__ == "__main__":
    show(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
