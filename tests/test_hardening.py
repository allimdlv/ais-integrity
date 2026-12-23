"""Bad, damaged and hostile input. Every ship is made up."""

import importlib
import os
import random
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import pandas as pd
import pytest
import yaml
import zstandard

from helpers import CONFIG, HEADER, day_with_one_moved_point, noaa_row, write_day

from ais_integrity.app import launch
from ais_integrity.loaders import LoadError, noaa
from ais_integrity.masking import MaskingError, mask_ships
from ais_integrity.pipeline import analyze_day
from ais_integrity.settings import SettingsError, load_settings

SETTINGS = load_settings(CONFIG)


# --- Data files -------------------------------------------------------------------------------

def test_a_file_that_unpacks_to_far_too_much_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(noaa, "MAX_UNPACKED_BYTES", 10_000_000)
    path = tmp_path / "ais-2025-06-11.csv.zst"
    bomb = (HEADER + "\n").encode() + b"\n" * 200_000_000
    path.write_bytes(zstandard.ZstdCompressor().compress(bomb))
    assert path.stat().st_size < 50_000  # tiny on disk
    with pytest.raises(LoadError, match="far more data"):
        analyze_day(path, SETTINGS)


def test_too_many_reports_are_refused_not_cut_off(tmp_path, monkeypatch):
    monkeypatch.setattr(noaa, "MAX_KEPT_REPORTS", 3)
    with pytest.raises(LoadError, match="more than 3 reports"):
        analyze_day(day_with_one_moved_point(tmp_path), SETTINGS)


def test_a_folder_or_a_pipe_is_refused_without_waiting(tmp_path):
    folder, pipe = tmp_path / "ais-2025-06-11.csv.zst", tmp_path / "ais-2025-06-12.csv.zst"
    folder.mkdir()
    os.mkfifo(pipe)
    for path in (folder, pipe):
        with pytest.raises(LoadError, match="not a normal file"):
            analyze_day(path, SETTINGS)


@pytest.mark.parametrize("ship", ["=1+1", "99900000", "9990000011", "٩٩٩٠٠٠٠٠١",
                                  "<b>999</b>"])
def test_a_ship_id_that_is_not_nine_digits_counts_as_missing(tmp_path, ship):
    day = analyze_day(write_day(tmp_path, noaa_row(ship, "00:00:00", 37.5)), SETTINGS)
    assert day.loading.unreadable_values == day.cleaning.missing_ship == 1


@pytest.mark.parametrize("latitude", ["3_7.5", "３７.５", "0x25", "37,5", "nan", "1e999"])
def test_numbers_in_a_strange_form_are_not_read(tmp_path, latitude):
    day = analyze_day(write_day(tmp_path, noaa_row("999000001", "00:00:00", latitude)), SETTINGS)
    assert day.loading.kept == 0
    assert day.loading.unusable_position + day.loading.malformed == 1


@pytest.mark.parametrize("seed", range(40))
def test_random_damage_never_crashes_the_program(tmp_path, seed):
    """A damaged file either loads with every line counted, or stops with a clear error."""
    dice = random.Random(seed)
    rows = [noaa_row("999000001", f"00:{minute:02d}:00", 37.5 + minute / 1000)
            for minute in range(60)]
    text = bytearray("\n".join([HEADER, *rows]).encode())
    for _ in range(dice.randint(1, 60)):
        text[dice.randrange(len(text))] = dice.choice([*b'",\n\r\0-.e9 ', dice.randrange(256)])
    data = bytearray(zstandard.ZstdCompressor().compress(bytes(text)))
    if seed % 4 == 0:  # also damage the compressed file itself
        data[dice.randrange(len(data))] ^= 1 << dice.randrange(8)
    path = tmp_path / "ais-2025-06-11.csv.zst"
    path.write_bytes(data)
    try:
        report = analyze_day(path, SETTINGS).loading
    except LoadError:
        return
    assert report.rows_read == (report.malformed + report.unusable_position
                                + report.outside_area + report.kept)


