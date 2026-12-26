"""Build the maps. No text, no controls: those belong to the pages."""

from __future__ import annotations

import json
import math
from functools import cache
from pathlib import Path

import pandas as pd
import pydeck as pdk

from ais_integrity.app.tracks import is_tiny
from ais_integrity.rules.impossible_speed import round_speed
from ais_integrity.settings import Area

# Orange means "flagged" and nothing else, so an ordinary ship never looks suspicious.
TRACK_BLUE = [78, 106, 127]
NAVY = [11, 90, 148]
FLAG_ORANGE = [191, 63, 6]
INK = [21, 32, 43]
WHITE = [255, 255, 255]
LAND = [213, 216, 211]
SEA = "#E4EDF2"

STREET_MAP = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"
# An empty style written out in full. With no style at all, Streamlit quietly fetches CARTO's map.
# "%23" is "#", which would otherwise end the address.
BLANK_MAP = ('data:application/json,{"version":8,"sources":{},"layers":[{"id":"sea",'
             '"type":"background","paint":{"background-color":"%23' + SEA[1:] + '"}}]}')

# Land around the Bay, simplified from NOAA's public Medium Resolution Shoreline. Each shape is a
# list of rings, [longitude, latitude]: the outline first, then any holes. Only for finding your
# way: it is off by 50 metres or more in places, and no rule uses it.
COAST = Path(__file__).with_name("coast.json")
# The typeface of the rest of the app. The map's own default is a typewriter face.
FONT = pdk.types.String('"Source Sans", sans-serif')

# Approximate positions, only to help a reader find their way without a background map.
# The last value says which end of the name touches the place, so that names stay off the water.
PLACES = pd.DataFrame([
    ("Golden Gate Bridge", -122.4783, 37.8199, "end"),
    ("San Francisco", -122.3937, 37.7655, "end"), ("Oakland", -122.2712, 37.8044, "start"),
    ("Richmond", -122.3477, 37.9358, "start"), ("Vallejo", -122.2566, 38.1041, "end"),
    ("Redwood City", -122.2364, 37.4852, "start"),
], columns=["name", "longitude", "latitude", "anchor"])

# The size the view is fitted to. The real width depends on the reader's window.
MAP_WIDTH, MAP_HEIGHT = 480, 560


def view_of(latitudes: list[float], longitudes: list[float], closest_zoom: float = 13,
            space: float = 1.5) -> pdk.ViewState:
    """A view that fits all the given points with some space around them."""
    middle = (min(latitudes) + max(latitudes)) / 2
    # At zoom 0 the whole world, 360 degrees, is 512 pixels wide. Each zoom level doubles that.
    # A degree of latitude is drawn taller than one of longitude, by 1 / cos(latitude).
    wide = (max(longitudes) - min(longitudes)) / MAP_WIDTH
    tall = (max(latitudes) - min(latitudes)) / math.cos(math.radians(middle)) / MAP_HEIGHT
    degrees_per_pixel = max(wide, tall) * space
    zoom = closest_zoom
    if degrees_per_pixel > 0:
        zoom = min(closest_zoom, math.log2(360 / 512 / degrees_per_pixel))
    return pdk.ViewState(latitude=middle, longitude=(min(longitudes) + max(longitudes)) / 2,
                         zoom=round(zoom, 2))


def view_of_area(area: Area) -> pdk.ViewState:
    return view_of([area.lat_min, area.lat_max], [area.lon_min, area.lon_max], space=1.02)


def track_layers(pieces: pd.DataFrame, name: str, color: list[int], opacity: float,
                 width: int) -> list[pdk.Layer]:
    """Lines for pieces with two or more reports, dots for pieces too small to see as a line.

    A ship at anchor gets both: the dot shows where it is, and the line its small movements when
    the reader zooms in.
    """
    data = pd.DataFrame({
        "path": pieces["path"], "point": pieces["path"].str[0], "reports": pieces["reports"],
        "tip": pieces["vessel_ref"].astype(str) + "\n" + pieces["start"].dt.strftime("%H:%M")
        + " to " + pieces["end"].dt.strftime("%H:%M") + " UTC\n"
        + pieces["reports"].astype(str) + " reports",
    })
    return [
        pdk.Layer("PathLayer", data[data["reports"] > 1], id=f"{name}-lines", get_path="path",
                  get_color=color, opacity=opacity, get_width=width, width_units="'pixels'",
                  pickable=True),
        pdk.Layer("ScatterplotLayer", data[data["path"].map(is_tiny).astype(bool)], id=f"{name}-dots",
                  get_position="point", get_fill_color=color, opacity=opacity,
                  get_radius=width + 1, radius_units="'pixels'", pickable=True),
    ]


def ship_layers(pieces: pd.DataFrame, chosen: pd.DataFrame) -> list[pdk.Layer]:
    """Every piece as a thin blue line, and the chosen pieces as thick navy lines on top."""
    layers = track_layers(pieces, "all", TRACK_BLUE, 0.45 if chosen.empty else 0.18, 2)
    if not chosen.empty:
        layers += track_layers(chosen, "chosen", NAVY, 1.0, 4)
    return layers


