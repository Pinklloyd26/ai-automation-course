# Solution design

## How it fits together

```
 config.json ─┐
              ▼
     ┌───────────────────┐   HTTPS GET (about 19 calls)   ┌─────────────────────┐
     │ commute_monitor.py│ ─────────────────────────────▶ │ TfL Unified API     │
     │                   │ ◀───────────────────────────── │ api.tfl.gov.uk      │
     │ 1 check config    │            JSON                └─────────────────────┘
     │ 2 fetch 7 feeds   │
     │ 3 apply rules     │──▶ output/commute_report.txt    (right now, plain English)
     │ 4 save history    │──▶ output/history/*.csv  ──────▶ web dashboard (D-38)
     │ 5 log             │──▶ automation.log
     └───────────────────┘
        ▲ run by: hand / --every 15 loop / Windows Task Scheduler
```

One script, one config file, one API, no database. The dashboard (D-38) is a separate, read-only web server on
127.0.0.1 that reads the CSV files; nothing else on the network can connect to it. Its design is in the
[dashboard specification](15_dashboard_specification.md).

## Project layout

```
05-commute-tracker/
├── README.md               workshop Part 8 deliverable
├── commute_monitor.py      the automation
├── config.json             every setting
├── test_results.txt        workshop Part 6 deliverable
├── automation.log          workshop Part 7 deliverable (git-ignored; reviewed sample kept in evidence/)
├── docs/                   these documents
├── tests/                  repeatable tests: test data and a test runner
├── evidence/               reviewed copies of outputs for the course leader (report, log extract, screenshots)
├── dashboard/              the web dashboard: dashboard_server.py and web/ (D-38)
└── output/                 generated each run (git-ignored)
    ├── commute_report.txt
    └── history/
        ├── runs.csv
        ├── line_status.csv
        ├── arrivals.csv
        ├── road_status.csv
        ├── road_disruptions.csv
        └── crowding.csv          (station busyness, D-46)
```

## TfL calls per run

All calls are `GET https://api.tfl.gov.uk/...`, with a 10 second timeout, User-Agent
`ai-automation-course-commute-monitor/1.0`, and no key.

| Feed | Endpoint | Calls | Notes from live checks (2026-12-17) |
|---|---|---|---|
| Rail line status | `/Line/{bakerloo,lioness,central,piccadilly,elizabeth,mildmay}/Status` | 1 | Unknown IDs in a list are dropped silently (200) |
| Bus route status | `/Line/{187,224,226,228,260,440,487}/Status` | 1 | Same behaviour |
| National Rail status | `/Line/Mode/national-rail/Status` | 1 | Returns all 25 operators; filtered to config |
| Road status | `/Road/{id}/Status` | 1 per road (2) | One unknown road in a list fails the whole call (404), hence one per road |
| Road disruptions | `/Road/all/Disruption` | 1 | About 80 across London; filtered by distance |
| Arrivals | `/StopPoint/{id}/Arrivals` | 1 per station or stop (10) | Unknown ID gives 404 |
| Station busyness (D-46) | `/Crowding/{id}/Live` | 1 per station in `crowding_stations` (3) | Only Underground stations have data; Overground and National Rail answer `dataAvailable: false` |
| **Total** | | **19** | Under the 20-call limit in NFR-06; leaves room for 1 retry (D-46) |

TfL replies carry `Cache-Control: max-age=30`, so data is at most a minute old when fetched. A 15-minute
cycle doesn't repeat cached replies.

### Handling replies

| Reply | Action | Run status |
|---|---|---|
| 200 | Use it | ok |
| 404 on a single-ID call (road, stop) | WARNING: "TfL doesn't know road a999. Check config.json"; skip it | partial |
| 429 | Wait 2 s, retry, up to 2 times, within the run's retry budget (D-37); then treat as failed | partial |

**Retry budget (D-37):** retries only use what's left of 20 calls after the run's planned calls (4 with the
standard config, 4 before D-46), so a run never breaks NFR-06, even when TfL is busy for a long time.
| Other 4xx/5xx, timeout, no connection | WARNING for that feed; carry on with the others | partial |
| TfL answered no call at all (e.g. no network) | ERROR; report replaced by a NO DATA notice; still recorded in `runs.csv` | failed (D-33) |
| A configured ID missing from a 200 reply | WARNING naming it | partial |

