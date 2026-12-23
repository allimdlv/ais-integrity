"""
Turn flags into alerts, and alerts into JSON Lines, CSV and GeoJSON.

- JSON Lines, one alert per line, for security tools such as Wazuh and Elastic.
- CSV for spreadsheets.
- GeoJSON for maps such as QGIS and ArcGIS.

Alerts hold masked ship references only. That hides the ID, not the ship: exact times, positions and
source rows can still be matched to NOAA's public file. Keep these files private.
"""

from __future__ import annotations

import csv
import io
import json

import pandas as pd

from ais_integrity.rules.impossible_speed import POSSIBLE_CAUSES, RULE_ID, RULE_VERSION
from ais_integrity.settings import Settings

# An analogy: MITRE does not mention AIS on either page.
ATTACK_REF = "T1692.002, T0832 (possible technique if malicious)"


def confidence(flag, settings: Settings) -> tuple[str, str]:
    """Return low, medium or high, and the reason. A label with fixed rules, not a probability.

    It answers one question: how hard is it to explain this flag without a wrong position? A fast
    ship, or a time that is off by a minute, is an ordinary explanation.
    """
    rules, limit = settings.confidence, flag.speed_limit_kn
    # max() can't be trusted with missing values, so leave those out first.
    reported = [s for s in (flag.reported_speed_start_kn, flag.reported_speed_end_kn)
                if pd.notna(s)]
    if reported and max(reported) > 0:
        time_needed_s = flag.distance_nm / max(reported) * 3600
        if time_needed_s - flag.gap_s <= rules.small_time_fault_s:
            # No ship is fast enough to be in two places in the same second.
            explanation = ("a small error in the time" if flag.gap_s == 0
                           else "a fast ship or a small error in the time")
            return "low", (f"At the {max(reported):.0f} knots it reported, the ship needs "
                           f"{time_needed_s:.0f} seconds for this distance. The reports are "
                           f"{flag.gap_s:.0f} seconds apart, so {explanation} could explain it.")
    if flag.speed_kn >= rules.high_from_times_limit * limit:
        return "high", (f"The speed needed is at least {rules.high_from_times_limit:g} times the "
                        "limit, and the reported speed does not explain it.")
    return "medium", (f"The speed needed is less than {rules.high_from_times_limit:g} times the "
                      "limit, and the reported speed does not explain it.")


def build_alerts(flags: pd.DataFrame, settings: Settings) -> list[dict]:
    """One alert per flag. Expects masked flags, and refuses a table that still has real IDs."""
    if "ship_id" in flags:
        raise ValueError("mask the ships first: alerts must not hold real ship IDs")
    alerts = []
    for number, flag in enumerate(flags.itertuples(), start=1):
        label, reason = confidence(flag, settings)
        alerts.append({
            "alert_id": f"r1-{number:06d}",
            "event_id": f"r1-event-{flag.event:06d}",
            "rule_id": RULE_ID, "rule_version": RULE_VERSION,
            "vessel_ref": flag.vessel_ref,
            "time_start": _iso(flag.time_start), "time_end": _iso(flag.time_end),
            "position_start": {"lat": flag.latitude_start, "lon": flag.longitude_start},
            "position_end": {"lat": flag.latitude_end, "lon": flag.longitude_end},
            "distance_nm": round(flag.distance_nm, 3), "gap_s": int(flag.gap_s),
            "speed_kn": round(flag.speed_kn, 1), "speed_limit_kn": flag.speed_limit_kn,
            "confidence": label, "confidence_reason": reason,
            "possible_causes": list(POSSIBLE_CAUSES),
            "source_file": flag.source_file,
            "source_rows": [int(flag.source_row_start), int(flag.source_row_end)],
            "attack_ref": ATTACK_REF,
        })
    return alerts


def _iso(time: pd.Timestamp) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def _flat(alert: dict) -> dict:
    """One plain value per field, for formats that have no lists or nested fields."""
    flat = {}
    for name, value in alert.items():
        if isinstance(value, dict):
            flat |= {f"{name}_{part}": number for part, number in value.items()}
        elif isinstance(value, list):
            flat[name] = "; ".join(map(str, value))
        else:
            flat[name] = value
    return flat


def to_json_lines(alerts: list[dict]) -> str:
    # allow_nan=False: NaN is not JSON, and some readers would refuse the whole file.
    return "".join(json.dumps(alert, allow_nan=False) + "\n" for alert in alerts)


def to_csv(alerts: list[dict]) -> str:
    # No cell can start a spreadsheet formula: every text here is written by this program, and
    # the loader only accepts file names of one fixed pattern.
    out = io.StringIO(newline="")
    columns = list(_flat(alerts[0])) if alerts else ["alert_id"]
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(map(_flat, alerts))
    return out.getvalue()


def to_geojson(alerts: list[dict]) -> str:
    """One line per flagged pair. GeoJSON is always WGS 84, with longitude first."""
    return json.dumps({"type": "FeatureCollection", "features": [{
        "type": "Feature", "id": alert["alert_id"],
        "geometry": {"type": "LineString", "coordinates": [
            [alert["position_start"]["lon"], alert["position_start"]["lat"]],
            [alert["position_end"]["lon"], alert["position_end"]["lat"]]]},
        "properties": _flat(alert),
    } for alert in alerts]}, allow_nan=False, indent=1) + "\n"


FORMATS = {"jsonl": to_json_lines, "csv": to_csv, "geojson": to_geojson}
