# CLAUDE.md: AIS Integrity Monitor

Project briefing for Claude Code. Read this fully before acting in this repository.

## 1. What this project is

An open-source **AIS integrity monitor**: software that detects spoofed, cloned and anomalous
AIS (Automatic Identification System) messages in public vessel-tracking data, and measures how
well its detections work.

- **Owner:** Alli, a cyber officer. This is a personal portfolio project for LinkedIn, a resume
  and graduate-school applications. It extends an earlier capstone (an SDR-based AIS decoding
  pipeline using GNU Radio, a USRP B205mini and pyais). The SDR hardware is no longer available,
  so this project is **software-only**.
- **Why it matters:** AIS has no authentication. Any transmitter can claim any identity (MMSI)
  and position. Coast guards and port authorities rely on AIS for maritime domain awareness, so
  integrity checking is a real security problem in maritime OT.
- **Audience for the final repo:** security hiring managers, OT/ICS security engineers,
  graduate admissions. Quality bar: clean, tested, honestly evaluated, clearly documented.

## 2. Current status (as of 2026-11-17)

### Environment
- Windows + **WSL2 Ubuntu 24.04**. Project folder: `~/ais-integrity`.
- Python 3.12 virtual environment at `.venv/` (`source .venv/bin/activate`). Installed: `websockets`.
- Conda is also installed. Its `(base)` environment must be **deactivated** for this project
  (`conda deactivate`). Never mix conda and `.venv` packages here.
- A stale Microsoft SQL Server apt repo was disabled (moved to `~/mssql-repo-backup.list`).
  Leave it as is.

### Files that exist now
| File | Purpose |
| --- | --- |
| `ais_recorder.py` | Records live AIS from aisstream.io to JSON Lines files |
| `ais_summary.py` | Coverage report on recorded files, with a GOOD / THIN / WEAK verdict |
| `.env` | **SECRET.** Holds `AISSTREAM_API_KEY`. Never read, print, copy or commit it |
| `.gitignore` | Excludes `.env`, `.venv/`, `data/` (verify `__pycache__/` is also present) |
| `data/` | Raw recordings. Git-ignored. May contain `test_sg/` and `check_manila/` |
| `RECORDING_LOG.md` | May exist. Human log of recording runs and observations |

### Results so far
- **Singapore Strait test (2026-11-11), 2.1 min:** 101 messages, 94 unique vessels
  (74 PositionReport, 21 ShipStaticData, 5 StandardClassBPositionReport). Setup confirmed working.
- **Key finding:** the free aisstream.io feed is heavily thinned, at about 1 report per vessel
  per ~2 minutes, versus a real Class A rate of one every 2 to 10 seconds underway. Detections
  must tolerate multi-minute gaps between fixes on this source, or they will produce false
  positives (fake "teleports" and "dark gaps").
- **Manila Bay 30-minute coverage check:** result not yet recorded. Ask Alli for it if needed.
- **Git/GitHub:** not set up yet.

## 3. How the existing scripts work

### `ais_recorder.py`
- Connects to `wss://stream.aisstream.io/v0/stream` with the `websockets` library
  (permessage-deflate compression is on by default, which the service expects).
- Sends the subscription **immediately** after connecting. The service closes connections that
  don't subscribe within 3 seconds.
- Subscription: `{"APIKey", "BoundingBoxes": [[[lat_min, lon_min], [lat_max, lon_max]]],
  "FilterMessageTypes": [...]}`. **Latitude comes before longitude.**
- Default message types: `PositionReport`, `ShipStaticData`, `StandardClassBPositionReport`,
  `ExtendedClassBPositionReport`. `--all-types` drops the filter.
- Area presets: `manila`, `batangas`, `cebu`, `ph` (whole archipelago). Or `--bbox`.
- Skips the server's `SubscriptionConfirmation` (prints it; does not save it).
- Adds `_received_utc` to each message. Writes one JSON object per line into
  `data/<out>/ais_YYYYMMDD_HHUTC.jsonl` (one file per UTC hour).
- Prints a status line every 60 s and a summary on exit. `--minutes N` stops automatically.
- Reconnects with exponential backoff (2 s up to 60 s). Ctrl+C or SIGTERM stops cleanly.
- Service limits: max 3 connections per account/IP, at most 1 subscription update per second,
  no SLA, no replay of missed messages, browser connections not allowed.

### `ais_summary.py`
- Reads every `*.jsonl` in a folder (default `data/raw`).
- Reports: message counts by type, unique MMSIs, time span, average messages per hour,
  lat/lon spread, top 10 vessels.
