# AIS Integrity Monitor

AIS (Automatic Identification System) has no authentication: any transmitter can claim any
vessel identity (MMSI) and any position. Coast guards and port authorities still rely on it for
maritime domain awareness. This project builds rule-based checks that flag spoofed, cloned and
physically impossible AIS reports in **public** vessel-tracking data, and measures how well those
checks work, including their false positives.

**Receive-only.** Nothing in this repository transmits RF or interfaces with a transmitter. All
attack data is synthetic and injected in software.

## Status

Week 0 of 6: repository foundation. What exists today:

- `ais-record`: records live AIS from aisstream.io to local JSON Lines files.
  It also logs when the connection was up (`connections.jsonl`), so feed outages are not
  mistaken for vessels going silent.
- `ais-summary`: coverage report on recorded files: observed time, report intervals per
  vessel, and how many vessels have enough position reports to form a track. The verdict
  (GOOD / THIN / WEAK / INSUFFICIENT) uses judgment-call thresholds, not a standard.

No detections exist yet, and there are no results to report.

## Setup (Linux / WSL)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Recording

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
src/ais_integrity/   package code (recorder, summary)
tests/               pytest suite; synthetic fixtures only, network blocked
```
