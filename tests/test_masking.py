"""Tests for ship ID masking. All IDs are made up."""

import re

import pandas as pd
import pytest

from ais_integrity.masking import MaskingError, mask_ships


def ships(*ids):
    return pd.DataFrame({"ship_id": pd.array(ids, dtype="string"), "latitude": 37.8})


def test_ids_are_replaced_and_every_ship_gets_its_own_reference(tmp_path):
    masked = mask_ships(ships("999000001", "999000002", "999000001"), tmp_path / "refs.csv")
    refs = list(masked["vessel_ref"])
    assert "ship_id" not in masked.columns
    assert "999000001" not in masked.to_csv()
    assert all(re.fullmatch(r"ship-\d{4}", r) for r in refs)
    assert refs[0] == refs[2] != refs[1]


def test_a_ship_keeps_its_reference_when_new_ships_arrive(tmp_path):
    path = tmp_path / "refs.csv"
    first = mask_ships(ships("999000001"), path)["vessel_ref"][0]
    later = mask_ships(ships("999000002", "999000001"), path)["vessel_ref"]
    assert later[1] == first != later[0]


def test_references_are_random_not_calculated_from_the_id(tmp_path):
    ids = [f"9990{n:05d}" for n in range(50)]
    a = mask_ships(ships(*ids), tmp_path / "a.csv")["vessel_ref"]
    b = mask_ships(ships(*ids), tmp_path / "b.csv")["vessel_ref"]
    assert list(a) != list(b)


def test_missing_id_stays_missing(tmp_path):
    masked = mask_ships(ships("999000001", None), tmp_path / "refs.csv")
    assert list(masked["vessel_ref"].isna()) == [False, True]


def test_the_list_is_readable_only_by_its_owner(tmp_path):
    path = tmp_path / "private" / "refs.csv"
    mask_ships(ships("999000001"), path)
    assert path.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("text", [
    "",
    "wrong,header\n",
    "ship_id,vessel_ref\n999000001\n",
    "ship_id,vessel_ref\n999000001,ship-0001\n999000002,ship-0001\n",  # shared reference
    "ship_id,vessel_ref\n999000001,ship-0001\n999000001,ship-0002\n",  # ship listed twice
    "ship_id,vessel_ref\n999000001,999000001\n",                       # would show the real ID
])
def test_damaged_list_is_refused(tmp_path, text):
    path = tmp_path / "refs.csv"
    path.write_text(text)
    with pytest.raises(MaskingError):
        mask_ships(ships("999000001"), path)