- Verdict from unique vessels per hour: GOOD ≥ 40, THIN 10–39, WEAK < 10. These thresholds are
  rough judgment calls, not a standard.
- Reads `latitude`/`longitude` from `MetaData`, lowercase or capitalized.

### Message envelope (aisstream.io)
`{"MessageType": "...", "MetaData": {MMSI, ShipName, latitude, longitude, time_utc, ...},
"Message": {"<MessageType>": {...typed AIS fields: UserID, Latitude, Longitude, Sog, Cog,
TrueHeading, ...}}}`. Detections should use the **`Message`** fields, since those are what the
ship broadcast. `MetaData` is the service's summary.

## 4. Roadmap (6 weeks, about 4–6 hours a week)

| Week | Goal |
| --- | --- |
| 0 | Repo foundation: structure, tests, git, private GitHub repo (current task) |
| 1 | Load one NOAA Marine Cadastre daily CSV for one port area, plot the tracks |
| 2 | Attack injector: labeled synthetic attacks (teleport, MMSI clone, invalid MMSI, position on land). Spoofed messages generated as real NMEA with pyais's encoder, then decoded |
| 3 | Detections 1–3 |
| 4 | Detections 4–5 plus pytest coverage |
| 5 | Evaluation: detection rate, false positives on clean real data, confusion matrix |
| 6 | Field test on Philippine aisstream.io recordings; README case study; demo GIF |

**Data sources.** Main: NOAA Marine Cadastre (US Coast Guard AIS data, daily CSVs, already
down-sampled to 1-minute intervals, so speed and gap thresholds must allow for that). Second:
Danish Maritime Authority historical CSVs. Field test: aisstream.io recordings over Philippine
waters. Context only: Global Fishing Watch (hourly presence, too coarse for detection).

**Detection catalog.** Start with 5, stretch to 7:
1. Kinematic impossibility: implied speed between fixes above a plausible maximum for the vessel type.
2. Reported versus computed speed: broadcast SOG disagrees with distance ÷ time.
3. MMSI validity: not 9 digits, invalid MID prefix, junk values (e.g. 123456789).
4. Identity clone: same MMSI in two places too far apart at the same time.
5. Position on land: point-in-polygon against Natural Earth land.
6. Static data drift: name, IMO or callsign changes for one MMSI; IMO check digit fails.
7. Dark gap: long silence followed by a distant reappearance. **Must be tuned for feed thinning.**

Map each detection to MITRE ATT&CK for ICS (e.g. T0856 Spoof Reporting Message,
T0832 Manipulation of View).

**Planned stack:** Python, pandas, pyais, shapely/geopandas, folium, pytest. Later and optional:
send alerts to Wazuh.

## 5. Hard rules (non-negotiable)

1. **Secrets.** Never open, print, cat, grep the contents of, or commit `.env`. Read the key only
   via the `AISSTREAM_API_KEY` environment variable in code. Never hardcode a key. Before any
   commit, confirm `.env`, `.venv/` and `data/` are not staged.
2. **Receive-only.** Never write code that transmits RF or interfaces with transmitters. All
   attacks are synthetic and injected in software.
3. **Data.** Raw data stays local and git-ignored. Public outputs use aggregates, anonymized
   examples or synthetic data only. Never label a real, named vessel as "spoofing" in any
   output: report patterns, not ships.
4. **No employer data.** Public data only. Never add references to the owner's employer,
   government systems or operational data.
5. **GitHub.** The repo stays **private**. Never make it public, change its visibility, or
   force-push. Pushing happens only when Alli explicitly says so.
6. **Honesty.** No "AI-powered" claims for rule-based logic. Report false positives and
   limitations openly. Don't invent results or metrics.
7. **Network in tests.** Unit tests must never call aisstream.io. Use small synthetic fixtures.

## 6. How to work with Alli

- **Plan first.** For any non-trivial task, propose a plan and wait for approval before
  editing files.
- **Teach while building.** Alli must be able to explain every line in an interview. After each
  change, briefly explain what changed and why, in plain language, and flag anything worth
  learning more about.
- **Small steps.** Prefer small, reviewable changes and descriptive commit messages
  (e.g. "Add MMSI validity detection with tests", not "update").
- **Ask, don't guess,** about anything in Sections 2 or 5 that seems out of date.
- Keep this file current. When the status changes (a week completed, a new finding), propose
  an edit to Section 2.
