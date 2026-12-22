# AIS Integrity Checker

Ships broadcast their identity, position and speed by radio through AIS (Automatic Identification
System), and receivers generally take those reports at face value. This project builds a program
that flags location reports that don't make sense in **public** vessel-tracking data, and measures
how often it is right, including its misses and false alarms.

A flag is a **position anomaly**, not an accusation. Faulty equipment, GPS interference, bad data
and deliberate falsification can look the same, and this tool cannot prove which one happened.

**Receive-only.** Nothing in this repository transmits. All fake reports are planted in files.

## Status

In development. **No detection rule exists yet, and there are no results to report.**

Version 1 will check one rule: whether the speed needed between two consecutive reports from a
ship is impossibly high. It will use NOAA Marine Cadastre 2025 daily files for San Francisco Bay,
with separate days for building, setting the limit and final testing.

What exists today:

- `ais-load-noaa`: reads one NOAA daily file, keeps the test area, converts it to a common record
  format and counts every row it leaves out.
- **Track map:** shows one day of ship tracks with masked ship IDs. Tracks are
  not checked for anomalies yet.
- **Data cleaning:** removes reports with no ship or time and exact repeats, and counts them.
  Odd-looking reports are counted but kept, because they may be real anomalies.

Two live-feed tools are also here, parked until a later version:

- `ais-record`: records live AIS from aisstream.io to local JSON Lines files, and logs when the
  connection was up, so feed outages are not mistaken for vessels going silent.
- `ais-summary`: coverage report on recorded files. Its GOOD / THIN / WEAK / INSUFFICIENT verdict
  uses judgment-call thresholds, not a standard.

## Setup (Linux / WSL)

Requires Python 3.12 or later.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Loading a NOAA file

```bash
mkdir -p data/noaa
curl -f -o data/noaa/ais-2025-06-11.csv.zst \
  https://noaaocm.blob.core.windows.net/ais/csv2/csv2025/ais-2025-06-11.csv.zst
ais-load-noaa data/noaa/ais-2025-06-11.csv.zst
```

The download is about 278 MB. The test area is set in `config.yaml`. The command prints the file's
SHA-256 checksum: if it differs between two people, they are not using the same data.

## Seeing the map

```bash
streamlit run src/ais_integrity/app/map.py -- data/noaa/ais-2025-06-11.csv.zst
```

Run it from the project folder. It opens at `http://localhost:8501`, on your computer only, and
works offline. The optional street map background needs internet.

Ship IDs are replaced with random references. The list linking the two is kept in
`data/private/`, which is git-ignored: never share it. Masking hides the ID, not the ship, because
exact times and positions can still be matched to the public NOAA file.

## Recording live data (optional)

The recorder reads the API key from the `AISSTREAM_API_KEY` environment variable only. Keep the
key in a git-ignored `.env` file (`AISSTREAM_API_KEY=...`) and load it into your shell without
typing it, so it never lands in shell history:

```bash
set -a; source .env; set +a
ais-record --area manila --minutes 30 --out data/check_manila
ais-summary data/check_manila
```

Raw recordings stay in `data/` (git-ignored) and may contain real vessel identities. They are
never committed or published.

## Layout

```
config.yaml          settings, such as the test area
src/ais_integrity/   package code: settings, live-feed tools
  loaders/           one file per data source
  masking.py         random references in place of ship IDs
  clean/             bad-data checks and counts
  app/               track map
tests/               pytest suite; synthetic fixtures only, network blocked
```
