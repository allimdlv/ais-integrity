# CLAUDE.md: OffPlot, an AIS integrity checker

Working rules for Claude Code. Read this fully before acting in this repository.

**The project document is the source of truth.** If this file disagrees with it, the document
wins: tell Alli and propose a fix here.

## 1. What this project is

OffPlot is a program that flags ship location reports that don't make sense and measures how
often it is right. It is a portfolio project designed for a cybersecurity analyst. Alli chose the
name and logo on 2026-12-28. The repository, package and `ais-` commands keep their names.

- Ships broadcast identity, position and speed by radio through AIS (Automatic Identification
  System). Receivers generally take those reports at face value.
- A report can be wrong because of faulty equipment, GPS interference, bad data or deliberate
  falsification. **This tool cannot prove which.** It reports a "position anomaly" with evidence
  and possible causes.
- What makes it different: it publishes its misses and false alarms on real ship traffic, not
  just its catches.

## 2. Version 1 scope

**One rule (impossible speed).** For two consecutive reports from one ship, calculate the speed
needed to travel between them. Flag it when that speed is above the limit.

| Setting | Starting value | Note |
| --- | --- | --- |
| Speed limit | 50 knots, **now 45** | Alli chose 45 on 2026-12-23, from the second day. Not locked yet |
| Longest time gap checked | 10 minutes | Longer gaps are counted, not judged |
| Zero time gap | Treated as 1 second | Times are whole seconds, so the real gap could be almost 1 second. At 45 knots this allows about 23 metres. Pairs further apart are flagged |
| Negative time gap | Cannot happen | Reports are sorted by time first |
| Distance | WGS 84 geodesic | In nautical miles |

One moved point usually creates two flags (the jump away and the jump back). Group them as one
event and report both counts.

**Also in version 1:** planted fake jumps with an answer key and a fixed random seed, a
scorecard, a map of real and altered tracks, and alerts exported as JSON Lines, CSV and GeoJSON.

**Not in version 1:** live data, machine learning, satellite images as evidence (an aerial photo
may be a map background), user accounts, cloud hosting, naming suspicious ships, identity checks,
or anything that transmits. New ideas go on the version 2 list, not into the code.

**MITRE ATT&CK for ICS:** T1692.002 and T0832, worded "possible technique if malicious". The
mapping is an analogy. T0856 is retired; don't use it.

## 3. Data

- **Source:** NOAA Marine Cadastre 2025 daily files,
  `https://noaaocm.blob.core.windows.net/ais/csv2/csv2025/ais-YYYY-MM-DD.csv.zst`.
  One file per UTC day, thinned to one report per ship per minute.
- **Area:** San Francisco Bay.
- **Columns (confirmed on the 2025-06-11 file):** `mmsi, base_date_time, longitude, latitude,
  sog, cog, heading, vessel_name, imo, call_sign, vessel_type, status, length, width, draft,
  cargo, transceiver`. **Longitude comes before latitude**, so read columns by name. Speed,
  course and ship type can be empty: keep them missing, never turn them into zero. **Rows are not
  in time order**, so the loader sorts by ship and time.
- **Known limit:** NOAA removes invalid IDs and corrects identity fields, so version 1 makes no
  claims about identity tampering.

| Day | Use |
| --- | --- |
| 2025-06-11 | Build |
| 2025-08-13 | Set the limit |
| 2025-10-15 | Final test, run once |

**Do not download, open or inspect the 2025-10-15 file until Alli confirms the limit is locked.**

## 4. Code layout

```text
src/ais_integrity/
  recorder.py, connections.py, summary.py    live-feed tools, parked until version 3
  settings.py  reads and checks config.yaml
  loaders/     common record, NOAA loader
  masking.py   random references in place of ship IDs
  clean/       bad-data checks and counts
  inject/      planted fakes and answer key
  rules/       rule 1, impossible speed
  pipeline.py  load, clean, check: every command and screen goes through it
  check.py     runs the rule on one file (ais-check)
  score/       scoring, saved results (ais-score), hand-check sheet (ais-review)
  export/      JSON Lines, CSV, GeoJSON (ais-export)
  simulate/    made-up ships and faults, tested by the real rule, and saved for Google Earth
  app/         main.py starts the screens: home, simulation, rules. Under "Real data": replay,
               position anomalies, ship tracks, scorecard. player/ only draws what Python worked out.
               Its simple map must work offline; the USGS and NOAA maps load only when picked.
               colors.py says what each color means: lime is chosen or being tested, pink-red is
               flagged. brand/ holds the logo and the browser tab icon
config.yaml    limits and settings (test area, longest gap, speed limit)
tests/
data/          never committed to GitHub
```

