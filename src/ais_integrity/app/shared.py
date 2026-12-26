"""Parts that more than one page shows."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ais_integrity.app.data import ScreenDay
from ais_integrity.clean import CleanReport


# The theme in .streamlit/config.toml does almost all of the styling. Two things have no theme
# option: less empty space above the title, and hint text dark enough to read.
# The home and rules pages are for reading, so their lines don't run the width of a large screen.
READING_WIDTH = """<style>
[data-testid="stMainBlockContainer"] { max-width: 1180px; }
/* Links to simulations line up with the text beside them. On a phone they stay large enough to tap. */
@media (min-width: 641px) {
    [data-testid="stBaseButton-tertiary"] { min-height: 0; padding: 0; }
}
</style>"""

STYLE = """<style>
[data-testid="stMainBlockContainer"] { padding-top: 4.5rem; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
    color: #465561; opacity: 1;
}
</style>"""


def day_caption(day: ScreenDay) -> None:
    st.caption(f"{day.source_file} · {day.cleaning.kept:,} reports · {len(day.ships):,} ships · "
               "times in UTC · ship IDs are masked")


def street_map_toggle(where=st) -> bool:
    # The key keeps the choice when the reader moves to another page.
    return where.toggle(
        "Street map background", key="street_map",
        help="Needs internet. Asks the map company CARTO for images of the area you look at. "
             "No ship data is sent.")


def cleaning_table(cleaning: CleanReport, speed_limit: float) -> pd.DataFrame:
    """The cleaning counts in words, one line per check."""
    return pd.DataFrame([
        ("No ship ID", cleaning.missing_ship, "Removed"),
        ("No time", cleaning.missing_time, "Removed"),
        ("Exact repeat of another report", cleaning.exact_repeat, "Removed"),
        ("Same ship and time, different place", cleaning.same_time_different_place, "Kept"),
        (f"Reported speed above {speed_limit:g} knots", cleaning.reported_speed_above_limit,
         "Kept"),
    ], columns=["Check", "Reports", "What happened"])


def cleaning_details(day: ScreenDay) -> None:
    cleaning = day.cleaning
    with st.expander(f"Data cleaning: {cleaning.received - cleaning.kept:,} of "
                     f"{cleaning.received:,} reports removed"):
        st.dataframe(cleaning_table(cleaning, day.settings.speed_limit_knots), hide_index=True)
        st.caption("Odd-looking reports are kept, because they may be real anomalies.")


def picker(label: str, names: dict[int, str], key: str) -> int:
    """A list to pick from, with Previous and Next beside it. Returns the number picked."""
    numbers = list(names)
    if st.session_state.get(key) not in names:
        st.session_state[key] = numbers[0]

    def step(change: int) -> None:
        st.session_state[key] = numbers[numbers.index(st.session_state[key]) + change]

    choice, back, forward = st.columns([4, 1, 1], vertical_alignment="bottom")
    choice.selectbox(label, numbers, format_func=names.get, key=key)
    chosen = st.session_state[key]
    back.button("Previous", key=f"{key}-back", on_click=step, args=(-1,),
                disabled=chosen == numbers[0], width="stretch")
    forward.button("Next", key=f"{key}-next", on_click=step, args=(1,),
                   disabled=chosen == numbers[-1], width="stretch",
                   type="primary")
    return chosen