**Exit codes:** `0` ok, `2` partial (some feeds failed), `1` failed (bad config, nothing fetched, or files couldn't be written).
A scheduler or monitor can tell the three apart.

## Business rules in detail

| # | Rule | Detail |
|---|---|---|
| 1 | Disrupted | A line's status isn't in `good_statuses` (default: "Good Service") |
| 2 | Severe | A line's status is in `severe_statuses` |
| 1–2 | Several statuses at once | TfL can list more than one status for a line (e.g. Part Closure *and* Minor Delays). The row records the **most serious**: severe first, then other disruption, then good. All current ones go in `all_statuses` |
| 1–2 | Planned statuses (D-26) | Only statuses that apply now (TfL's `isNow`) count towards rules 1 and 2. Planned ones (e.g. a closure for a future event) go in `planned_statuses`, with `planned = true`. A line with no current status is Good Service |
| 3 | Nearby road works | Distance from `hq_location` to the disruption's `point`, measured as the crow flies, is ≤ `road_radius_km`; and start ≤ now ≤ end (no end date = ongoing). `closes_road` = TfL's `hasClosures` |
| 4 | Arrivals | `timeToStation` ≤ `arrivals_window_minutes`. Keep the soonest `arrivals_per_direction` per stop, line and direction |
| 5 | Period tag | Saturday or Sunday → `weekend`; otherwise inside an AM or PM peak window → `AM peak` / `PM peak`; otherwise `off-peak`. Window start is included, end excluded (07:00 is AM peak; 10:00 is off-peak) |

## History files (the dashboard's data)

UTF-8 CSV (with a byte-order mark, so Excel shows it correctly: D-32) with a header row, comma-separated, and fixed column order. Times are local UK time in ISO 8601
(`2026-12-17T08:15:00`), plus UTC in `runs.csv`. True/false columns use `true` / `false`. Every row has
`run_id`, which links the files.

### runs.csv: one row per run (the "fact" every other file links to)

| Column | Example | Meaning |
|---|---|---|
| run_id | 20261217-081500 | Local start time, unique per run |
| started_local | 2026-12-17T08:15:00 | |
| started_utc | 2026-12-17T08:15:00Z | |
| date | 2026-12-17 | For the dashboard's date ranges |
| day_of_week | Thursday | |
| hour | 8 | 0–23 |
| period | AM peak | Rule 5 |
| status | ok | ok / partial / failed |
| calls_made | 19 | |
| calls_failed | 0 | |
| warnings | 0 | |
| duration_seconds | 4.2 | |
| lines_disrupted | 1 | Count, rules 1 |
| lines_severe | 0 | Count, rule 2 |
| road_works_nearby | 7 | Count, rule 3 |
| road_closures_nearby | 0 | Count, rule 3 |
| arrivals_recorded | 58 | Count, rule 4 |

### line_status.csv: one row per line/route/operator per run

| Column | Example |
|---|---|
| run_id | 20261217-081500 |
| mode | tube / overground / elizabeth-line / bus / national-rail |
| line_id | central |
| line_name | Central |
| status | Minor Delays |
| all_statuses | Minor Delays |
| severity_code | 9 (TfL's code) |
| disrupted | true |
| severe | false |
| reason | TfL's reason text for the overall status (empty when Good Service) |
| planned | true if TfL lists a status that doesn't apply now (D-26) |
| planned_statuses | Those statuses, e.g. Special Service |

### arrivals.csv: one row per kept arrival per run

| Column | Example |
|---|---|
| run_id | 20261217-081500 |
| stop_id | 940GZZLUHSN |
| stop_name | Harlesden |
| stop_type | station / bus stop |
| mode | tube |
| line_name | Bakerloo |
| direction | Southbound - Platform 1 (TfL's platform name; for buses, the stop's "towards") |
| destination | Elephant & Castle |
| minutes_away | 2 |
| expected_local | 2026-12-17T08:17:12 |

### road_status.csv: one row per road per run

| Column | Example |
|---|---|
| run_id | 20261217-081500 |
| road_id | a40 |
| road_name | A40 |
| status | Serious |
| status_description | TfL's description |

### road_disruptions.csv: one row per nearby, active disruption per run

| Column | Example |
|---|---|
| run_id | 20261217-081500 |
| disruption_id | TIMS-123456 |
| road | A4000 |
| category | Works |
| sub_category | TfL's sub-category |
| severity | Moderate |
| closes_road | false |
| location | [A4000] HIGH STREET (W3) (Ealing) |
| distance_km | 2.9 |
| latitude, longitude | 51.5…, -0.27… (for the map) |
| start_local, end_local | ISO times (end may be empty) |
| last_updated_local | ISO time |

### crowding.csv: one row per station in `crowding_stations` per run (D-46)

| Column | Example |
|---|---|
| run_id | 20261217-200659 |
| stop_id | 940GZZLUHSN |
| stop_name | Harlesden (Underground) |
| data_available | true (false when TfL has no live figure; the next two are then blank) |
| percent_of_baseline | 12.5 (TfL's `percentageOfBaseline` 0.125, as a percentage) |
| measured_local | 2026-12-17T20:01:00 (when TfL measured it) |
's *typical* busyness for each 15 minutes of the week isn't history, so it isn't here: the dashboard fetches it once a month into `output/crowding_typical.json` (see the dashboard specification).

**Retention:** each run reads each file, drops rows whose run is older than `retention_days`, adds the new
rows, writes to a temporary file, then swaps it in. If the swap fails (e.g. the file is open in Excel), the
original is untouched and the run stops with a clear message (NFR-08).

**All or nothing (D-34):** all six files are checked for a lock first, then all six temporary files are
written, and only then are they swapped in. So a locked file leaves *every* history file unchanged, and
the dashboard never sees one file updated without the others. If a file's header doesn't match these columns,
the run stops rather than mix layouts.

## The report (`commute_report.txt`)

Disruptions first, then the rest:

```
COMMUTE TO BIGHAMS HQ (NW10 7AW): Thu 17 Dec 2026, 08:15 (AM peak)

DISRUPTION
  Central line: Minor Delays (reason)
  Roads: 7 works within 5 km, none closing a road. Nearest: A4000 High Street, 2.9 km (Moderate)

GOOD SERVICE
  Bakerloo, Lioness, Piccadilly, Elizabeth line, Mildmay; all 7 bus routes; GWR, Chiltern

NEXT DEPARTURES (next 30 minutes)
  Harlesden (Bakerloo): Elephant & Castle 2 min, Stonebridge Park 1 min ...
  Barretts Green Road (U): 487 to Willesden Junction 6 min ...

Run: ok, 16 calls, 4.2 s. Powered by TfL Open Data.
```

## Command line

| Option | Purpose | Example |
|---|---|---|
| `--config PATH` | Use a different settings file (tests, other sites) | `--config other_site.json` |
| `--every MINUTES` | Repeat every N minutes until Ctrl+C (demo day) | `--every 15` |
| `--road-radius-km N` | Override the radius for one run | `--road-radius-km 3` |
| `--arrivals-window N` | Override the arrivals window for one run | `--arrivals-window 10` |

Command-line values override `config.json` for that run only. The file isn't changed. Approach as in DG_06:
a config file for reusable settings, command-line options for scheduled runs and one-off changes, and no
`input()`, because it has to run unattended.

## Dependencies

| Dependency | Version | Why |
|---|---|---|
| Python | 3.11 (repo `.venv`) | |
| requests | as in `requirements.txt` | The course's HTTP library |
| A web browser | current | Dashboard only (Edge, Chrome or Firefox) |

Standard library: `argparse`, `csv`, `json`, `logging`, `math`, `os`, `pathlib`, `time`, `datetime`, `zoneinfo`.

**Checked 2026-12-17:** `zoneinfo` resolves "Europe/London" in the course `.venv`, and `requests` 2.34.2 is
installed. On Windows, `zoneinfo` needs the `tzdata` package, which is already in the environment (it came with
pandas). `tzdata` must be listed in `requirements.txt` so a fresh install works too.
