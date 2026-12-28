"""The home page: what this is, and a way straight into every simulation."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from ais_integrity.app import drawings
from ais_integrity.app.colors import ACCENT, EDGE, GLOW, INK, LINE, PAGE, PANEL
from ais_integrity.app.shared import READING_WIDTH
from ais_integrity.settings import Settings
from ais_integrity.simulate import SCENARIOS
from ais_integrity.simulate.scenarios import OWN


ACROSS = 4  # simulations side by side

# Streamlit gives an element with a key a class of its own, st-key-KEY. The water behind the title
# runs the full width of the window. Each simulation is one card that can be clicked anywhere: its
# button is stretched over the whole card, so the keyboard and screen readers still find a button.
STYLE = f"""<style>
.st-key-hero {{ background: radial-gradient(closest-side at 72% 55%, {GLOW}, {PAGE}); }}
.st-key-hero h1 {{ font-size: clamp(2.1rem, 4vw, 2.75rem); line-height: 1.12; }}
[class*="st-key-card-"] {{ position: relative; height: 100%; overflow: hidden; background: {PANEL};
    border: 1px solid {LINE}; border-radius: 10px; }}
[class*="st-key-card-"]:hover {{ border-color: {EDGE}; }}
[class*="st-key-card-"]:has(:focus-visible) {{ outline: 2px solid {ACCENT}; outline-offset: 2px; }}
[class*="st-key-card-"] .stElementContainer, [class*="st-key-card-"] .stButton {{ position: static; }}
[class*="st-key-card-"] button::after {{ content: ""; position: absolute; inset: 0; }}
[class*="st-key-card-"] button p {{ color: {INK}; font-size: 1rem; font-weight: 600; }}
[class*="st-key-card-"] .stButton {{ padding: 0 14px; }}
[class*="st-key-card-"] [data-testid="stCaptionContainer"] {{ padding: 0 14px 14px; }}
</style>"""


def page(settings: Settings, simulate: Callable[[str], None], has_day: bool) -> None:
    """`simulate` opens a simulation by its key. `has_day` says if a NOAA file was opened."""
    st.html(READING_WIDTH)
    st.html(STYLE)
    with st.container(key="hero"):
        text, picture = st.columns([5, 7], gap="medium", vertical_alignment="center")
        with text:
            st.title("Can one rule spot the wrong ship reports?")
            st.write("Ships report their position by radio, and receivers generally believe them. "
                     "Send made-up ships past a speed rule and see what it catches, what it "
                     "misses and what it flags by mistake.")
            with st.container(horizontal=True):
                if st.button("Run a busy harbor", type="primary", key="start"):
                    simulate("harbor")
                if st.button("Fake a position yourself", key="fake"):
                    simulate(OWN)
        picture.html(drawings.big_jump(settings))

    st.subheader("Choose a simulation")
    scenarios = list(SCENARIOS.values())
    for start in range(0, len(scenarios), ACROSS):
        for column, scenario in zip(st.columns(ACROSS), scenarios[start:start + ACROSS]):
            with column.container(key=f"card-{scenario.key}", gap="xsmall"):
                st.html(drawings.small_map(scenario.key, settings))
                if st.button(scenario.name, type="tertiary", key=f"open-{scenario.key}"):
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
