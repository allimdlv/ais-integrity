"""One simulation as a KML file, which Google Earth and ArcGIS can open."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pandas as pd

from ais_integrity.rules.impossible_speed import round_speed
from ais_integrity.simulate.run import Run
from ais_integrity.simulate.scenarios import MIDDLE_LATITUDE, MIDDLE_LONGITUDE, Scenario, to_degrees

ICONS = "https://maps.google.com/mapfiles/kml/shapes/"
# KML writes a color as transparency, blue, green, red.
STYLES = {"passed": ("ffffffff", 3, "placemark_circle.png", 0.6),
          "flagged": ("ff003ff0", 5, "placemark_circle.png", 0.9),
          "truth": ("ff00e5ff", 2, "placemark_square.png", 0.8)}
VIEW_HEIGHT_M = 26_000


def to_kml(scenario: Scenario, run: Run, limit: float) -> str:
    """Every report, what the rule said about it, and where the ship really was."""
    root = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    document = ET.SubElement(root, "Document")
    _text(document, "name", f"{scenario.name} (made-up ships)")
    _text(document, "description", (
        f"A simulation. No real ship is shown. Orange: flagged, because it needed more than "
        f"{limit:g} knots. White: not flagged. Yellow: where the ship really was."))
    look = ET.SubElement(document, "LookAt")
    for tag, value in (("longitude", MIDDLE_LONGITUDE), ("latitude", MIDDLE_LATITUDE),
                       ("range", VIEW_HEIGHT_M)):
        _text(look, tag, str(value))
    for name, (color, width, icon, size) in STYLES.items():
        _style(document, name, color, width, icon, size)

    kinds = {ship.ref: ship.kind for ship in scenario.ships}
    places = run.steps.set_index("source_row")[["latitude", "longitude"]]
    for ref, steps in run.steps.groupby("ship_id"):
        folder = ET.SubElement(document, "Folder")
        _text(folder, "name", kinds[ref])
        for step in steps.itertuples():
            _add_step(folder, kinds[ref], step, places, limit)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _add_step(folder: ET.Element, kind: str, step, places: pd.DataFrame, limit: float) -> None:
    here = (step.latitude, step.longitude)
    style = "flagged" if step.verdict == "flagged" else "passed"
    time = f"{step.time_utc:%H:%M:%S}"
    if step.verdict != "first":
        if pd.notna(step.speed_kn):
            says = (f"{step.distance_nm:.2f} nautical miles in {step.gap_s:.0f} seconds needs "
                    f"{round_speed(step.speed_kn, limit):g} knots. The limit is {limit:g}.")
        else:
            says = f"Silent for {step.gap_s / 60:.1f} minutes, too long to judge."
        _placemark(folder, f"{kind}, {step.verdict}", says, style,
                   [tuple(places.loc[step.source_row_start]), here])
    _placemark(folder, f"{kind} {time}", f"Made-up report. It gave a speed of "
               f"{step.reported_speed_kn:g} knots.", style, [here])
    if (step.x, step.y) != (step.true_x, step.true_y):
        really = to_degrees(step.true_x, step.true_y)
        _placemark(folder, f"{kind}, really here at {time}", "", "truth", [really])
        _placemark(folder, f"{kind}, error at {time}", "", "truth", [really, here])


def _placemark(folder: ET.Element, name: str, about: str, style: str,
               places: list[tuple[float, float]]) -> None:
    """A point for one place, a line for two."""
    mark = ET.SubElement(folder, "Placemark")
    _text(mark, "name", name)
    _text(mark, "description", about)
    _text(mark, "styleUrl", f"#{style}")
    shape = ET.SubElement(mark, "Point" if len(places) == 1 else "LineString")
    if len(places) > 1:
        _text(shape, "tessellate", "1")  # lie on the ground
    # KML puts longitude first.
    _text(shape, "coordinates", " ".join(f"{lon:.5f},{lat:.5f}" for lat, lon in places))


def _style(document: ET.Element, name: str, color: str, width: int, icon: str, size: float) -> None:
    style = ET.SubElement(document, "Style", id=name)
    dot = ET.SubElement(style, "IconStyle")
    _text(dot, "color", color)
    _text(dot, "scale", str(size))
    _text(ET.SubElement(dot, "Icon"), "href", ICONS + icon)
    _text(ET.SubElement(style, "LabelStyle"), "scale", "0")  # a name for every report is too much
    line = ET.SubElement(style, "LineStyle")
    _text(line, "color", color)
    _text(line, "width", str(width))


def _text(parent: ET.Element, tag: str, value: str) -> None:
    ET.SubElement(parent, tag).text = value
