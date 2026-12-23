"""Load and score one day for the screens, with every ship ID already masked.

Streamlit reruns the whole script on every click, so the slow work happens once and is kept. What is
kept is shared, not copied: the pages must only read it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import streamlit as st

from ais_integrity.app.tracks import build_pieces, summarize_ships, thin_path
from ais_integrity.clean import CleanReport
from ais_integrity.export import build_alerts
from ais_integrity.loaders.noaa import day_in_name
from ais_integrity.masking import mask_ships
from ais_integrity.pipeline import DayResult, analyze_day
from ais_integrity.rules.impossible_speed import RuleReport, explain, measure_pairs
from ais_integrity.score import DayScore, score_day
from ais_integrity.score.hand_check import count_verdicts, sheet_path
from ais_integrity.score.results import check_final_result, result_text
from ais_integrity.settings import Settings

MINUTES_AROUND = 15
REFS = Path("private/ship_refs.csv")  # inside the data folder


@dataclass(frozen=True)
class Source:
    """Which file to show, and with what settings. A changed file has another `modified` time."""

    path: str
    modified: float
    data: str  # the data folder
    settings: Settings


@dataclass
class ScreenDay:
    """What the screens may show. No real ship ID is in here."""

    source_file: str
    role: str  # build, set_limit, final_test or other
    settings: Settings
    reports: pd.DataFrame
    pieces: pd.DataFrame  # the paths are thinned for drawing
    ships: pd.DataFrame
    flags: pd.DataFrame  # one row per flagged pair, with its explanation
    alerts: list[dict]  # the same flags as alerts, in the same order
    cleaning: CleanReport
    rule: RuleReport

    def track_near(self, vessel_ref: str, start: pd.Timestamp, end: pd.Timestamp,
                   minutes: float = MINUTES_AROUND) -> pd.DataFrame:
        """One ship's reports around a moment. A ferry crosses the same water all day, so only
        the minutes around an event help to explain it."""
        margin = pd.Timedelta(minutes=minutes)
        ship = self.reports[self.reports["vessel_ref"] == vessel_ref]
        return ship[ship["time_utc"].between(start - margin, end + margin)]

    def pieces_near(self, vessel_ref: str, start: pd.Timestamp, end: pd.Timestamp
                    ) -> pd.DataFrame:
        return build_pieces(self.track_near(vessel_ref, start, end),
                            self.settings.longest_gap_minutes, set(self.flags["source_row_end"]))

    def pairs_after_planting(self, plant) -> pd.DataFrame:
        """The two pairs that a planted jump is part of, measured with the planted position."""
        # Reach at least as far as the rule does, whatever gap the settings allow.
        track = self.track_near(plant.vessel_ref, plant.time_utc, plant.time_utc,
                                max(MINUTES_AROUND, self.settings.longest_gap_minutes))
        moved = track["source_row"] == plant.source_row
        altered = track.assign(
            latitude=track["latitude"].mask(moved, plant.latitude_planted),
            longitude=track["longitude"].mask(moved, plant.longitude_planted),
            ship_id=track["vessel_ref"])
        pairs = measure_pairs(altered, self.settings.longest_gap_minutes)
        pairs = pairs[(pairs["source_row_start"] == plant.source_row)
                      | (pairs["source_row_end"] == plant.source_row)]
        limit = self.settings.speed_limit_knots
        return pairs.assign(flagged=pairs["speed_kn"] > limit, vessel_ref=plant.vessel_ref)


@st.cache_resource(max_entries=2, show_spinner=(
    "Loading and checking one day of reports. This can take half a minute."))
def _analyze(source: Source) -> DayResult:
    # This holds real ship IDs. Only the functions below may use it.
    return analyze_day(Path(source.path), source.settings)


@st.cache_resource(max_entries=2, show_spinner=False)
def load_day(source: Source) -> ScreenDay:
    day, settings = _analyze(source), source.settings
    refs = Path(source.data) / REFS
    reports, flags = mask_ships(day.cleaned, refs), mask_ships(day.flags, refs)
    alerts = build_alerts(flags, settings)
    flags["why"] = [explain(flag) for flag in day.flags.itertuples()]
    pieces = build_pieces(reports, settings.longest_gap_minutes, set(flags["source_row_end"]))
    pieces["path"] = pieces["path"].map(thin_path)
    return ScreenDay(day.loading.source_file, settings.test_days.role_of(_date(source)), settings,
                     reports, pieces, summarize_ships(pieces), flags, alerts, day.cleaning,
                     day.rule)


@st.cache_resource(max_entries=2, show_spinner="Planting fake jumps in a copy and scoring them.")
def load_score(source: Source) -> DayScore:
    """The score of this day. On the final test day, only the result that was saved counts."""
    day, settings = _analyze(source), source.settings
    score = score_day(day, settings)[0]
    if settings.test_days.role_of(_date(source)) == "final_test":
        check_final_result(result_text(day, "final_test", settings, score), Path(source.data),
                           _date(source))
    score.planted = mask_ships(score.planted, Path(source.data) / REFS)
    return score


def load_verdicts(source: Source, day: ScreenDay) -> Counter | None:
    """The hand-check verdicts, or None if there is no sheet yet. Not kept, so edits show."""
    path = sheet_path(Path(source.data), _date(source))
    if not path.exists():
        return None
    return count_verdicts(path, day.alerts, source.settings.planting.seed)


def _date(source: Source):
    return day_in_name(Path(source.path))
