"""
Replace real ship IDs with random reference numbers, such as ship-0187.

The numbers are random, not calculated from the ID. A hash would be easy to reverse: there are
only a billion nine-digit IDs, so anyone could hash them all and look one up. A fixed random
seed would be no better, because the code and the NOAA files are both public.

The list linking IDs to references is therefore a secret. It is stored in the git-ignored data/
folder, and reused so that a ship keeps the same reference on every run.

LIMIT: masking hides the ID, not the ship. Someone with the public NOAA file can match a masked
track's exact times and positions to the original row. Before publishing, remove exact times and
positions as well, or use made-up data.
"""

from __future__ import annotations

import csv
import fcntl
import io
import re
import secrets
from pathlib import Path

import pandas as pd

from ais_integrity.files import write_private

DEFAULT_REFS_PATH = Path("data/private/ship_refs.csv")
HEADER = ["ship_id", "vessel_ref"]
REF_PATTERN = re.compile(r"ship-\d{4,}")


class MaskingError(ValueError):
    """The reference list can't be trusted, so nothing may be shown."""


def _read_refs(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
    except (UnicodeDecodeError, csv.Error) as e:
        raise MaskingError(f"{path} is damaged") from e
    if not rows or rows[0] != HEADER or any(len(r) != 2 for r in rows):
        raise MaskingError(f"{path} is damaged")
    refs = dict(rows[1:])
    # Two ships sharing a reference would be drawn as one ship, jumping between two places.
    if len(refs) != len(rows) - 1 or len(set(refs.values())) != len(refs):
        raise MaskingError(f"{path} lists a ship or a reference twice")
    if not all(REF_PATTERN.fullmatch(ref) for ref in refs.values()):
        raise MaskingError(f"{path} holds something that is not a reference")
    return refs


def _write_refs(path: Path, refs: dict[str, str]) -> None:
    text = io.StringIO(newline="")
    csv.writer(text).writerows([HEADER, *sorted(refs.items(), key=lambda item: item[1])])
    write_private(path, text.getvalue())


def _refs_for(ships: list[str], path: Path) -> dict[str, str]:
    """The reference of every ship. New ships get one, and the list is saved."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Two commands at once could both add ships, and the last one to save would undo the other.
    # The lock makes the second wait for the first. It is released when the file closes.
    with open(path.with_name(path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        refs = _read_refs(path)
        new_ships = [ship for ship in ships if ship not in refs]
        if new_ships:
            # Pick from far more numbers than there are ships, so gaps reveal nothing.
            size = 9_999
            while size < 2 * (len(refs) + len(new_ships)):
                size = size * 10 + 9
            used = set(refs.values())
            free = [ref for n in range(1, size + 1) if (ref := f"ship-{n:04d}") not in used]
            refs.update(zip(new_ships, secrets.SystemRandom().sample(free, len(new_ships))))
            _write_refs(path, refs)
    return refs


def mask_ships(table: pd.DataFrame, refs_path: Path = DEFAULT_REFS_PATH) -> pd.DataFrame:
    """Return a copy with vessel_ref in place of ship_id. A missing ID stays missing."""
    refs = _refs_for(list(table["ship_id"].dropna().unique()), refs_path)
    masked = table.drop(columns="ship_id")
    masked.insert(0, "vessel_ref", table["ship_id"].map(refs).astype("string"))
    return masked
