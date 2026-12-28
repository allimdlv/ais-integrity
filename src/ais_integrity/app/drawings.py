"""Small drawings for the home and rules pages, in the same colors as the player."""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Callable
from functools import lru_cache

import numpy as np

from ais_integrity.app.colors import ACCENT, DOTS, FLAG, GLOW, INK, PAGE, SHIP
from ais_integrity.app.simulation import player_data
from ais_integrity.settings import Settings
from ais_integrity.simulate import SCENARIOS


def _svg(width: int, height: int, body: str, label: str, style: str) -> str:
    """A drawing as a picture inside the page. Streamlit removes plain SVG from st.html."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
           f'width="{width}" height="{height}" font-family="Arial, sans-serif" '
           f'font-size="13">{body}</svg>')
    return (f'<img alt="{label}" src="data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}" '
            f'style="display:block;{style}">')


WATER = f"background:radial-gradient(80% 90% at 50% 60%,{GLOW},{PAGE})"
# The land fades out at both sides, so the picture runs into the page.
FADE = "mask-image:linear-gradient(90deg,transparent,#000 18%,#000 86%,transparent)"
HULL = "M0 -15Q7 -6 6 3V12H-6V3Q-7 -6 0 -15Z"


def _line(a, b, color: str, more: str = "") -> str:
    return (f'<path d="M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" stroke="{color}" '
            f'stroke-width="2.5" {more}/>')


def _dot(p, color: str, radius: float = 4.5) -> str:
    return f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{radius}" fill="{color}"/>'


def _halo(p, color: str, radius: float) -> str:
    return (f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{radius}" fill="{color}" '
            'fill-opacity=".27"/>')


def _land(rings: list, width: int, height: int, gap: int) -> str:
    """Land as a grid of small squares: one wherever the middle of the square is on land.

    A point is on land if a line from it to the right crosses the coast an odd number of times.
    """
    x, y = np.meshgrid(np.arange(gap / 2, width, gap), np.arange(gap / 2, height, gap))
    on_land = np.zeros(x.shape, dtype=bool)
    for ring in rings:
        ends = np.array(ring)
        for (x1, y1), (x2, y2) in zip(ends, np.roll(ends, -1, axis=0)):
            if y1 != y2:
                on_land ^= ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
    size = gap / 2
    squares = "".join(f"M{a - size / 2:g} {b - size / 2:g}h{size:g}v{size:g}h-{size:g}z"
                      for a, b in zip(x[on_land], y[on_land]))
    return f'<path fill="{DOTS}" fill-opacity=".5" d="{squares}"/>'


def _scene(data: dict, at: Callable, width: int, height: int, gap: int, ship_size: float) -> str:
    """The end of a simulation: the land, the tracks, what was flagged, and the ships."""
    body = _land([[at(*point) for point in ring] for rings in data["land"] for ring in rings],
                 width, height, gap)
    flagged = [step for step in data["steps"] if step["verdict"] == "flagged"]
    for step in data["steps"]:
        if step["from"] and step not in flagged:
            # Dashed where the ship was silent for too long to judge, as in the player.
            body += _line(at(**step["from"]), at(step["x"], step["y"]), SHIP,
                          'stroke-dasharray="2 7"' if step["verdict"] == "not judged" else "")
    for step in flagged:
        a, b = at(**step["from"]), at(step["x"], step["y"])
        body += _halo(b, FLAG, gap * 1.8) + _line(a, b, FLAG) + _dot(a, FLAG) + _dot(b, FLAG)
    for ship in data["ships"]:
        x, y, heading = ship["track"][-1]
        x, y = at(x, y)
        body += (f'<path transform="translate({x:.1f} {y:.1f}) rotate({heading:.0f}) '
                 f'scale({ship_size})" d="{HULL}" fill="{SHIP}" stroke="{PAGE}" '
                 'stroke-width="2"/>')
    return body


@lru_cache(maxsize=2)
def big_jump(settings: Settings) -> str:
    """The Big jump simulation at its end, drawn from the reports that the rule tested."""
    data = player_data(SCENARIOS["big-jump"], settings)
    width, height, unit = 760, 470, 62

    def at(x, y):
        return width / 2 + (x + 1.0) * unit, height / 2 - (y - 0.9) * unit

    body = _scene(data, at, width, height, 9, 1.25)
    flagged = [step for step in data["steps"] if step["verdict"] == "flagged"]
    if flagged:
        x, y = at(flagged[0]["x"], flagged[0]["y"])
        body += (f'<text x="{x:.1f}" y="{y - 20:.1f}" text-anchor="middle" fill="{FLAG}" '
                 f'style="font-size:20px;font-weight:700;stroke:{PAGE};stroke-width:6px;'
                 f'paint-order:stroke">Needs {flagged[0]["shown"]} knots</text>')
    return _svg(width, height, body, "A ship's track with one report far away from the others",
                f"width:100%;-webkit-{FADE};{FADE}")


@lru_cache(maxsize=32)
def small_map(key: str, settings: Settings) -> str:
    """A simulation at its end, close up on the ship with the fault. Its name stands below it."""
    data = player_data(SCENARIOS[key], settings)
    width, height = 280, 160
    odd = {step["ship"] for step in data["steps"]
           if step["really"] or step["verdict"] in ("flagged", "not judged")}
    points = [(step["x"], step["y"]) for step in data["steps"]
              if len(odd) != 1 or step["ship"] in odd]
    points += [ship["track"][-1][:2] for ship in data["ships"] if len(odd) != 1 or ship["ref"] in odd]
    (left, bottom), (right, top) = np.min(points, axis=0), np.max(points, axis=0)
    unit = min(90, (width - 46) / (right - left), (height - 40) / (top - bottom))

    def at(x, y):
        return (width / 2 + (x - (left + right) / 2) * unit,
                height / 2 - (y - (bottom + top) / 2) * unit)

    return _svg(width, height, _scene(data, at, width, height, 6, 0.8), "",
                f"width:100%;height:auto;{WATER}")


def rule() -> str:
    """Two reports a minute apart that are 4 nautical miles apart."""
    a, b, c = (24, 98), (58, 92), (206, 38)
    text = '<text x="{}" y="{}" text-anchor="middle" fill="' + INK + '">{}</text>'
    return _svg(250, 130, (
        _line(a, b, SHIP) + _line(b, c, FLAG) + _dot(a, SHIP) + _dot(b, FLAG) + _dot(c, FLAG)
        + text.format(58, 114, "14:00") + text.format(206, 24, "14:01")
        + text.format(184, 90, "4 nm in 1 minute")),
        "Two reports a minute apart are 4 nautical miles apart",
        f"width:100%;border-radius:10px;{WATER}")


def map_key() -> str:
    """What each mark on the simulation's map means."""
    left, right = (4, 12), (40, 12)
    marks = (
        (_line(left, right, SHIP) + _dot(left, SHIP, 3) + _dot(right, SHIP, 3),
         "Reports that passed"),
        (_line(left, right, FLAG) + _dot(left, FLAG, 4) + _dot(right, FLAG, 4),
         "Reports that were flagged"),
        (_line(left, right, SHIP, 'stroke-dasharray="2 7"'), "Silent for too long to judge"),
        (f'<circle cx="22" cy="12" r="5" fill="#fff" stroke="{ACCENT}" stroke-width="2.5"/>',
         "The report being tested"),
        (f'<rect x="17" y="7" width="10" height="10" fill="#fff"/>', "Where the ship really was, shown at the end"))
    return "".join(
        '<div style="display:flex;gap:12px;align-items:center;padding:5px 0;font-size:14px">'
        f'{_svg(44, 24, mark, "", "flex:none")}<span>{meaning}</span></div>' for mark, meaning in marks)
