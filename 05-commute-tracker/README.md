# 05 · Park Royal Commute Monitor

> **Status: built, tested and documented** (workshop Parts 1–8, 17 December 2026), with a local web dashboard
> and live map. Still to do: the demo-day run and the few checks that need another person (see [Testing](#testing)).

Every 15 minutes, this automation checks how the journey to Bighams HQ (Park Royal, NW10 7AW) is running:
tube, Overground, Elizabeth line, National Rail, buses and nearby roads. It uses Transport for London's
(TfL's) free open data. Each run writes a plain-English report, adds to a history that a local web dashboard
shows in the browser (with a live map), and records what it did in a log.

It's the workshop project for QA's *AI Assisted Scripting: Low-code Pathway* (Exercise Guide 2, section 2).
It replaces the brief's football monitor with a commute monitor that meets the same outcomes: an API,
filtering, business rules, configuration, testing, logging and documentation.

**For a plain walkthrough of how it all fits together (good for presenting), see [HOW_IT_WORKS.md](HOW_IT_WORKS.md).**

## Contents

[Purpose](#purpose) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Inputs](#inputs) ·
[Outputs](#outputs) · [Configuration settings](#configuration-settings) · [Dependencies](#dependencies) ·
[Did it work?](#did-it-work) · [Common errors](#common-errors) ·
[Known limitations](#known-limitations-and-known-issues) · [Testing](#testing) ·
[Support and ownership](#support-and-ownership) · [Project files](#project-files) · [Documents](#documents)

## Purpose

- **Right now:** one view of whether each way into HQ is running normally, with disruption first.
- **Over time:** a history that shows how reliable each line, route and road is, by hour, day and peak period.
- **For the course:** show every workshop outcome in a working automation that's ready for a CAB to review.

Who it's for: the owner during the demo; HQ staff and IT later, if it's approved for wider use (see the
[improvement plan](docs/13_improvement_plan.md)). Full scope and requirements:
[docs/02_scope_and_requirements.md](docs/02_scope_and_requirements.md).

## Quick start

From the repo folder (`ai-automation-course`), in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1               # the repo's shared Python environment
pip install -r requirements.txt            # first time only
cd 05-commute-tracker

python commute_monitor.py                  # one run
python commute_monitor.py --every          # repeat every 15 minutes (run_every_minutes) until Ctrl+C
python tests/run_all.py                    # check everything still works (no TfL calls)

python dashboard/dashboard_server.py       # the dashboard: opens http://127.0.0.1:8765/ (Ctrl+C stops it)

python demo_history.py status             # the live history and the saved copy in git (D-49)
python demo_history.py load               # add the saved runs to the live history (e.g. for a demo)
python demo_history.py save               # replace the saved copy with the live history
```

The live history (`output/history/`) isn't in git. A saved copy is, in `demo_history/` (47 runs from Thu 17 Dec
2026). `load` only adds runs the live history doesn't have; it never removes one. The runs keep their real
dates, so on another day use the dashboard's "Last 30 days" or "All" filter, and the monitor removes runs older
than `retention_days` (90) at its next run.

Leave about a minute between runs you start by hand: TfL limits back-to-back calls from users without a key.

**The dashboard** runs in its own window while the monitor runs in another. It has six pages: Your commute,
Live map, Lines, Buses and waits, Roads and Data health, and it picks up new runs by itself every minute. It
opens in dark green; the Theme button in the sidebar switches to light, and Collapse folds the sidebar to icons. The first time,
it spends about a minute fetching the shapes of the lines for the map from TfL, then reuses them for 30 days.
Your commute also answers "Getting busier or quieter?" (D-46): station busyness against the check before and a
usual day, and which lines are running better or worse than an hour ago. It needs about an hour of checks.
Options: `--port 8800`, `--no-browser`, `--refresh-map` (fetch the map shapes and usual busyness again), `--config`. Details:
[dashboard specification](docs/15_dashboard_specification.md).

### Command-line options

Options change one run only; `config.json` is never changed by them.

| Option | What it does | Example |
|---|---|---|
| `--config PATH` | Use a different settings file (another site, a test copy) | `--config other_site.json` |
| `--every [MINUTES]` | Repeat until Ctrl+C. With no number, uses `run_every_minutes` | `--every 15` |
| `--road-radius-km N` | Use a different road-works radius for this run | `--road-radius-km 3` |
| `--arrivals-window N` | Show departures due within N minutes for this run | `--arrivals-window 10` |

To run it unattended, use Windows Task Scheduler: steps in the
[support guide](docs/11_support_and_handover.md#run-it-with-windows-task-scheduler-the-workplace-option).

## How it works

1. **Read and check the settings** in `config.json`. Every problem is listed at once, in plain English, and
   the run stops before calling TfL. Why: a typo should never produce a half-right report.
2. **Check the output folders** can be written to, for the same reason.
3. **Ask TfL**: 19 calls in all (see [Inputs](#inputs)). If one station, stop or road fails, the rest still
   count, and the run is marked *partial*. Slow or busy replies are retried, but never so much that a run makes
   more than 20 calls.
4. **Apply the business rules:**
   1. **Disrupted:** a line's current status isn't "Good Service".
   2. **Severe:** the status is in `severe_statuses` (e.g. Part Closure).
   3. **Nearby road works:** within `road_radius_km` of HQ and happening now.
   4. **Departures:** due within `arrivals_window_minutes`, at most `arrivals_per_direction` per stop, line
      and direction.
   5. **Period:** AM peak, PM peak, off-peak or weekend.

   Planned events (e.g. a closure next week) are kept for the dashboard but don't count as disruption now.
5. **Write the outputs:** the report, the six history files (all six or none), and the log.
6. **Finish with an exit code** a scheduler can read: `0` ok, `2` partial, `1` failed.

Rules in detail: [solution design](docs/04_solution_design.md#business-rules-in-detail).

## Inputs

**`config.json`**: every setting (see [Configuration settings](#configuration-settings)).

**TfL's Unified API** (`https://api.tfl.gov.uk`, free, no key):

| Feed | What it gives | Calls per run |
|---|---|---|
| Rail line status | Bakerloo, Lioness, Central, Piccadilly, Elizabeth line, Mildmay | 1 |
| Bus route status | Routes 187, 224, 226, 228, 260, 440, 487 | 1 |
| National Rail status | Great Western Railway, Chiltern Railways (operator status only) | 1 |
| Road status | A40, North Circular (A406): the status of the whole road | 2 (one per road) |
| Road disruptions | Every road work across London (about 80), filtered to those near HQ | 1 |
| Live arrivals | Next departures at 6 stations and 4 bus stops | 10 (one per stop) |
| Station busyness (D-46) | How busy Harlesden, North Acton and Park Royal are right now (TfL has this for Underground stations only) | 3 (one per station) |
| **Total** | | **19** (16 before D-46) |

Requests carry only TfL's line, stop and road IDs and a generic User-Agent
(`ai-automation-course-commute-monitor/1.0`). Nothing personal is sent, and neither is the HQ postcode.

## Outputs

| File | What it holds | Kept |
|---|---|---|
| `output/commute_report.txt` | The position right now, in plain English (example below) | Replaced each run |
| `output/history/runs.csv` | One row per run: time, period, status, calls, warnings, counts | 90 days |
| `output/history/line_status.csv` | One row per line, route and operator per run: status, disrupted, severe, reason, planned | 90 days |
| `output/history/arrivals.csv` | One row per departure shown, per run | 90 days |
| `output/history/road_status.csv` | One row per road per run | 90 days |
| `output/history/road_disruptions.csv` | One row per nearby, current road work per run, with distance and map position | 90 days |
| `automation.log` | What each run did, with times: INFO, WARNING, ERROR | Grows; about 100 KB a day |

`output/` and `automation.log` are created by the script and aren't stored in git. Every history row carries
`run_id` (e.g. `20261217-104847`), which links the files together. The files are UTF-8 CSV with `true`/`false`
flags and ISO times; every column is in the
[data dictionary](docs/04_solution_design.md#history-files-the-dashboards-data).

Example report (17 December 2026, shortened; full copy in
[evidence/part7_commute_report.txt](evidence/part7_commute_report.txt)):

```
COMMUTE TO BIGHAMS HQ, PARK ROYAL (NW10 7AW): Thu 17 Dec 2026, 10:28 (off-peak)

DISRUPTION
   Central (tube): Minor Delays
      Central Line: Minor delays between North Acton and Ealing Broadway / West Ruislip and ...
   226 (bus): Special Service
      BRUNSWICK ROAD, W5: Route 226 is on diversion towards Golders Green Station due to ...
   Roads: 7 works within 5 km of HQ (of 82 across London), 0 closing a road
      2.9 km  A4000: Moderate works

GOOD SERVICE
   Rail: Bakerloo, Elizabeth line, Lioness, Mildmay, Piccadilly
   Buses: 187, 224, 228, 260, 440, 487
   National Rail: Chiltern Railways, Great Western Railway

PLANNED (not affecting services now)
   228: Special Service

NEXT DEPARTURES (next 30 minutes, up to 3 per line and direction)
   Harlesden (Underground)   Bakerloo to Elephant & Castle 0 min, Bakerloo to Harrow & Wealdstone 13 min ...

Run: ok, 16 calls, 0 failed, 0 warnings, 4.4 s. Powered by TfL Open Data.
```

The log from the run just before it, 16 seconds earlier (real lines, a few left out; from before D-46 added busyness, which adds a `Station busyness:` line and 3 calls):

```
2026-12-17 10:28:16 - INFO - Script started
2026-12-17 10:28:16 - INFO - Configuration loaded from config.json
2026-12-17 10:28:16 - INFO - Watching 6 rail lines, 7 bus routes, 2 operators, 2 roads, 6 stations, 4 bus stops near NW10 7AW
2026-12-17 10:28:22 - INFO - Rail lines: 6 checked, 1 disrupted (Central: Minor Delays)
2026-12-17 10:28:22 - INFO - Road works: 82 across London, 7 within 5 km, 0 closing a road
2026-12-17 10:28:22 - INFO - History updated: 5 files, 98 rows added, 0 old rows removed
2026-12-17 10:28:22 - INFO - Report written to output/commute_report.txt
2026-12-17 10:28:22 - INFO - Run completed: ok, 16 calls, 0 failed, 0 warnings, 5.3 s
```

What every log message means: [logging and monitoring](docs/08_logging_and_monitoring.md).

## Configuration settings

Everything that might change is in `config.json`. The only values kept in the code are about how it talks to
TfL: the number of retries, the 20-call limit and the User-Agent (decisions D-30 and D-37).

| Setting | What it does | Current value |
|---|---|---|
| `api_root` | TfL's web address | `https://api.tfl.gov.uk` |
| `timeout_seconds` | How long to wait for TfL before giving up on a call | 10 |
| `hq_name` | Name shown at the top of the report | Bighams HQ, Park Royal |
| `hq_postcode` | Shown in the report and log. Reference only: never sent anywhere | NW10 7AW |
| `hq_location` | Where distances to road works are measured from (the postcode's centre) | lat 51.534084, lon -0.268441 |
| `rail_lines` | Tube, Overground and Elizabeth line IDs to watch | bakerloo, lioness, central, piccadilly, elizabeth, mildmay |
| `bus_routes` | Bus routes to watch (may be empty: the feed is skipped) | 187, 224, 226, 228, 260, 440, 487 |
| `rail_operators` | National Rail operators to watch (may be empty) | great-western-railway, chiltern-railways |
| `roads` | Roads whose overall status is reported (may be empty) | a40, a406 |
| `stations` | Stations whose departures are shown (`id` and `name` each) | Harlesden (Underground); Harlesden (Overground); North Acton; Park Royal; Willesden Junction (Overground); Acton Main Line |
| `bus_stops` | Bus stops whose departures are shown (`id` and `name` each) | Barretts Green Road (U) and (W); Central Middlesex Hospital (C) and (A) |
| `crowding_stations` | Stations (IDs from `stations`) whose busyness is checked, one call each (may be empty) | Harlesden (Underground), North Acton, Park Royal |
| `road_radius_km` | Road works closer than this to HQ count as nearby (rule 3) | 5 |
| `arrivals_window_minutes` | Show departures due within this many minutes (rule 4) | 30 |
| `arrivals_per_direction` | At most this many per stop, line and direction (rule 4) | 3 |
| `good_statuses` | Statuses that mean no disruption (rule 1) | Good Service |
| `severe_statuses` | Statuses that count as severe (rule 2) | Severe Delays, Part Closure, Planned Closure, Suspended, Part Suspended, Service Closed |
| `peak_windows` | Peak periods; start included, end excluded (rule 5) | AM peak 07:00–10:00, PM peak 16:00–19:00 |
| `timezone` | Local time used for every time shown or saved | Europe/London |
| `output_folder` | Where the report goes (relative to the script) | output |
| `history_folder` | Where the six history files go | output/history |
| `report_file` | The report's file name | commute_report.txt |
| `retention_days` | History rows older than this are removed | 90 |
| `run_every_minutes` | Interval for `--every` when no number is given | 15 |

Valid ranges, the checks and their messages, and how to find TfL IDs are in the
[configuration guide](docs/05_configuration_guide.md). **To change a setting**, follow
[changing a setting safely](docs/05_configuration_guide.md#changing-a-setting-safely): keep a copy, edit, run
once and check the log, then commit the change with a message saying why.

## Dependencies

| Needs | Version | Why |
|---|---|---|
| Python | 3.11, the repo's `.venv` | Runs the script |
| `requests` | as installed from the repo's `requirements.txt` | Calls TfL |
| `tzdata` | as installed from `requirements.txt` | UK time zone data, which Windows doesn't include |
| Internet access to `api.tfl.gov.uk` | | The data source: free, no key or account |
| A web browser | current | The dashboard only (it's served from this PC) |

Everything else the script uses is part of Python's standard library.

## Did it work?

- **Exit code** (Task Scheduler's "Last Run Result"): `0` ok, `2` partial (something was skipped), `1` failed.
- **Log:** `Get-Content automation.log -Tail 20`. The last `Run completed` line says `ok`, `partial` or
  `failed`, with the number of calls and warnings.
- **Report:** the time at the top of `output/commute_report.txt` should be less than 15 minutes old when it's
  running every 15 minutes. If TfL couldn't be reached, the report says **NO DATA** rather than showing old news.
- **History:** `runs.csv` has a row for every run, failed ones included, so the dashboard can show gaps and
  failures.

## Common errors

| You see | Why | What to do |
|---|---|---|
| `config file not found` | Wrong folder, or the file was renamed | Run from `05-commute-tracker`, or use `--config` |
| `config.json isn't valid JSON (line N, column N)` | A typing slip in the file | Fix that line (usually a missing comma or quote) |
| `... must be ... (it's ...)` | A setting out of range | Use a value in the range given |
| `TfL didn't return rail line "..."` (warning) | Line ID misspelt or withdrawn | Check the ID ([finding TfL IDs](docs/05_configuration_guide.md#finding-tfl-ids)) |
| `Couldn't reach TfL` | No internet, or TfL is down | Check the connection. The next run tries again |
| `TfL busy (429)` (warning) | Too many calls close together | Leave longer between runs |
| `... is open in another program (Excel?)` | A history CSV is open in Excel | Close it and run again. Nothing was changed |
| `Something unexpected went wrong` | A bug | The full details are in `automation.log`; raise it with the owner |

Every message, with its fix: [support guide](docs/11_support_and_handover.md#common-errors).

## Known limitations and known issues

**By design (the demo's scope):**
- **National Rail:** operator status only. Live National Rail departures need a separate key.
- **Road status covers a whole road:** the A40 can show "Serious" because of works miles away. The
  distance-filtered road works are the better measure, so the report shows both and labels them.
- **Distances** are measured from the postcode's centre, as the crow flies.
- **No TfL key:** fine at 19 calls every 15 minutes. Many runs close together hit TfL's limit; those runs are
  partial, and never go over 20 calls. With 19 planned, a run has room for only one retry (D-46).
- **Busyness is for Underground stations only,** and there's no data on how full buses are: TfL doesn't publish
  either. Buses are judged by their waits instead.
- **Runs only while the PC is on and awake.** Gaps show in `runs.csv`.
- **The dashboard is for this PC only** (127.0.0.1). Sharing it is improvement I-04.
- **The street map comes from OpenStreetMap** (D-40): the browser loads the pictures for the area on screen,
  which shows OpenStreetMap that area (nothing about who's looking). Without internet the pictures are missing;
  everything on top still works. The A40 and A406 have no shape in TfL's data, so their rating is shown in a box
  on the map. The moving dots show a line is running; they aren't real trains or buses. Colours are from the
  latest check (up to 15 minutes old).
- **No alerts:** dashboard only, as agreed. Alerts are in the improvement plan.

**Found in testing, worth knowing:**
- TfL labels a bus diversion **"Special Service"**. The report shows TfL's reason underneath, which explains it.
- A config path typed in full (`C:\Users\<name>\...`) appears in the log as typed, so it can include the
  Windows user name. Check logs before sharing them (issue B9).
- `run_id` is to the second. Two runs in the same second would share one, which can't happen at 15-minute
  intervals.

**Changed during the build:** the planned Power BI dashboard became a local web dashboard (D-38), and a live
map was added (D-39). After Nick's review it gained a street map (D-40) and plainer pages (D-41).

## Testing

**39 test cases and 6 non-functional checks**, each with its expected result written before it was run
([test plan](docs/07_test_plan.md)). Every result, expected against actual: [test_results.txt](test_results.txt).

| Result | Tests |
|---|---|
| Pass | 42 of 45, including the workshop's own table: API returned data, report created, filters worked, configuration loaded; and the dashboard (TC-30, TC-38, TC-39, NC-05) |
| Pass, with a check left for the owner | TC-25 (bus status against the TfL Go app; TfL's bus page was down at the time), TC-28 (a real Excel lock; it was simulated) |
| Not yet possible | NC-06 (needs someone else to follow these documents) |

**Repeatable tests:** `python tests/run_all.py` runs all 173 checks in a few seconds, with no TfL calls (known
data, a fake TfL and temporary folders). Run it after any change to the script or the config.

Testing found 9 issues (B1–B9 in `test_results.txt`): 8 fixed, 1 noted. The most important: a line whose
status was missing would have shown as Good Service (B7), and with no internet a run was marked partial
instead of failed (B4).

## Support and ownership

| Role | Who |
|---|---|
| Owner and developer | Nick Lloyd, IT Solutions Architect & AI Adoption Lead |
| Support during the demo | The owner |
| Support beyond the demo | To be agreed through CAB |
| Data source | Transport for London: public API, no support agreement |

Runbook, daily checks, the Task Scheduler setup and the handover checklist:
[support and handover](docs/11_support_and_handover.md).

## Project files

```
05-commute-tracker/
├── README.md               this file (workshop Part 8)
├── HOW_IT_WORKS.md         a plain walkthrough of the whole project, for presenting
├── commute_monitor.py      the automation
├── config.json             every setting
├── test_results.txt        test results (workshop Part 6)
├── tests/                  repeatable tests; run_all.py runs them all
├── evidence/               reviewed copies of outputs, logs and test runs, by workshop part
├── docs/                   the design and support documents (below)
├── dashboard/              the web dashboard: dashboard_server.py and web/ (the page)
├── automation.log          created by the script (not in git)
└── output/                 created by the script (not in git): the report and history/
```

## Documents

| # | Document | What it's for |
|---|---|---|
| 01 | [Change request](docs/01_change_request.md) | CAB summary: impact, risk, testing, implementation, backout, approval |
| 02 | [Scope and requirements](docs/02_scope_and_requirements.md) | In and out of scope, assumptions, constraints, requirements with IDs, success criteria |
| 03 | [Automation definition](docs/03_automation_definition.md) | Workshop Part 1 worksheet |
| 04 | [Solution design](docs/04_solution_design.md) | Data flow, API calls, rules in detail, file layouts, command line |
| 05 | [Configuration guide](docs/05_configuration_guide.md) | Every setting and its validation |
| 06 | [AI development plan](docs/06_ai_development_plan.md) | Workshop Part 2; how AI output is checked; record of AI use |
| 07 | [Test plan](docs/07_test_plan.md) | 39 test cases with predicted results |
| 08 | [Logging and monitoring](docs/08_logging_and_monitoring.md) | What's logged, monitoring, audit trail |
| 09 | [Risk assessment](docs/09_risk_assessment.md) | Risks, human oversight, data protection, security, licensing |
| 10 | [Implementation and rollback](docs/10_implementation_and_rollback.md) | Build phases, demo-day plan, backout |
| 11 | [Support and handover](docs/11_support_and_handover.md) | Runbook and common errors |
| 12 | [Decision log](docs/12_decision_log.md) | Every decision and why |
| 13 | [Improvement plan](docs/13_improvement_plan.md) | From demo to production: what, why, who benefits |
| 14 | [Course requirements traceability](docs/14_course_requirements_traceability.md) | Every course requirement, where it's met, and the evidence |
| 15 | [Dashboard specification](docs/15_dashboard_specification.md) | The web dashboard and live map: pages, measures, security |

Powered by TfL Open Data.
