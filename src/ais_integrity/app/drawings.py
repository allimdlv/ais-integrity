"""Small drawings for the home and rules pages, in the same colors as the player."""

from __future__ import annotations

from base64 import b64encode
from functools import lru_cache

from ais_integrity.app.simulation import player_data
from ais_integrity.settings import Settings
from ais_integrity.simulate import SCENARIOS

INK, SEA, LAND, TRAIL, SHIP, BLUE, FLAG = (
    "#15202B", "#E4EDF2", "#D5D8D3", "#8FA9BA", "#4E6A7F", "#0B5A94", "#BF3F06")


def _svg(width: int, height: int, body: str, label: str, style: str) -> str:
    """A drawing as a picture inside the page. Streamlit removes plain SVG from st.html."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
           f'width="{width}" height="{height}" font-family="Arial, sans-serif" '
           f'font-size="13">{body}</svg>')
    return (f'<img alt="{label}" src="data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}" '
            f'style="display:block;{style}">')


SCENE = f"width:100%;background:{SEA};border-radius:10px"


def _line(a, b, color: str, more: str = "") -> str:
    return (f'<path d="M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" stroke="{color}" '
            f'stroke-width="2.5" {more}/>')


def _dot(p, color: str, radius: float = 4.5) -> str:
    return f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{radius}" fill="{color}"/>'


@lru_cache(maxsize=2)
def big_jump(settings: Settings) -> str:
    """The Big jump simulation at its end, drawn from the reports that the rule tested."""
    data = player_data(SCENARIOS["big-jump"], settings)
    width, height, unit = 640, 420, 58

    def at(x, y):
        return width / 2 + (x + 1.0) * unit, height / 2 - (y - 0.9) * unit

    body = "".join(
        '<path fill="{}" fill-rule="evenodd" d="{}"/>'.format(LAND, "".join(
            "M" + "L".join("{:.1f} {:.1f}".format(*at(*point)) for point in ring) + "Z"
            for ring in rings)) for rings in data["land"])
    flagged = [step for step in data["steps"] if step["verdict"] == "flagged"]
    for step in data["steps"]:
        if step["from"] and step not in flagged:
            body += _line(at(**step["from"]), at(step["x"], step["y"]), TRAIL)
    for step in flagged:
        a, b = at(**step["from"]), at(step["x"], step["y"])
        body += _line(a, b, FLAG) + _dot(a, FLAG) + _dot(b, FLAG)
    for ship in data["ships"]:
        x, y, heading = ship["track"][-1]
        x, y = at(x, y)
        body += (f'<path transform="translate({x:.1f} {y:.1f}) rotate({heading:.0f})" '
                 f'd="M0 -15Q7 -6 6 3V12H-6V3Q-7 -6 0 -15Z" fill="{SHIP}"/>')
    if flagged:
        x, y = at(flagged[0]["x"], flagged[0]["y"])
        body += (f'<text x="{x:.1f}" y="{y - 14:.1f}" text-anchor="middle" fill="{FLAG}" '
                 f'style="font-size:17px;font-weight:600;stroke:{SEA};stroke-width:5px;'
                 f'paint-order:stroke">Needs {flagged[0]["shown"]} knots</text>')
    return _svg(width, height, body, "A ship's track with one report far away from the others", SCENE)


def rule() -> str:
    """Two reports a minute apart that are 4 nautical miles apart."""
    a, b, c = (24, 98), (58, 92), (206, 38)
    text = '<text x="{}" y="{}" text-anchor="middle" fill="' + INK + '">{}</text>'
    return _svg(250, 130, (
        _line(a, b, TRAIL) + _line(b, c, FLAG) + _dot(a, TRAIL) + _dot(b, FLAG) + _dot(c, FLAG)
        + text.format(58, 114, "14:00") + text.format(206, 24, "14:01")
        + text.format(184, 90, "4 nm in 1 minute")),
        "Two reports a minute apart are 4 nautical miles apart", SCENE)


def map_key() -> str:
    """What each mark on the simulation's map means."""
    left, right = (4, 12), (40, 12)
    marks = (
        (_line(left, right, TRAIL) + _dot(left, TRAIL, 3) + _dot(right, TRAIL, 3),
         "Reports that passed"),
        (_line(left, right, FLAG) + _dot(left, FLAG, 4) + _dot(right, FLAG, 4),
         "Reports that were flagged"),
        (_line(left, right, TRAIL, 'stroke-dasharray="2 7"'), "Silent for too long to judge"),
        (f'<circle cx="22" cy="12" r="5" fill="#fff" stroke="{BLUE}" stroke-width="2.5"/>',
         "The report being tested"),
        (f'<rect x="17" y="7" width="10" height="10" fill="#fff" stroke="{INK}" '
         'stroke-width="1.5"/>', "Where the ship really was, shown at the end"))
    return "".join(
        '<div style="display:flex;gap:12px;align-items:center;padding:5px 0;font-size:14px">'
        f'{_svg(44, 24, mark, "", "flex:none")}<span>{meaning}</span></div>' for mark, meaning in marks)
