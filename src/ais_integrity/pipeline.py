"""The steps in order: load, clean, check. The command line and the screens both use this, so they
can never disagree about a result."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ais_integrity.clean import CleanReport, clean_reports
from ais_integrity.loaders.noaa import LoadReport, load_noaa
from ais_integrity.rules.impossible_speed import RuleReport, find_impossible_speeds
from ais_integrity.settings import Settings


@dataclass
class DayResult:
    """Everything known about one day. Tables here hold real ship IDs: mask before showing."""

    loading: LoadReport
    cleaned: pd.DataFrame
    cleaning: CleanReport
    flags: pd.DataFrame
    rule: RuleReport


def analyze_day(path: Path, settings: Settings) -> DayResult:
    table, loading = load_noaa(path, settings.area)
    cleaned, cleaning = clean_reports(table, settings.speed_limit_knots)
    flags, rule = find_impossible_speeds(cleaned, settings.speed_limit_knots,
                                         settings.longest_gap_minutes)
    return DayResult(loading, cleaned, cleaning, flags, rule)
