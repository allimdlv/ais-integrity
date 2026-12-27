"""Test one scenario with the real speed rule, then mark the result against the answer key."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ais_integrity.rules.impossible_speed import flag_pairs, measure_pairs
from ais_integrity.simulate.scenarios import Fault, Scenario, make_reports

CAUGHT, MISSED, FALSE_ALARM = "Caught", "Missed", "False alarm"
# All that the rule may see. The answer key stays out.
COMMON_COLUMNS = ["ship_id", "time_utc", "latitude", "longitude", "reported_speed_kn",
                  "source_file", "source_row"]


@dataclass(frozen=True)
class Finding:
    """One line of the result: a fault that was caught or missed, or a false alarm."""

    result: str
    ship: str
    truth: str  # what was really wrong, in one sentence
    step: int  # the report to look at, counted from 0
    needed_kn: float | None  # the highest speed needed, or None if no pair was judged


@dataclass
class Run:
    steps: pd.DataFrame  # every report in the order it is tested, with the rule's answer
    findings: list[Finding]

    def count(self, result: str) -> int:
        return sum(finding.result == result for finding in self.findings)


def check_in_order(reports: pd.DataFrame, speed_limit_kn: float,
                  longest_gap_minutes: float) -> pd.DataFrame:
    """Every report in the order it was sent, with what the real rule says about it.

    `verdict` is first, passes, flagged or not judged. It is about the pair that a report makes
    with the same ship's report before it.
    """
    pairs = measure_pairs(reports[COMMON_COLUMNS], longest_gap_minutes)
    flags = flag_pairs(pairs, speed_limit_kn)

    answers = pairs.set_index("source_row_end")[["source_row_start", "gap_s", "distance_nm",
                                                 "speed_kn", "judged"]]
    steps = reports.join(answers, on="source_row").join(
        flags.set_index("source_row_end")["event"], on="source_row")
    steps = steps.sort_values(["time_utc", "source_row"], ignore_index=True)
    steps["verdict"] = "passes"
    steps.loc[steps["event"].notna(), "verdict"] = "flagged"
    steps.loc[steps["source_row_start"].isna(), "verdict"] = "first"
    steps.loc[steps["judged"].eq(False), "verdict"] = "not judged"
    return steps


def run_scenario(scenario: Scenario, speed_limit_kn: float, longest_gap_minutes: float) -> Run:
    reports = make_reports(scenario)
    steps = check_in_order(reports, speed_limit_kn, longest_gap_minutes)
    # The faults in either report of the pair.
    by_row = reports.set_index("source_row")["faults"]
    steps["pair_faults"] = [
        (*faults, *(by_row[start] if pd.notna(start) else ()))
        for faults, start in zip(steps["faults"], steps["source_row_start"])]
    return Run(steps, _mark(scenario, steps))


def _mark(scenario: Scenario, steps: pd.DataFrame) -> list[Finding]:
    """A fault is caught if any pair it is part of was flagged.

    Flags on two reports with nothing wrong are false alarms. Those in a row count as one.
    """
    pairs = steps[steps["verdict"] != "first"]
    findings = []
    for index, fault in enumerate(scenario.faults):
        own = pairs[[index in faults for faults in pairs["pair_faults"]]]
        flagged = own[own["verdict"] == "flagged"]
        silent = own[own["verdict"] == "not judged"]
        worst = own["speed_kn"].max()
        if len(flagged):
            step = flagged.index[0]
        elif len(silent):
            step = silent.index[0]
        else:
            step = own["speed_kn"].idxmax()
        findings.append(Finding(
            CAUGHT if len(flagged) else MISSED, fault.ship, describe(fault), int(step),
            None if len(silent) and not len(flagged) else float(worst)))

    clean = pairs[(pairs["verdict"] == "flagged") & (pairs["pair_faults"].str.len() == 0)]
    knots = {ship.ref: ship.knots for ship in scenario.ships}
    for _, event in clean.groupby("event"):
        ship = event["ship_id"].iloc[0]
        findings.append(Finding(
            FALSE_ALARM, ship, f"Nothing was wrong. It really did {knots[ship]:g} knots.",
            int(event.index[0]), float(event["speed_kn"].max())))
    return findings


def describe(fault: Fault) -> str:
    """What was really wrong, in one sentence."""
    distance = f"{fault.distance_nm:g} nautical miles"
    match fault.kind:
        case "jump":
            return f"One report was moved {distance}."
        case "drift":
            return f"The position drifted {distance} off course."
        case "twin":
            return f"One ID was in two places, {distance} apart."
        case "silence":
            return f"After the silence, the position was {distance} off."
        case "backwards":
            return "The position moved backwards."
        case "stuck":
            return "The position was stuck."
        case "clock":
            side = "early" if fault.seconds < 0 else "late"
            return f"The position was right. The clock was {abs(fault.seconds)} seconds {side}."
    raise ValueError(f"unknown fault: {fault.kind}")

