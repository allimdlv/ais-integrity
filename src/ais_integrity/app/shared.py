"""Parts that more than one page shows."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ais_integrity.app.data import ScreenDay
from ais_integrity.clean import CleanReport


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
