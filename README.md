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

What exists today are two live-feed tools, parked until a later version:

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
src/ais_integrity/   package code (recorder, connection log, summary)
tests/               pytest suite; synthetic fixtures only, network blocked
```
