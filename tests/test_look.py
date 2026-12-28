"""Tests for the colors and drawings. How it all looks still has to be checked by eye."""

import base64
import re
import tomllib

import pytest

from ais_integrity.app import colors, drawings, map as maps
from ais_integrity.app.main import BRAND
from ais_integrity.app.simulation import PLAYER, player_data
from ais_integrity.settings import load_settings
from ais_integrity.simulate import SCENARIOS

from helpers import CONFIG

SETTINGS = load_settings(CONFIG)


def test_the_colors_that_are_written_down_twice_agree():
    css = dict(re.findall(r"--([\w-]+): (#\w{6});", (PLAYER / "player.css").read_text("utf-8")))
    for name, color in {"ink": colors.INK, "soft": colors.SOFT, "line": colors.LINE,
                        "edge": colors.EDGE, "panel": colors.PANEL, "accent": colors.ACCENT,
                        "on-accent": colors.ON_ACCENT, "chosen": colors.CHOSEN_ROW,
                        "flag": colors.FLAG, "sea": colors.PAGE, "glow": colors.GLOW,
                        "dots": colors.DOTS, "ship": colors.SHIP}.items():
        assert css[name] == color.lower(), name
    theme = tomllib.loads((CONFIG.parent / ".streamlit/config.toml").read_text("utf-8"))["theme"]
    assert (theme["primaryColor"], theme["textColor"], theme["backgroundColor"],
            theme["secondaryBackgroundColor"]) == (
        colors.ACCENT, colors.INK, colors.PAGE, colors.PANEL)


@pytest.mark.parametrize("name, used", [
    ("logo.svg", {colors.INK, colors.FLAG}), ("logo-on-light.svg", {colors.PAGE, colors.FLAG}),
    ("icon.svg", {colors.INK, colors.PAGE, colors.FLAG})])
def test_the_logo_uses_the_app_colors_and_never_lime(name, used):
    assert set(re.findall(r"#\w{6}", (BRAND / name).read_text("utf-8"))) == used


def contrast(one, other):
    def light(color):
        parts = [part / 255 for part in colors.rgb(color)]
        parts = [p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("text, behind, least", [
    (colors.INK, colors.PANEL, 4.5), (colors.SOFT, colors.PANEL, 4.5),
    (colors.ACCENT, colors.CHOSEN_ROW, 4.5), (colors.ON_ACCENT, colors.ACCENT, 4.5),
    (colors.FLAG, colors.GLOW, 3), (colors.SHIP, colors.GLOW, 3), (colors.EDGE, colors.PANEL, 3),
])  # the levels that the web accessibility guidelines (WCAG AA) ask of text and of marks
def test_everything_stands_out_enough(text, behind, least):
    assert contrast(text, behind) >= least


@pytest.mark.parametrize("key", SCENARIOS)
def test_a_small_map_shows_flags_only_where_the_rule_flagged(key):
    picture = re.search(r"base64,([^\"]+)", drawings.small_map(key, SETTINGS)).group(1)
    flagged = [step for step in player_data(SCENARIOS[key], SETTINGS)["steps"]
               if step["verdict"] == "flagged"]
    assert (colors.FLAG in base64.b64decode(picture).decode()) == bool(flagged)


def test_land_is_drawn_only_where_there_is_land():
    square_with_a_hole = [[(0, 0), (40, 0), (40, 40), (0, 40)], [(10, 10), (30, 10), (30, 30), (10, 30)]]
    drawn = drawings._land(square_with_a_hole, 60, 60, 10)
    # A grid of 4 by 4 middles is on the square, and 2 by 2 of those are in the hole.
    assert drawn.count("M") == 16 - 4


def test_a_judged_report_carries_its_evidence():
    steps = player_data(SCENARIOS["same-second"], SETTINGS)["steps"]
    flagged = next(step for step in steps if step["verdict"] == "flagged")
    assert flagged["gap"] == "0 s, counted as 1" and flagged["distance"].endswith(" nm")
    assert f"{flagged['distance']} in 0 s, counted as 1, needs" in flagged["working"]
    assert steps[0]["gap"] is None and steps[0]["distance"] is None


def test_the_maps_bring_their_own_land_unless_the_street_map_has_it():
    view = maps.view_of_area(SETTINGS.area)
    assert [layer.id for layer in maps.make_deck([], view).layers] == ["land"]
    assert maps.make_deck([], view, street_map=True).layers == []
