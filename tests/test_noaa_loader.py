"""Tests for the NOAA loader. Every file here is made up inside the test; no ship is real."""

import hashlib
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
import zstandard

from helpers import CONFIG, noaa_row, write_day

from ais_integrity.loaders import COMMON_COLUMNS, LoadError
from ais_integrity.loaders.noaa import day_in_name, load_noaa, main, open_day
from ais_integrity.settings import Area, load_settings

BAY = Area(lat_min=37.4, lat_max=38.2, lon_min=-122.6, lon_max=-121.9)
HEADER = ("mmsi,base_date_time,longitude,latitude,sog,cog,heading,vessel_name,imo,call_sign,"
          "vessel_type,status,length,width,draft,cargo,transceiver")


def row(mmsi="999000001", time="2025-06-11 00:00:04", lon="-122.4", lat="37.8", sog="12.5",
        cog="90.0", name="TEST SHIP", ship_type="60"):
    return f"{mmsi},{time},{lon},{lat},{sog},{cog},90,{name},,,{ship_type},0,30,10,2.0,60,A"


def write(tmp_path, *rows, header=HEADER, ending="\r\n"):
    path = tmp_path / "ais-2025-06-11.csv.zst"
    text = ending.join([header, *rows]) + ending
    path.write_bytes(zstandard.ZstdCompressor().compress(text.encode()))
    return path


def load(tmp_path, *rows, **kwargs):
    table, report = load_noaa(write(tmp_path, *rows, **kwargs), BAY)
    # True for every load: no line may disappear without being counted.
    assert report.rows_read == (report.malformed + report.unusable_position
                                + report.outside_area + report.kept)
    assert len(table) == report.kept
    assert list(table.columns) == COMMON_COLUMNS
    return table, report


def test_converts_a_row_to_the_common_record(tmp_path):
    table, _ = load(tmp_path, row())
    r = table.iloc[0]
    assert r.ship_id == "999000001"
    assert r.time_utc == pd.Timestamp("2025-06-11 00:00:04", tz="UTC")
    assert (r.latitude, r.longitude) == (37.8, -122.4)
    assert (r.reported_speed_kn, r.course_deg, r.ship_type) == (12.5, 90.0, 60)
    assert r.source_name == "noaa-marine-cadastre"
    assert (r.source_file, r.source_row) == ("ais-2025-06-11.csv.zst", 2)


def test_columns_are_found_by_name_not_position(tmp_path):
    table, _ = load(tmp_path, "60,37.8,-122.4,999000001,2025-06-11 00:00:04,1.0,2.0",
                    header="vessel_type,latitude,longitude,mmsi,base_date_time,sog,cog")
    assert (table.latitude[0], table.longitude[0]) == (37.8, -122.4)


def test_keeps_only_the_area(tmp_path):
    table, report = load(tmp_path, row(), row(lat="25.7", lon="-80.2"), row(lat="37.4"),
                         row(lat="37.3999"))
    assert (report.kept, report.outside_area) == (2, 2)
    assert list(table.source_row) == [2, 4]


def test_empty_values_stay_missing_and_zero_stays_zero(tmp_path):
    table, report = load(tmp_path, row(sog="", cog="", ship_type=""), row(sog="0.0"))
    assert table.loc[0, ["reported_speed_kn", "course_deg", "ship_type"]].isna().all()
    assert table.reported_speed_kn[1] == 0.0
    assert report.unreadable_values == 0


def test_the_code_for_speed_not_available_is_not_read_as_a_speed(tmp_path):
    table, report = load(tmp_path, row(sog="102.3"), row(sog="102.2"))
    assert pd.isna(table.reported_speed_kn[0]) and table.reported_speed_kn[1] == 102.2
    assert report.unreadable_values == 0


def test_unreadable_values_become_missing_and_are_counted(tmp_path):
    table, report = load(tmp_path, row(sog="fast", time="yesterday", cog="nan"))
    assert table[["reported_speed_kn", "time_utc", "course_deg"]].isna().all(axis=None)
    assert (report.kept, report.unreadable_values) == (1, 3)


@pytest.mark.parametrize("lat, lon", [
    ("", "-122.4"), ("37.8", ""), ("abc", "-122.4"), ("nan", "-122.4"), ("inf", "-122.4"),
    ("91", "-122.4"), ("37.8", "181"),
])
def test_unusable_positions_are_counted(tmp_path, lat, lon):
    _, report = load(tmp_path, row(lat=lat, lon=lon))
    assert (report.kept, report.unusable_position) == (0, 1)


def test_sorts_by_ship_then_time_but_keeps_original_line_numbers(tmp_path):
    table, _ = load(tmp_path,
                    row(mmsi="999000002", time="2025-06-11 00:05:00"),
                    row(mmsi="999000001", time="2025-06-11 00:09:00"),
                    row(mmsi="999000002", time="2025-06-11 00:01:00"))
    assert list(table.source_row) == [3, 4, 2]


def test_quoted_names_do_not_shift_the_columns(tmp_path):
    table, _ = load(tmp_path, row(name='"TEST ""A"", SHIP"'))
    assert table.ship_type[0] == 60


def test_bad_lines_are_counted_and_do_not_affect_their_neighbours(tmp_path):
    table, report = load(tmp_path, row(), row(name='"NEVER CLOSED'), "too,short",
                         row() + ",extra", "", row())
    assert (report.malformed, report.kept) == (4, 2)
    assert list(table.source_row) == [2, 7]