# --- Settings ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "[" * 20_000,                       # nested too deep
    "a: " + "x" * 100_000,              # too large
    "!!python/object/apply:os.system ['true']",
    "x: 2025-99-99",                    # looks like a date, but isn't one
    "\x00",
    CONFIG.read_text().replace("speed_limit_knots: 50", "speed_limit_knots: 1" + "0" * 400),
], ids=["deep", "large", "code", "date", "zero byte", "huge number"])
def test_hostile_settings_are_refused(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(SettingsError):
        load_settings(path)


def test_settings_that_repeat_themselves_endlessly_are_refused_quickly(tmp_path):
    # Ten short lines that would print as billions of values.
    lines = ["a0: &a0 [1, 1]"] + [f"a{n}: &a{n} [{', '.join([f'*a{n - 1}'] * 10)}]"
                                  for n in range(1, 10)]
    data = yaml.safe_dump({k: v for k, v in yaml.safe_load(CONFIG.read_text()).items()
                           if k != "speed_limit_knots"})
    path = tmp_path / "config.yaml"
    path.write_text("\n".join(lines) + "\nspeed_limit_knots: *a9\n" + data)
    with pytest.raises(SettingsError) as error:
        load_settings(path)
    assert len(str(error.value)) < 500


# --- Ship references --------------------------------------------------------------------------

def _mask(job):
    first, path = job
    table = pd.DataFrame({"ship_id": pd.array([f"{first + n:09d}" for n in range(50)],
                                              dtype="string")})
    return list(mask_ships(table, path)["vessel_ref"])


def test_two_commands_at_once_do_not_undo_each_other(tmp_path):
    path = tmp_path / "refs.csv"
    jobs = [(first, path) for first in range(0, 800, 50)]
    with ProcessPoolExecutor(2, mp_context=get_context("spawn")) as pool:
        given = list(pool.map(_mask, jobs))
    assert len({ref for refs in given for ref in refs}) == 800
    assert [_mask(job) for job in jobs] == given  # nothing was lost


def test_a_reference_list_that_is_not_text_is_refused(tmp_path):
    path = tmp_path / "refs.csv"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(MaskingError, match="damaged"):
        mask_ships(pd.DataFrame({"ship_id": ["999000001"]}), path)


# --- Starting the app -------------------------------------------------------------------------

def test_the_app_is_only_ever_reachable_from_this_computer(tmp_path):
    parts = launch.command(tmp_path / "; rm -rf x")
    assert "--server.address=localhost" in parts and "--client.showErrorDetails=none" in parts
    assert parts[-2:] == ["--", str(tmp_path / "; rm -rf x")]  # one argument, never a command


def test_the_app_explains_a_missing_file():
    with pytest.raises(SystemExit) as stop:
        launch.main(["nope.csv.zst"])
    assert stop.value.code == 1


# --- Every command ----------------------------------------------------------------------------

@pytest.mark.parametrize("module", ["check", "export.command", "score.command",
                                    "score.hand_check"])
def test_commands_explain_a_folder_they_cannot_write_to(tmp_path, module, capsys):
    command = importlib.import_module(f"ais_integrity.{module}")
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where a folder is needed")
    args = [str(day_with_one_moved_point(tmp_path)), "--config", str(CONFIG)]
    if module == "check":
        assert command.main(args) == 0  # writes nothing
        return
    with pytest.raises(SystemExit) as stop:
        command.main([*args, "--data", str(blocked)])
    assert stop.value.code == 1
    assert capsys.readouterr().err.startswith("Error: ")


def test_export_explains_when_only_its_own_folder_is_blocked(tmp_path, capsys):
    (tmp_path / "exports").write_text("a file where a folder is needed")
    command = importlib.import_module("ais_integrity.export.command")
    with pytest.raises(SystemExit) as stop:
        command.main([str(day_with_one_moved_point(tmp_path)), "--config", str(CONFIG),
                      "--data", str(tmp_path)])
    assert stop.value.code == 1
    assert capsys.readouterr().err.startswith("Error: ")
