"""Turn masked reports into track pieces that a map can draw. No screen code here."""

from __future__ import annotations

from collections.abc import Collection

import pandas as pd

PIECE_COLUMNS = ["vessel_ref", "start", "end", "reports", "path"]

THIN_DEGREES = 0.0002  # about 20 metres
# On a map of the whole area this is about 2 pixels, too short to see as a line.
TINY_DEGREES = 0.002  # about 200 metres


def build_pieces(masked: pd.DataFrame, longest_gap_minutes: float,
                 flagged_rows: Collection[int] = ()) -> pd.DataFrame:
    """Join each ship's reports into pieces, starting a new piece after a long silence.

    Without the split, a ship that left the area and came back hours later would get a straight
    line between the two points, possibly across land, that looks just like a position anomaly.

    A piece also ends at a flagged pair, because the map draws those in their own way.
    flagged_rows holds the source row of the second report in each flagged pair.

    A piece's path is a list of [longitude, latitude] points, the order map tools expect. Reports
    with no ship or no time can't be placed on a track, so they are left out here.
    """
    placed = masked.dropna(subset=["vessel_ref", "time_utc"]).sort_values(
        ["vessel_ref", "time_utc", "source_row"])
    # The first row has no row before it, so its answer is missing: treat that as "no".
    same_ship = placed["vessel_ref"].eq(placed["vessel_ref"].shift()).fillna(False).astype(bool)
    gap = placed["time_utc"].diff()
    starts_piece = ~same_ship | (gap > pd.Timedelta(minutes=longest_gap_minutes)) | (
        placed["source_row"].isin(flagged_rows))

    pieces = []
    # cumsum counts the starts so far, which gives every piece its own number.
    for _, piece in placed.groupby(starts_piece.cumsum()):
        pieces.append((piece["vessel_ref"].iloc[0], piece["time_utc"].iloc[0],
                       piece["time_utc"].iloc[-1], len(piece),
                       piece[["longitude", "latitude"]].to_numpy().tolist()))
    return pd.DataFrame(pieces, columns=PIECE_COLUMNS)


def thin_path(path: list[list[float]]) -> list[list[float]]:
    """Leave out points within about 20 metres of the last one kept. For drawing only.

    A ship at anchor sends hundreds of reports from the same spot. Sending them all to the browser
    made every click slow, and nobody can see them apart on the map.
    """
    kept = [path[0]]
    for point in path[1:-1]:
        if abs(point[0] - kept[-1][0]) > THIN_DEGREES or abs(point[1] - kept[-1][1]) > THIN_DEGREES:
            kept.append(point)
    return kept + path[-1:] if len(path) > 1 else kept


def is_tiny(path: list[list[float]]) -> bool:
    """True if a line along this path would be too short to see on a map of the whole area."""
    longitudes, latitudes = zip(*path)
    return (max(longitudes) - min(longitudes) <= TINY_DEGREES
            and max(latitudes) - min(latitudes) <= TINY_DEGREES)


def summarize_ships(pieces: pd.DataFrame) -> pd.DataFrame:
    """One line per ship, busiest first: the table version of the map."""
    ships = pieces.groupby("vessel_ref", as_index=False).agg(
        reports=("reports", "sum"), pieces=("reports", "size"),
        first=("start", "min"), last=("end", "max"))
    return ships.sort_values(["reports", "vessel_ref"], ascending=[False, True],
                             ignore_index=True)
