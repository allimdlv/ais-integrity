"""
Map of one day of ship tracks, with masked ship IDs.

Usage, from the project folder:
    streamlit run src/ais_integrity/app/map.py -- data/noaa/ais-2025-06-11.csv.zst

Everything stays on this computer unless the street map background is switched on.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pydeck as pdk
import streamlit as st

from ais_integrity.app.tracks import build_pieces, summarize_ships
from ais_integrity.clean import CleanReport, clean_reports
from ais_integrity.loaders import LoadError
from ais_integrity.loaders.noaa import LoadReport, load_noaa
from ais_integrity.masking import DEFAULT_REFS_PATH, MaskingError, mask_ships
from ais_integrity.settings import (Area, SettingsError, load_area, load_longest_gap,
                                    load_speed_limit)

ALL_SHIPS = "All ships"
BLUE = [37, 125, 224]
ORANGE = [244, 114, 48]
INK = [25, 25, 25]
STREET_MAP = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"
# An empty style written out in full. With no style at all, Streamlit quietly fetches CARTO's map.
BLANK_MAP = 'data:application/json,{"version":8,"sources":{},"layers":[]}'

# Approximate positions, only to help a reader find their way without a background map.
PLACES = pd.DataFrame([
    ("Golden Gate Bridge", -122.4783, 37.8199), ("San Francisco", -122.3937, 37.7955),
    ("Oakland", -122.2712, 37.8044), ("Richmond", -122.3477, 37.9358),
    ("Vallejo", -122.2566, 38.1041), ("Redwood City", -122.2364, 37.4852),
], columns=["name", "longitude", "latitude"])


@st.cache_data(show_spinner="Loading one day of reports. This takes a few seconds.")
def load_pieces(path: str, modified: float, area: Area, longest_gap: float,
                speed_limit: float, refs_path: str
                ) -> tuple[pd.DataFrame, LoadReport, CleanReport]:
    """Load, clean, mask and join the reports. Real IDs never leave this function.

    Streamlit reruns the whole script on every click, so the result is kept. `modified` is not
    used here, but a changed file gives a new value and so a fresh load.
    """
    table, report = load_noaa(Path(path), area)
    kept, cleaning = clean_reports(table, speed_limit)
    return build_pieces(mask_ships(kept, Path(refs_path)), longest_gap), report, cleaning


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


def _layers(pieces: pd.DataFrame, name: str, color: list[int], opacity: float,
            width: int) -> list[pdk.Layer]:
    """Lines for pieces with two or more reports, dots for single reports."""
    data = pd.DataFrame({
        "path": pieces["path"], "point": pieces["path"].str[0], "reports": pieces["reports"],
        "vessel_ref": pieces["vessel_ref"].astype(str),
        "start": pieces["start"].dt.strftime("%H:%M"), "end": pieces["end"].dt.strftime("%H:%M"),
    })
    return [
        pdk.Layer("PathLayer", data[data["reports"] > 1], id=f"{name}-lines", get_path="path",
                  get_color=color, opacity=opacity, get_width=width, width_units="'pixels'",
                  pickable=True),
        pdk.Layer("ScatterplotLayer", data[data["reports"] == 1], id=f"{name}-dots",
                  get_position="point", get_fill_color=color, opacity=opacity,
                  get_radius=width + 2, radius_units="'pixels'", pickable=True),
    ]


def build_deck(pieces: pd.DataFrame, area: Area, selected: str = ALL_SHIPS,
               street_map: bool = False) -> pdk.Deck:
    chosen = pieces["vessel_ref"] == selected
    layers = _layers(pieces[~chosen], "all", BLUE, 0.35 if selected == ALL_SHIPS else 0.12, 2)
    if chosen.any():
        layers += _layers(pieces[chosen], "chosen", ORANGE, 1.0, 4)
    layers.append(pdk.Layer("TextLayer", PLACES, id="places", get_text="name", get_color=INK,
                            get_position=["longitude", "latitude"], get_size=14,
                            background=True, get_background_color=[255, 255, 255, 200]))
    view = pdk.ViewState(latitude=(area.lat_min + area.lat_max) / 2,
                         longitude=(area.lon_min + area.lon_max) / 2, zoom=9)
    return pdk.Deck(
        layers=layers, initial_view_state=view,
        map_provider="carto" if street_map else None,
        map_style=STREET_MAP if street_map else BLANK_MAP,
        tooltip={"text": "{vessel_ref}\n{start} to {end} UTC\n{reports} reports"},
    )


def show(path: Path, config: Path = Path("config.yaml"),
         refs_path: Path = DEFAULT_REFS_PATH) -> None:
    st.set_page_config(page_title="AIS Integrity Checker", layout="wide")
    st.title("Ship tracks in San Francisco Bay")
    try:
        area, longest_gap = load_area(config), load_longest_gap(config)
        speed_limit = load_speed_limit(config)
        modified = path.stat().st_mtime if path.exists() else 0.0
        pieces, report, cleaning = load_pieces(
            str(path), modified, area, longest_gap, speed_limit, str(refs_path))
    except (LoadError, MaskingError, SettingsError) as e:
        st.error(str(e))
        return
    if pieces.empty:
        st.warning(f"{report.source_file} has no usable reports in this area.")
        return

    ships = summarize_ships(pieces)
    st.caption(f"{report.source_file} · {cleaning.kept:,} reports · {len(ships):,} ships · "
               "times in UTC · ship IDs are masked")

    left, right = st.columns([2, 1], vertical_alignment="bottom")
    selected = left.selectbox("Highlight one ship", [ALL_SHIPS, *ships["vessel_ref"]])
    street_map = right.toggle(
        "Street map background", help="Needs internet. Asks the map company CARTO for images of "
                                      "the area you look at. No ship data is sent.")
    st.pydeck_chart(build_deck(pieces, area, selected, street_map), height=640)
    st.caption(f"A line breaks where a ship was silent for more than {longest_gap:g} minutes. "
               "A dot is a single report. Tracks have not been checked for anomalies yet.")
    with st.expander(f"Data cleaning: {cleaning.received - cleaning.kept:,} of "
                     f"{cleaning.received:,} reports removed"):
        st.dataframe(cleaning_table(cleaning, speed_limit), hide_index=True)
        st.caption("Odd-looking reports are kept, because they may be real anomalies.")
    with st.expander("Ships as a table"):
        st.dataframe(ships, hide_index=True, column_config={
            "vessel_ref": "Ship", "reports": "Reports", "pieces": "Track pieces",
            "first": st.column_config.DatetimeColumn("First report (UTC)", format="HH:mm:ss"),
            "last": st.column_config.DatetimeColumn("Last report (UTC)", format="HH:mm:ss"),
        })


if __name__ == "__main__":
    if len(sys.argv) != 2:
        st.error("Give one NOAA file: streamlit run src/ais_integrity/app/map.py -- FILE")
    else:
        show(Path(sys.argv[1]))
