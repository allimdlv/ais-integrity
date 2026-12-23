"""Load one day for the screens, with every ship ID already masked."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

from ais_integrity.app.tracks import build_pieces, summarize_ships
from ais_integrity.clean import CleanReport
from ais_integrity.export import build_alerts
from ais_integrity.masking import mask_ships
from ais_integrity.pipeline import analyze_day
from ais_integrity.rules.impossible_speed import RuleReport, explain
from ais_integrity.settings import Settings


MINUTES_AROUND_EVENT = 15


@dataclass
class ScreenDay:
    """What the screens may show. No real ship ID is in here."""

    source_file: str
    settings: Settings
    pieces: pd.DataFrame
    ships: pd.DataFrame
    flags: pd.DataFrame  # one row per flagged pair, with its explanation
    alerts: list[dict]  # the same flags as alerts, in the same order
    nearby: dict[int, pd.DataFrame]  # per event: the ship's track just before and after it
    cleaning: CleanReport
    rule: RuleReport


@st.cache_data(show_spinner="Loading and checking one day of reports. This takes a few seconds.")
def load_day(path: str, modified: float, settings: Settings, refs_path: str) -> ScreenDay:
    """Run the whole pipeline once and keep the result. Real IDs never leave this function.

    Streamlit reruns the whole script on every click, so without this each click would take many
    seconds. `modified` is not used here, but a changed file gives a new value and a fresh load.
    """
    day = analyze_day(Path(path), settings)
    refs = Path(refs_path)
    reports = mask_ships(day.cleaned, refs)
    flags = mask_ships(day.flags, refs)
    pieces = build_pieces(reports, settings.longest_gap_minutes, set(flags["source_row_end"]))
    alerts = build_alerts(flags, settings)
    flags["why"] = [explain(flag) for flag in day.flags.itertuples()]
    return ScreenDay(day.loading.source_file, settings, pieces, summarize_ships(pieces), flags, alerts,
                     tracks_near_events(reports, flags, settings.longest_gap_minutes), day.cleaning, day.rule)


def tracks_near_events(reports: pd.DataFrame, flags: pd.DataFrame, longest_gap_minutes: float
                       ) -> dict[int, pd.DataFrame]:
    """A ferry crosses the same water all day. Only the minutes around an event help explain it."""
    margin = pd.Timedelta(minutes=MINUTES_AROUND_EVENT)
    by_ship = dict(list(reports[reports["vessel_ref"].isin(flags["vessel_ref"])]
                        .groupby("vessel_ref")))
    nearby = {}
    for number, event in flags.groupby("event"):
        ship = by_ship[event["vessel_ref"].iloc[0]]
        close = ship["time_utc"].between(event["time_start"].min() - margin,
                                         event["time_end"].max() + margin)
        nearby[number] = build_pieces(ship[close], longest_gap_minutes,
                                      set(flags["source_row_end"]))
    return nearby
