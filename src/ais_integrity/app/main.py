"""
The screens, in one local web app.

Usage, from the project folder:
    streamlit run src/ais_integrity/app/main.py -- data/noaa/ais-2025-06-11.csv.zst

Everything stays on this computer unless the street map background is switched on.
"""

from __future__ import annotations

import sys
from functools import partial
from pathlib import Path

import streamlit as st

from ais_integrity.app import anomalies, scorecard, ship_tracks
from ais_integrity.app.data import Source, load_day
from ais_integrity.app.shared import STYLE
from ais_integrity.loaders import LoadError
from ais_integrity.masking import MaskingError
from ais_integrity.settings import SettingsError, load_settings


def show(path: Path, config: Path = Path("config.yaml"),
         data: Path = Path("data")) -> None:
    st.set_page_config(page_title="AIS Integrity Checker", layout="wide")
    st.html(STYLE)
    try:
        settings = load_settings(config)
        modified = path.stat().st_mtime if path.exists() else 0.0
        source = Source(str(path), modified, str(data), settings)
        day = load_day(source)
    except (LoadError, MaskingError, SettingsError) as e:
        st.title("This day can't be shown")
        st.error(str(e))
        return
    if day.pieces.empty:
        st.title("Nothing to show")
        st.warning(f"{day.source_file} has no usable reports in this area.")
        return
    st.navigation([
        st.Page(partial(anomalies.page, day), title="Position anomalies", url_path="anomalies",
                default=True),
        st.Page(partial(ship_tracks.page, day), title="Ship tracks", url_path="tracks"),
        st.Page(partial(scorecard.page, source, day), title="Scorecard", url_path="scorecard"),
    ], position="top").run()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        st.error("Give one NOAA file: streamlit run src/ais_integrity/app/main.py -- FILE")
    else:
        show(Path(sys.argv[1]))
