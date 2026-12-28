<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="src/ais_integrity/app/brand/logo.svg">
    <img src="src/ais_integrity/app/brand/logo-on-light.svg" alt="OffPlot" width="300">
  </picture>
</h1>

**Flags ship positions that don't add up.**

OffPlot is an AIS integrity checker. I'm building it to flag ship location reports that don't make
sense, and measuring how often it is right, including what it misses and what it flags by mistake.

> **Status: in development (week 4 of 6).** The rule, planted fakes, scorecard and exports work. **The
> final test has not been run,** so every score below is a practice result. No flag has been checked
> by hand yet. This page was last checked against the code on 2026-12-23.

**Contents:** [Background](#background) · [Inspiration](#inspiration) · [How it works](#how-it-works) ·
[What it does today](#what-it-does-today) · [How to use it](#how-to-use-it) · [Dataset](#dataset) ·
[Results](#results-so-far) · [Testing](#how-it-is-tested) · [Scalability](#scalability) · [Limits](#limits) ·
[Safety and privacy](#safety-and-privacy) · [Sources](#sources)

## Background

Ships broadcast their identity, position and speed by radio through AIS (Automatic Identification
System). Receivers generally take those reports at face value.

Suppose a ship reports a position, then one 5 nautical miles away 60 seconds later. It would have
needed to travel at 300 knots, so something in the data is wrong. The cause could be faulty
equipment, GPS interference, bad data, two ships sharing an ID, or deliberate falsification. In
this data, those can all look the same.

So this tool reports a **position anomaly**, with the evidence and the possible causes. It does not
say why it happened, and it never accuses a ship.

### My goals

1. Flag physically implausible ship movement in public data, with a clear explanation.
2. Measure the rule honestly: publish misses and false alarms as clearly as catches.
3. Produce alerts that a cybersecurity analyst can open in the tools they already use.

### What already exists

I'm not claiming to be the first to try this.

| Project | What it does | How mine differs |
| --- | --- | --- |
| [Windward](https://windward.ai/solutions/gps-jamming-resilience/), [Lloyd's List Intelligence](https://www.lloydslistintelligence.com/resources/press/lloyds-list-intelligence-launched-satellite-confirmed-spoofing) | Commercial platforms. Lloyd's List can check a flagged position against satellite images | Small, public-data only, with a test anyone can repeat |
| [SeaSpoofFinder](https://arxiv.org/html/2602.16257v1) | Looks for groups of ships jumping to the same place. Its authors call the findings hypotheses, not proof | Scores its rule against planted fakes with an answer key |
| [Track Integrity Lab](https://github.com/AustinOkuno/track-integrity-lab) | The closest project. Tests track checks on simulated traffic | Plants fakes in real ship traffic |

As of December 2026, I found no public project that scores AIS-only rules on labelled
fakes placed in real NOAA traffic and maps them to MITRE ATT&CK for ICS. My search was not
exhaustive.

## Inspiration

This project grew out of my Coast Guard background and my team capstone at the U.S. Coast Guard
Academy, which used a software-defined radio to receive AIS signals. My part was the app: it
continuously received the AIS data, decoded it with the open-source
[pyais](https://pypi.org/project/pyais/) library, and plotted it on a live ArcGIS map layer. That app
showed what ships report. This project asks whether those reports make sense.

I also wanted to connect cybersecurity with operational technology (OT) and industrial control
systems (ICS): the systems that monitor and run physical operations. AIS is not an industrial control
system. It is a navigation and tracking system, but it raises the same question that OT security
does: **what happens when people act on data that nobody checked?**

This is a personal project. I use only public data, and the views here are mine. They don't represent
any coast guard, academy, government or employer.

### How I work

I set the goals, scope and test plan. The code and this page are written with Claude, an AI coding
assistant. I review the code and make sure I can explain it before I publish. The detection itself is
a plain rule, not AI.

## How it works

```mermaid
flowchart LR
    A[NOAA daily file] --> B[Load and<br>keep test area]
    B --> C[Clean<br>and count]
    C --> G[Speed rule]
    C --> D[Mask<br>ship IDs]
    G --> D
    D --> E[Track and<br>anomaly maps]
    C --> F[Plant fakes<br>in a copy]
    F --> G
    G --> H[Scorecard]
    G --> I[JSON Lines,<br>CSV, GeoJSON]
```

Fakes only ever go into the copy. The rule never sees the answer key.

**The rule.** For two consecutive reports from one ship, calculate the speed needed to
travel between them, and flag it if it is above the limit.

| Setting | Value |
| --- | --- |
| Speed limit | 50 knots at the start. Now 45, chosen on the second test day. Not locked yet |
| Longest time gap checked | 10 minutes. Longer gaps are counted, not judged |
| Zero time gap | Treated as 1 second, because times are whole seconds. At 45 knots that allows about 23 metres |
| Distance | WGS 84 geodesic, in nautical miles |

One wrong position usually gives two flags: the jump away and the jump back. Flags in a row are
grouped as one **event**, and both numbers are reported.

**MITRE ATT&CK for ICS.** Alerts carry a "possible technique if malicious" reference:
[T1692.002, Unauthorized Message: Reporting Message](https://attack.mitre.org/techniques/T1692/002/)
and [T0832, Manipulation of View](https://attack.mitre.org/techniques/T0832/). MITRE does not mention
AIS on either page, so I treat this mapping as an analogy.

## What it does today

| Part | Status |
| --- | --- |
| Load a NOAA daily file and count every row left out | Working |
| Clean: remove unusable reports and exact repeats, count odd ones | Working |
| Mask ship IDs with random references | Working |
| Map one day of tracks | Working |
| Speed rule: flags, events and a plain-language reason for each | Working |
| Simulation: made-up ships and faults, tested by the same speed rule while you watch | Working |
| Position anomaly screen: each event on a map, with its evidence | Working |
| Planted fakes with an answer key and a fixed seed | Working |
| Scorecard: caught, missed and why, flags on untouched data | Working |
| Alerts as JSON Lines, CSV and GeoJSON | Working. Wazuh and Elastic connections are untested |
| Hand check of 50 flags | Sheet and counting work. Nothing has been checked yet |
| Final test | Ready, and refused by the program until I lock the limit |

**First real run, on the 2025-06-11 file.** These counts describe the data. They are not detection
results.

| Count | Reports |
| --- | --- |
| Rows in the file | 9,295,220 |
| Inside San Francisco Bay | 161,144, from 449 ships |
| Removed as exact repeats | 21 |
| Removed for having no ship ID or time | 0 |
| **Kept after cleaning** | **161,123** |
| Kept but odd: same ship and time, different place | 4 |
| Kept but odd: reported speed above 45 knots | 18 |

The speed rule on the same file, at the limit of 45 knots:

| Count | Number |
| --- | --- |
| Pairs of neighbouring reports | 160,674 |
| Not judged: more than 10 minutes apart | 1,977 |
| Judged | 158,697 |
| **Flags** | **64, in 56 events, from 21 ships** |

I keep the odd reports on purpose. They may be the anomalies this tool looks for, and quietly
deleting them would make my results look better than they are.

## Results so far

**These are practice results.** I wrote the code on 11 June and use 13 August to choose the limit, so
neither day counts as the test.

**Why 45 knots.** I started at 50 and compared limits on 13 August only. Each share is an average over
six sets of random fakes.

| Limit | 1-mile jumps caught, moving ships | Flags on untouched data |
| --- | --- | --- |
| 40 knots | 93% | 1,198 |
| **45** | **86%** | **1,142** |
| 50 | 75% | 1,120 |
| 55 | 56% | 1,097 |
| 60 | 33% | 1,078 |

Going from 50 to 45 caught 11 points more, for 22 more flags. At 40, the rule gets close to speeds
that ships really report.

The cost was higher on 11 June, a day without August's data fault: 64 flags at 45 knots, against 41
at 50. Most of the extra flags could be fast ships or small time errors.

**Planted jumps caught, at 45 knots, on 11 June** (100 planted for each number)

| Jump | Moving ships | Still ships |
| --- | --- | --- |
| 0.25 nautical miles | 2% | 0% |
| 0.5 | 11% | 2% |
| 1 | 76% | 30% |
| 2 | 98% | 26% |
| 5 | 100% | 100% |
| 10 | 100% | 100% |
| 20 | 100% | 98% |

Of 1,400 planted jumps, 557 were missed: 550 needed less speed than the limit, and 7 had no other
report close enough in time. One more was left out, because the rule had already flagged that report. The rule is weak on small jumps, and weaker for ships lying still,
because they report less often.

Still ships show 26% at 2 nautical miles but 30% at 1. That dip is chance: with 100 jumps per size, a
result can easily shift by 5 points or more. Across 20 other random seeds on the same file, 2 miles
scored higher overall, 33% against 30%. The gain is small because most still ships report every 3
minutes, and at 45 knots a ship covers 2.25 miles in that time.

**Flags on untouched data, at 45 knots**

| Day | Flags | Events | Ships with a flag | Flags per ship per day |
| --- | --- | --- | --- | --- |
| 11 June | 64 | 56 | 21 of 449 | 0.14 |
| 13 August | 1,142 | 565 | 64 of 448 | 2.55 |

These are possible false alarms, not confirmed ones. August has 18 times as many, and the likely
reason is a fault in the data: many odd reports sit where the same ship was exactly 20,000 seconds
(about five and a half hours) earlier. I could check this for 64 of the reports that jump away and
back, and 59 matched, against about 15% for random delays. For the rest it is unproven.

## How to use it

You need Linux or WSL, Python 3.12 or later, and about 1 GB of free space. Clone this repository,
then run every command from the project folder.

**1. Install and test**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

For the exact package versions I tested with, run `pip install --require-hashes -r requirements.lock`
before the last two lines.

**2. Download one day of data** (about 278 MB)

```bash
mkdir -p data/noaa
curl -f -o data/noaa/ais-2025-06-11.csv.zst \
  https://noaaocm.blob.core.windows.net/ais/csv2/csv2025/ais-2025-06-11.csv.zst
```

**3. Load it and see the counts**

```bash
ais-load-noaa data/noaa/ais-2025-06-11.csv.zst
```

This prints counts only, never ship names or IDs. It also prints the file's SHA-256 checksum. If
yours differs from the one below, you have a different file and your counts may not match.

```text
2acf7db69afba25f53024e3eaaceeb76916273a7d06c0de96997a2cc559a5b05
```

**4. Run the speed rule**

```bash
ais-check data/noaa/ais-2025-06-11.csv.zst
```

This prints how many pairs of reports were judged and flagged. A flag is a position anomaly, not
proof of a cause.

**5. Score the rule on planted fakes**

```bash
ais-score data/noaa/ais-2025-06-11.csv.zst
```

This prints the results above and saves them in `data/results/`. The answer key goes to
`data/private/`, because it holds real ship IDs. Add `--limits 40 50 60` to compare speed limits.

**6. Save the alerts, or start a hand check**

```bash
ais-export data/noaa/ais-2025-06-11.csv.zst    # three files in data/exports/
ais-review data/noaa/ais-2025-06-11.csv.zst    # a sheet in data/review/ with up to 50 flags
```

**7. Open the app**

```bash
ais-app                                     # the simulation, no data needed
ais-app data/noaa/ais-2025-06-11.csv.zst    # the simulation and one real day
```

**Simulation** sends made-up ships past the speed rule. Pick what goes wrong, press play, and watch
each report being tested. At the end it shows what was caught, missed and wrongly flagged. **Rules**
explains the rule and the marks on the map.

In **Fake a position**, you drag a ship to move one of its reports, and see at once whether the rule
notices. You can also select a ship and click the new place, or use the arrow keys.

The map can also show an aerial photo or a nautical chart. Both need internet, and load from the US
government only when you pick them. The chart is not for navigation. **Save for Google Earth** gives
you the finished simulation as a KML file, which Google Earth and ArcGIS can open.

The other screens are under **Real data**. **Replay** plays back each flagged event with the ship's
real reports, 10 minutes either way. Real reports have no answer key, so it never says whether a flag
was right. **Position anomalies** shows each event, why it was flagged and what else could explain it. **Ship
tracks** shows every ship's reports for the day. **Scorecard** shows what was caught and missed, and
lets you look at each planted jump.

It opens at `http://localhost:8501`, on your computer only, and works offline. The optional street
map background needs internet: it asks the map company CARTO for the area you are looking at.

**Settings** are in [`config.yaml`](config.yaml): the area, the limits, the test days, the planted
fakes and the confidence rules.

<details>
<summary><b>Optional: live-feed tools</b> (parked until version 3)</summary>

`ais-record` saves live AIS from aisstream.io to local files. `ais-summary` reports how good the
coverage was. Its GOOD / THIN / WEAK / INSUFFICIENT verdict uses judgment-call thresholds, not a
standard. Version 1 does not use either tool.

The recorder reads its API key only from the `AISSTREAM_API_KEY` environment variable. Keep the key
in a git-ignored `.env` file (`AISSTREAM_API_KEY=...`), so it never lands in your shell history:

```bash
set -a; source .env; set +a
ais-record --area manila --minutes 30 --out data/check_manila
ais-summary data/check_manila
```

Recordings and `ais-summary` output contain real ship identities. Keep both on your computer.

</details>

## Dataset

**Source:** [NOAA Marine Cadastre, Nationwide AIS 2025](https://www.fisheries.noaa.gov/inport/item/77594),
collected by U.S. Coast Guard land-based receivers. There is one compressed CSV per UTC day, thinned
to about one report per ship per minute.

**Area:** San Francisco Bay, latitude 37.4 to 38.2 and longitude -122.6 to -121.9. Its fast ferries
make false alarms a fair test.

**I fixed three days before building any code on them:**

| Day | Used for |
| --- | --- |
| 2025-06-11 | Building the code |
| 2025-08-13 | Setting the speed limit, which is then locked |
| 2025-10-15 | The final test, run once. Not opened until the limit is locked |

A rule graded on the data it was tuned on looks better than it is, so I keep the final day out of
building and tuning.

**What the data can't show:** NOAA removes invalid ship IDs and corrects some identity fields, so
I make no claims about identity tampering. All three days are Wednesdays from June to
October, so the results won't show how the rule does on weekends or in winter.

## How it is tested

- **Planted fakes:** jumps of 0.25, 0.5, 1, 2, 5, 10 and 20 nautical miles in a copy of the data,
  with an answer key and a fixed random seed. The same seed gives the same fakes.
- **A test that can fail:** at the typical 70-second gap for moving ships, 45 knots is only about 0.9
  nautical miles. Most smaller jumps should be missed, and they are.
- **No free credit:** a jump planted on a report that was already flagged is left out of the score.
- **What gets reported:** the share caught at each jump size, flags per ship per day, a hand check of
  50 flags (or all, if fewer), bad data removed, and what was missed and why.
- **One final test:** the program refuses to open the final day until the limit is locked. After
  that, only the first result counts.
- **Known weakness:** real NOAA traffic is unlabelled, not proven clean. Some "false alarms" may be
  real anomalies.

I have no target score. A weak result that is well explained still counts.

## Scalability

**Measured:** loading the full 9.3-million-row file for 2025-06-11 took about 16 seconds and 242 MB
of memory, in one run on a 4-core cloud machine. That run kept only the Bay's 161,144 reports.
I haven't tested a larger area, or many days at once.

**Expected, not tested:** more data is the easier problem. False alarms are the harder one.

- 10,000 ships reporting once a minute make 14.4 million reports a day.
- At one false alarm per 100 ships per day, those ships would still give an analyst 100 alerts a day
  to check.

The 13 August file fits that warning: one day of faulty data gave 1,142 flags.

**Built to grow:** each data source has its own loader, and every loader produces the same common
record. A new source needs a new loader, not new rules.

| Stage | What it needs | What must be proven first |
| --- | --- | --- |
| **Lab** (version 1) | A laptop and files | Results repeat |
| **Shadow mode** | One live source, a small server | False alarms are low enough to review |
| **Pilot** | One site, an analyst screen, a security tool connection | Trained users find it useful |
| **Operational** | Several sites, shared database, backups | Owner, funding, approval, security review |

I'm only building the lab stage. In any real use, the tool advises and a trained person decides.

### Roadmap

| Version | Adds |
| --- | --- |
| **1. Tested checker** (now) | One rule, planted fakes, scorecard, map, three export formats |
| **2. Analyst tool** | Alert review screen, Wazuh or Elastic connection, second rule, comparison of nearby ships |
| **3. Live trial** | A live source, with no one acting on the results |

Demand is unproven: I found no source showing security teams asking for AIS alerts. Before building
version 2, I plan to ask two or three analysts to review sample alerts.

## Limits

- It can show that a report doesn't make sense. It cannot show why, or where the ship really was.
- It never sees a jump that leaves the test area, because the loader keeps only reports inside it.
- One rule won't catch small jumps, slow drifts or false identities.
- It works on past data only, not live traffic.
- It is rule-based. It uses no machine learning.

## Safety and privacy

- **Receive-only.** Nothing here transmits. All fakes stay in files.
- **Public data only.** Data files and keys are never committed.
- **Masking hides the ID, not the ship.** Ships appear as random references such as `ship-0187`, but
  exact times and positions can still be matched to NOAA's public file. Don't publish real tracks.
- **Never share `data/private/`.** It links the references to real IDs.
- **Input is not trusted.** The loader checks every value, and stops on damaged, incomplete or
  impossibly large files. Tests feed it random damage and files built to use up all memory.
- **The screens have no password,** so `ais-app` only ever serves them to your own computer. Crash
  details stay in the terminal.
- **Results are private files.** Exports, answer keys and references can be read by your user account
  only.

## Project layout

```text
config.yaml          every limit and setting
src/ais_integrity/
  loaders/           one file per data source
  clean/             bad-data checks and counts
  masking.py         random references in place of ship IDs
  rules/             rule 1, impossible speed
  pipeline.py        load, clean, check: the one path every command and screen uses
  check.py           the ais-check command
  inject/            planted fakes and the answer key
  score/             scoring, saved results and the hand-check sheet
  simulate/          made-up ships and faults for the simulation
  export/            alerts as JSON Lines, CSV and GeoJSON
  app/               the screens
  settings.py        reads and checks config.yaml
  recorder.py, connections.py, summary.py    live-feed tools (parked)
tests/               made-up data only, network blocked
data/                your downloads, never committed
```

Main tools: Python, pandas, pyproj, zstandard, Streamlit, pydeck and pytest.

## Sources

Checked in December 2026. Claims about other projects are their authors' own.

- NOAA Office for Coastal Management, [Nationwide Automatic Identification System 2025](https://www.fisheries.noaa.gov/inport/item/77594)
- Winkel, Willems, O'Driscoll and Fernandez-Hernandez, [SeaSpoofFinder: Potential GNSS Spoofing Event Detection Using AIS](https://arxiv.org/html/2602.16257v1)
- [Track Integrity Lab](https://github.com/AustinOkuno/track-integrity-lab)
- [Windward, GPS jamming](https://windward.ai/solutions/gps-jamming-resilience/)
- [Lloyd's List Intelligence, satellite-confirmed detection](https://www.lloydslistintelligence.com/resources/press/lloyds-list-intelligence-launched-satellite-confirmed-spoofing)
- Coast in the simulation: simplified from [NOAA's Medium Resolution Shoreline](https://coast.noaa.gov/htdata/Shoreline/us_medium_shoreline.zip). It is approximate, and no rule uses it
- Optional map backgrounds: [USGS Imagery Only](https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer) and [NOAA chart services](https://nauticalcharts.noaa.gov/data/gis-data-and-services.html)
- MITRE ATT&CK for ICS: [T1692.002](https://attack.mitre.org/techniques/T1692/002/), [T0832](https://attack.mitre.org/techniques/T0832/), [April 2026 update](https://attack.mitre.org/resources/updates/updates-april-2026/)

## License

The code is available under the [MIT License](LICENSE). The license covers this code, not NOAA's
data.