def flag_layers(flags: pd.DataFrame, chosen_event: int) -> list[pdk.Layer]:
    """Each flagged pair as two rings joined by a line. The chosen event is filled and numbered."""
    layers = []
    for name, part in (("flags", flags[flags["event"] != chosen_event]),
                       ("event", flags[flags["event"] == chosen_event])):
        is_chosen = name == "event"
        lines = pd.DataFrame({
            "start": part[["longitude_start", "latitude_start"]].to_numpy().tolist(),
            "end": part[["longitude_end", "latitude_end"]].to_numpy().tolist(),
            "tip": [f"Event {f.event}, {f.vessel_ref}\n"
                    f"Needs {round_speed(f.speed_kn, f.speed_limit_kn):g} knots"
                    for f in part.itertuples()],
        })
        ends = pd.DataFrame({"point": [*lines["start"], *lines["end"]],
                             "tip": [*lines["tip"], *lines["tip"]]})
        layers += [
            pdk.Layer("LineLayer", lines, id=f"{name}-lines", get_source_position="start",
                      get_target_position="end", get_color=FLAG_ORANGE,
                      get_width=4 if is_chosen else 2, width_units="'pixels'", pickable=True),
            pdk.Layer("ScatterplotLayer", ends, id=f"{name}-rings", get_position="point",
                      stroked=True, get_fill_color=FLAG_ORANGE if is_chosen else WHITE,
                      get_line_color=FLAG_ORANGE, get_radius=6 if is_chosen else 4,
                      radius_units="'pixels'", get_line_width=2, line_width_units="'pixels'",
                      pickable=True),
        ]
        if is_chosen and len(part):
            label = pd.DataFrame({"text": [f"Event {chosen_event}"], "point": [
                max(ends["point"], key=lambda point: point[1])]})  # above the northernmost ring
            layers.append(pdk.Layer("TextLayer", label, id="event-label", get_text="text",
                                    get_position="point", get_color=FLAG_ORANGE, get_size=16, font_family=FONT,
                                    get_pixel_offset=[0, -24], background=True,
                                    get_background_color=[*WHITE, 230]))
    return layers


def plant_layers(plant, pairs: pd.DataFrame) -> list[pdk.Layer]:
    """A planted jump: hollow square for the original, filled diamond for the planted position.

    The lines lead from the planted position to the reports before and after it. Orange still means
    flagged, so a caught jump has at least one orange line and a missed one has none.
    """
    lines = pd.DataFrame({
        "start": pairs[["longitude_start", "latitude_start"]].to_numpy().tolist(),
        "end": pairs[["longitude_end", "latitude_end"]].to_numpy().tolist(),
        "color": [FLAG_ORANGE if flagged else INK for flagged in pairs["flagged"]],
        "tip": [f"Needs {speed:.1f} knots" if pd.notna(speed) else "Not judged: too long a gap"
                for speed in pairs["speed_kn"]],
    })
    marks = pd.DataFrame([
        ("\u25a1", [plant.longitude_original, plant.latitude_original], "Original position",
         [0, -26]),
        ("\u25c6", [plant.longitude_planted, plant.latitude_planted], "Planted position",
         [0, 26]),
    ], columns=["shape", "point", "tip", "offset"])
    return [
        pdk.Layer("LineLayer", lines, id="plant-lines", get_source_position="start",
                  get_target_position="end", get_color="color", get_width=3,
                  width_units="'pixels'", pickable=True),
        pdk.Layer("TextLayer", marks, id="plant-marks", get_text="shape", get_position="point",
                  get_color=INK, get_size=30, character_set=pdk.types.String("\u25a1\u25c6"),
                  pickable=True),
        pdk.Layer("TextLayer", marks, id="plant-names", get_text="tip", get_position="point",
                  get_color=INK, get_size=15, font_family=FONT,
                  get_pixel_offset="offset",
                  background=True, get_background_color=[*WHITE, 230]),
    ]


@cache
def _land() -> tuple[dict, ...]:
    return tuple({"shape": shape} for shape in json.loads(COAST.read_text()))


def land_layer() -> pdk.Layer:
    return pdk.Layer("PolygonLayer", list(_land()), id="land", get_polygon="shape",
                     get_fill_color=LAND, stroked=False)


def place_layer() -> pdk.Layer:
    return pdk.Layer("TextLayer", PLACES, id="places", get_text="name", get_color=INK, font_family=FONT,
                     get_position=["longitude", "latitude"], get_size=14,
                     get_text_anchor="anchor")


def make_deck(layers: list[pdk.Layer], view: pdk.ViewState, street_map: bool = False) -> pdk.Deck:
    return pdk.Deck(
        layers=layers if street_map else [land_layer(), *layers], initial_view_state=view,
        map_provider="carto" if street_map else None,
        map_style=STREET_MAP if street_map else BLANK_MAP, tooltip={"text": "{tip}"},
    )
