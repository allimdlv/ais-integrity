"""The ship tracks page: what did every ship report that day?"""

from __future__ import annotations

import streamlit as st

from ais_integrity.app import map as maps
from ais_integrity.app.data import ScreenDay
from ais_integrity.app.shared import cleaning_details, day_caption, street_map_toggle

ALL_SHIPS = "All ships"


def page(day: ScreenDay) -> None:
    st.title("Ship tracks")
    day_caption(day)
    for column, name, value in zip(st.columns(3), ("Ships", "Reports", "Track pieces"),
                                   (len(day.ships), day.cleaning.kept, len(day.pieces))):
        column.metric(name, f"{value:,}", border=True)

    with st.container(border=True):
        left, right = st.columns([2, 1], vertical_alignment="bottom")
        selected = left.selectbox("Highlight one ship", [ALL_SHIPS, *day.ships["vessel_ref"]])
        street_map = street_map_toggle(right)
        chosen = day.pieces[day.pieces["vessel_ref"] == selected]
        layers = [*maps.ship_layers(day.pieces, chosen), maps.place_layer()]
        st.pydeck_chart(maps.make_deck(layers, maps.view_of_area(day.settings.area), street_map),
                        height=640)
        st.caption("A line breaks where a ship was silent for more than "
                   f"{day.settings.longest_gap_minutes:g} minutes, and at a flagged pair. "
                   "A dot is a single report, or a ship that stayed in one place.")
    cleaning_details(day)
    with st.expander("Ships as a table"):
        st.dataframe(day.ships, hide_index=True, column_config={
            "vessel_ref": "Ship", "reports": "Reports", "pieces": "Track pieces",
            "first": st.column_config.DatetimeColumn("First report (UTC)", format="HH:mm:ss"),
            "last": st.column_config.DatetimeColumn("Last report (UTC)", format="HH:mm:ss"),
        })