- Loaders turn a source into the common record: ship ID, UTC time, latitude, longitude, reported
  speed, course, ship type, source name, source file, source row. Rules only see the common record.
- Limits live in the settings file, not in the code.
- Cleaning removes only reports with no ship or time, and exact repeats. It counts but **keeps**
  odd-looking reports, so it does not hide anomalies.
- **Planned tools:** DuckDB, pandas, PyArrow, zstandard, pyproj, Streamlit, pydeck, pytest. Add
  each one only when the code first needs it.

## 5. Plan

| Week | Finished when |
| --- | --- |
| 0 | Repository foundation (done 2026-11-19) |
| 1 | One day of ship tracks appears on a map |
| 2 | Bad data is removed and counted |
| 3 | Rule 1 works and its tests pass |
| 4 | Fakes are planted, scored and exported |
| 5 | The final test is run and flags are checked by hand |
| 6 | The write-up and demo are ready |

## 6. Hard rules

1. **Secrets.** Never open, print, search the contents of, or commit `.env`. Code reads the key
   only from the `AISSTREAM_API_KEY` environment variable. Before any commit, confirm that
   `.env`, `.venv/` and data files are not staged.
2. **Never transmit.** All fakes stay in files. Never write code that sends radio signals or
   controls a transmitter.
3. **Public data only.** No Philippine Coast Guard or other employer data, systems or operational
   details.
4. **Data stays local.** Never commit data files. Tests use small made-up fixtures, created
   inside the test, and never touch the network.
5. **Wording.** Say "position anomaly", never "spoofing", and never accuse a ship.
6. **Masked ships.** Use random reference numbers (`ship-0187`) in anything public. Don't use a
   plain hash of the ship ID: nine-digit IDs are easy to reverse.
   Never share `data/private/`, which links references to real IDs. Masking alone is not enough
   to publish a track: exact times and positions can be matched to the public NOAA file.
7. **Honesty.** Never invent results. Say when something is untested. Report misses and false
   alarms as clearly as catches. No "AI-powered" claims for rule-based logic.
8. **GitHub.** The repository stays private. Never change its visibility, force-push, or merge a
   pull request.
9. **Untrusted input.** Check values on loading. A bad file must not crash or mislead the tool.

## 7. How to work with Alli

- Claude writes the code. Alli reviews it and explains it back.
- Propose each piece and wait for a go-ahead. One piece at a time, small, with tests.
- Open one pull request per piece. Alli merges.
- After each piece, explain it in plain language and ask two questions to check understanding.
- Challenge weak ideas, say why, and suggest a better option.
- Keep this file current when the status or a decision changes.

## 8. Environment

- Windows with WSL2 Ubuntu 24.04, project folder `~/ais-integrity`, **Python 3.12** in `.venv/`.
- Install with `pip install -e ".[dev]"`, test with `pytest`. `requirements.lock` holds the exact
  tested versions with hashes. Rebuild it when a dependency changes:
  `uv pip compile pyproject.toml --extra dev --generate-hashes -o requirements.lock`
- Open the app with `ais-app`, or `ais-app FILE` to add one real day. It only serves this computer.
- Run `conda deactivate` first. Never mix conda and `.venv` packages.
- **Warning:** the home directory is itself a separate git repository. Never run git commands for
  this project outside `~/ais-integrity`; check `git rev-parse --show-toplevel`.

## 9. Live-feed tools (parked until version 3)

`ais-record` records aisstream.io to `ais_*.jsonl`. `ais-summary` reports coverage. Don't build
version 1 on them. Details are in each file's docstring. Lessons worth keeping:

- aisstream.io puts **latitude first**, unlike the NOAA files and GeoJSON.
- Gaps in a recording can be the recorder being off, not the ships. `connections.jsonl` logs when
  the connection was open.
- The feed is thin: in short test runs most vessels appeared once or a few times, too few for
  track-based checks.
- `ais-summary` prints real ship names and IDs. Keep its output local.
