"""Parts that more than one page shows."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ais_integrity.app.data import ScreenDay
from ais_integrity.clean import CleanReport


# The theme in .streamlit/config.toml does almost all of the styling. What has no theme option:
# less empty space above the title, hint text dark enough to read, and a scale of text sizes
# where the numbers that sum up a page are the largest.
STYLE = """<style>
[data-testid="stMainBlockContainer"] { padding: 4rem 2rem 3rem; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
    color: #54616D; opacity: 1;
}
[data-testid="stDeckGlJsonChart"] { border-radius: 8px; overflow: hidden; }
@media (max-width: 640px) {
    [data-testid="stMainBlockContainer"] { padding: 4.25rem 1rem 2rem; }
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


ROW_HEIGHT = 35  # pixels


def table_picker(rows: pd.DataFrame, key: str, height: int, columns: dict,
                 required: bool = True) -> int | None:
    """A table to pick one row from. Returns the row's place in `rows`, however it is sorted.

    If a choice is required, there always is one: the first row to begin with. Otherwise the
    answer can be None.
    """
    def choose(row: int | None) -> None:
        st.session_state[key] = {"selection": {"rows": [] if row is None else [row],
                                               "columns": [], "cells": []}}

    def clicked() -> None:
        # Streamlit only picks a row by its small circle. A click anywhere in the row counts here.
        if cells := st.session_state[key]["selection"]["cells"]:
            choose(cells[0][0])

    # The choice can outlast the rows it was made in, for example after switching the filter.
    chosen = st.session_state.get(key, {}).get("selection", {}).get("rows", [])
    if (required and not chosen) or (chosen and chosen[0] >= len(rows)):
        choose(0 if required else None)
    height = min(height, ROW_HEIGHT * (len(rows) + 1) + 2)  # no empty lines below a short list
    picked = st.dataframe(
        rows, key=key, height=height, row_height=ROW_HEIGHT, hide_index=True,
        column_config=columns, on_select=clicked,
        selection_mode=["single-row-required" if required else "single-row", "single-cell"])
    chosen = picked["selection"]["rows"]
    return chosen[0] if chosen else None
