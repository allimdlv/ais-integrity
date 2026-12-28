"""The app's colors, for everything that Python draws.

player/player.css and .streamlit/config.toml can't read this file, so they repeat some of these. A
test checks that they agree.

Lime means "chosen, or being tested". Pink-red means "flagged". Neither is used for anything else, so
that an ordinary ship never looks suspicious. No ship is ever green, because a ship that was not
flagged has not been proven right.
"""

PAGE = "#04121F"  # also the water
PANEL = "#17232F"
GLOW = "#0C2C4A"  # the lighter middle of the water
LINE = "#2A3947"
EDGE = "#5E7486"  # around things you can press
INK = "#F1F6FA"
SOFT = "#9FB2C1"  # hints
ACCENT = "#D9EC4A"
ON_ACCENT = "#111C05"
FLAG = "#FF4B6E"
SHIP = "#9CC3DF"
DOTS = "#6C8AA1"  # land
CHOSEN_ROW = "#2F3C36"


def rgb(color: str) -> list[int]:
    """The three numbers that the map library wants."""
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]
