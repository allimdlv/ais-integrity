"""The ship tracks page: what did every ship report that day?"""

from __future__ import annotations

import streamlit as st

from ais_integrity.app import map as maps
from ais_integrity.app.data import ScreenDay
from ais_integrity.app.shared import (cleaning_details, day_caption, street_map_toggle,
                                      table_picker)

HEIGHT = 640


def page(day: ScreenDay) -> None:
    st.title("Ship tracks")
    day_caption(day)
    left, right = st.columns([1, 3], gap="medium")
    with left:
        row = table_picker(day.ships[["vessel_ref", "reports", "first", "last"]], "ship", 500, {
            "vessel_ref": "Ship", "reports": "Reports",
            "first": st.column_config.DatetimeColumn("First", format="HH:mm"),
            "last": st.column_config.DatetimeColumn("Last", format="HH:mm"),
        }, required=False)
        if row is None:
            st.write("Choose a ship to highlight its track.")
        else:
            ship = day.ships.iloc[row]
            st.write(f"**{ship.vessel_ref}** sent {ship.reports:,} reports, drawn as "
                     f"{ship.pieces:,} track piece{'' if ship.pieces == 1 else 's'}.")
        st.caption("A line breaks where a ship was silent for more than "
                   f"{day.settings.longest_gap_minutes:g} minutes, and at a flagged pair. "
                   "A dot is a single report, or a ship that stayed in one place.")
    with right:
        chosen = day.pieces[day.pieces["vessel_ref"] == (
            None if row is None else day.ships["vessel_ref"].iloc[row])]
        # The switch sits below the map but decides what the map shows.
        map_place = st.container()
        street_map = street_map_toggle()
        layers = [*maps.ship_layers(day.pieces, chosen), maps.place_layer()]
        map_place.pydeck_chart(
            maps.make_deck(layers, maps.view_of_area(day.settings.area), street_map),
            height=HEIGHT)
    cleaning_details(day)
