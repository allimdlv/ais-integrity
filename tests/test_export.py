"""Tests for the alerts and the three export formats. Every ship is made up."""

import csv
import io
import json
from types import SimpleNamespace

import pytest

from helpers import CONFIG, day_with_one_moved_point, noaa_row, write_day

from ais_integrity.export import build_alerts, confidence, to_csv, to_geojson, to_json_lines
from ais_integrity.export.command import main
from ais_integrity.masking import mask_ships
from ais_integrity.pipeline import analyze_day
from ais_integrity.settings import load_settings

SETTINGS = load_settings(CONFIG)


@pytest.fixture
def alerts(tmp_path):
    day = analyze_day(day_with_one_moved_point(tmp_path), SETTINGS)
    return build_alerts(mask_ships(day.flags, tmp_path / "refs.csv"), SETTINGS)


def test_an_alert_holds_every_field_in_the_project_document(alerts):
    assert len(alerts) == 2
    first = alerts[0]
    assert {"alert_id", "rule_id", "rule_version", "vessel_ref", "time_start", "time_end",
            "position_start", "position_end", "distance_nm", "gap_s", "speed_kn", "confidence",
            "possible_causes", "source_file", "source_rows", "attack_ref"} <= set(first)
    assert first["alert_id"] == "r1-000001"
    assert (first["time_start"], first["time_end"]) == ("2025-06-11T00:01:00Z",
                                                        "2025-06-11T00:02:00Z")
    assert first["position_end"] == {"lat": 37.9, "lon": -122.4}
    assert first["source_rows"] == [3, 4]  # the header is line 1
    assert alerts[1]["event_id"] == first["event_id"]


def test_real_ids_are_refused(tmp_path):
    day = analyze_day(day_with_one_moved_point(tmp_path), SETTINGS)
    with pytest.raises(ValueError, match="mask the ships first"):
        build_alerts(day.flags, SETTINGS)


# --- Confidence -------------------------------------------------------------------------------

@pytest.mark.parametrize("miles, gap_s, before, after, expected", [
    (1.12, 62, 33, 33, "low"),       # 122 s at 33 knots: one minute is missing
    (1.0, 60, 58, 59, "low"),        # the ship itself reports almost this speed
    (1.0, 60, None, 59, "low"),      # one usable speed is enough
    (5.0, 60, 10, 10, "high"),       # 300 knots, and 30 minutes at its own speed
    (5.0, 60, 0, 0, "high"),         # lying still explains nothing
    (5.0, 60, None, None, "high"),   # no reported speed to explain it with
    (1.25, 60, 10, 10, "medium"),    # 75 knots
])
def test_confidence_labels(miles, gap_s, before, after, expected):
    flag = SimpleNamespace(distance_nm=miles, gap_s=gap_s, speed_kn=miles / gap_s * 3600,
                           speed_limit_kn=50, reported_speed_start_kn=before,
                           reported_speed_end_kn=after)
    label, reason = confidence(flag, SETTINGS)
    assert label == expected and reason.endswith(".")


def test_a_fast_ship_never_explains_two_places_in_one_second():
    flag = SimpleNamespace(distance_nm=0.4, gap_s=0, speed_kn=1440, speed_limit_kn=50,
                           reported_speed_start_kn=25, reported_speed_end_kn=25)
    label, reason = confidence(flag, SETTINGS)
    assert label == "low" and "fast ship" not in reason


# --- Formats ----------------------------------------------------------------------------------

def test_json_lines_has_one_complete_alert_per_line(alerts):
    lines = to_json_lines(alerts).splitlines()
    assert [json.loads(line) for line in lines] == alerts


def test_csv_reads_back_with_the_same_values_and_no_formulas(alerts):
    rows = list(csv.DictReader(io.StringIO(to_csv(alerts))))
    assert [row["alert_id"] for row in rows] == ["r1-000001", "r1-000002"]
    assert float(rows[0]["position_end_lat"]) == 37.9
    assert rows[0]["source_rows"] == "3; 4"
    for row in rows:
        for name, value in row.items():
            # Longitudes are negative numbers. Any other cell starting like this is a formula.
            assert value[0] not in "=+@\t\r" and (value[0] != "-" or name.endswith("lon"))


def test_geojson_puts_longitude_first(alerts):
    data = json.loads(to_geojson(alerts))
    assert data["type"] == "FeatureCollection"
    line = data["features"][0]
    assert line["geometry"] == {"type": "LineString",
                                "coordinates": [[-122.4, 37.801], [-122.4, 37.9]]}
    assert line["properties"]["speed_kn"] == alerts[0]["speed_kn"]


def test_no_alerts_still_gives_valid_files():
    assert to_json_lines([]) == ""
    assert to_csv([]) == "alert_id\n"
    assert json.loads(to_geojson([]))["features"] == []


def test_a_missing_reported_speed_does_not_break_the_files(tmp_path):
    path = write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5, speed=""),
                     noaa_row("999000001", "00:01:00", 37.6, speed=""))
    alerts = build_alerts(mask_ships(analyze_day(path, SETTINGS).flags, tmp_path / "refs.csv"),
                          SETTINGS)
    assert "NaN" not in to_json_lines(alerts) + to_geojson(alerts)


# --- Command ----------------------------------------------------------------------------------

def test_command_saves_three_private_files_that_repeat_exactly(tmp_path, capsys):
    path = day_with_one_moved_point(tmp_path)
    saved = []
    for _ in range(2):
        assert main([str(path), "--config", str(CONFIG), "--data", str(tmp_path / "data")]) == 0
        files = sorted((tmp_path / "data" / "exports").iterdir())
        saved.append([f.read_bytes() for f in files])
    assert [f.name for f in files] == [f"alerts-2025-06-11.{ending}"
                                       for ending in ("csv", "geojson", "jsonl")]
    assert saved[0] == saved[1]
    assert all(b"999000001" not in content for content in saved[0])
    assert all(f.stat().st_mode & 0o077 == 0 for f in files)
    assert "Keep these files private" in capsys.readouterr().out