def test_last_line_without_a_line_ending_is_kept(tmp_path):
    path = tmp_path / "f.csv.zst"
    path.write_bytes(zstandard.ZstdCompressor().compress(f"{HEADER}\n{row()}".encode()))
    assert load_noaa(path, BAY)[1].kept == 1


def test_no_reports_in_the_area_gives_an_empty_table_with_the_same_types(tmp_path):
    full, _ = load(tmp_path, row())
    empty, report = load(tmp_path, row(lat="0"))
    assert (report.kept, report.outside_area) == (0, 1)
    assert empty.dtypes.equals(full.dtypes)


def test_same_file_gives_the_same_result(tmp_path):
    path = write(tmp_path, *(row(time="2025-06-11 00:00:04", sog=str(i)) for i in range(20)))
    first, second = load_noaa(path, BAY), load_noaa(path, BAY)
    pd.testing.assert_frame_equal(first[0], second[0])
    assert first[1] == second[1]
    assert first[1].sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_file_stored_as_several_compressed_frames_is_read_in_full(tmp_path):
    path = tmp_path / "f.csv.zst"
    text = f"{HEADER}\n{row()}\n{row()}\n".encode()
    compress = zstandard.ZstdCompressor().compress
    path.write_bytes(compress(text[:200]) + compress(text[200:]))
    assert load_noaa(path, BAY)[1].kept == 2


# --- Files that must be refused --------------------------------------------------------------

def test_missing_column_is_refused_by_name(tmp_path):
    with pytest.raises(LoadError, match="missing expected columns: latitude"):
        load(tmp_path, row(), header=HEADER.replace("latitude", "LAT"))


def test_duplicate_column_is_refused(tmp_path):
    with pytest.raises(LoadError, match="same name"):
        load(tmp_path, row(), header=HEADER.replace("cargo", "latitude"))


def test_interrupted_download_is_refused(tmp_path):
    path = write(tmp_path, *(row(sog=str(i)) for i in range(5000)))
    data = path.read_bytes()
    path.write_bytes(data[:len(data) // 2])
    with pytest.raises(LoadError, match="incomplete"):
        load_noaa(path, BAY)


def test_empty_wrong_and_missing_files_are_refused(tmp_path):
    path = tmp_path / "f.csv.zst"
    path.write_bytes(b"")
    with pytest.raises(LoadError, match="incomplete"):
        load_noaa(path, BAY)
    path.write_bytes(b"<html>not found</html>")
    with pytest.raises(LoadError, match="damaged"):
        load_noaa(path, BAY)
    with pytest.raises(LoadError, match="cannot read"):
        load_noaa(tmp_path / "nope", BAY)


def test_endless_line_is_refused(tmp_path):
    path = tmp_path / "f.csv.zst"
    path.write_bytes(zstandard.ZstdCompressor().compress(b"x" * 10_000_000))
    with pytest.raises(LoadError, match="long line"):
        load_noaa(path, BAY)


# --- Command ----------------------------------------------------------------------------------

def test_command_prints_counts_but_no_ship_details(tmp_path, capsys):
    assert main([str(write(tmp_path, row())), "--config", str(CONFIG)]) == 0
    out = capsys.readouterr().out
    assert "Kept:              1" in out
    assert "999000001" not in out and "TEST SHIP" not in out


def test_command_explains_a_bad_file_and_exits_with_an_error(tmp_path, capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([str(tmp_path / "ais-2025-06-11.csv.zst"), "--config", str(CONFIG)])
    assert exit_info.value.code == 1
    assert "cannot read" in capsys.readouterr().err


# --- Which day may be opened ------------------------------------------------------------------

def settings(locked=False):
    return replace(load_settings(CONFIG), limit_locked=locked)


def test_the_final_day_is_refused_without_opening_it(tmp_path):
    # The file does not exist. "final test day", not "cannot read", proves nobody tried to open it.
    with pytest.raises(LoadError, match="final test day"):
        open_day(tmp_path / "ais-2025-10-15.csv.zst", settings())


def final_day_rows(folder, day):
    row = noaa_row("999000001", "00:00:00", 37.5).replace("2025-06-11", "2025-10-15")
    return write_day(folder, row, day=day)


def test_the_final_day_is_refused_under_another_name(tmp_path):
    with pytest.raises(LoadError, match="final test day"):
        open_day(final_day_rows(tmp_path, "2025-06-11"), settings())


def test_the_final_day_opens_once_the_limit_is_locked(tmp_path):
    table, _ = open_day(final_day_rows(tmp_path, "2025-10-15"), settings(locked=True))
    assert len(table) == 1


def test_a_file_from_another_day_than_its_name_is_refused(tmp_path):
    path = write_day(tmp_path, noaa_row("999000001", "00:00:00", 37.5), day="2025-06-12")
    with pytest.raises(LoadError, match="another day"):
        open_day(path, settings())


@pytest.mark.parametrize("name", [
    "data.csv.zst", "ais-2025-06-11.csv", "ais-2025-13-45.csv.zst", "ais-2025-06-11.csv.zst\n",
    "ais-2025-06-11.csv.zst.csv.zst", "![x](http:evil).csv.zst"])
def test_other_file_names_are_refused(name):
    with pytest.raises(LoadError, match="file name must look like"):
        day_in_name(Path(name))
