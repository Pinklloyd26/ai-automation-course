# Scope and requirements

## Objectives

1. Show, in one place, whether each way into Bighams HQ is running normally right now.
2. Build up a history that shows how reliable each line, route and road is, by hour and day.
3. Show every outcome of the course workshop (EG_02, section 2) in a working, documented automation.

## Stakeholders

| Stakeholder | Interest |
|---|---|
| Nick Lloyd (owner, developer) | Builds, runs and supports the demo |
| Course leader (QA) | Assesses it against the workshop success criteria |
| HQ staff (future users) | Would use the dashboard to plan journeys. Not users during the demo |
| IT / CAB (future) | Would approve it for wider use. See the improvement plan |

## In scope

- One Python script, `commute_monitor.py`, run by hand, by a timed loop, or by Windows Task Scheduler
- Six TfL data feeds: rail line status, bus route status, National Rail operator status, road status, road
  disruptions, live arrivals
- Business rules for disruption, severity, distance, arrival window and peak periods
- `config.json` for every setting, plus command-line options for one-off overrides
- Output: a snapshot report, five history CSV files (six since D-46 added station busyness), a log file
- Testing, with results recorded
- A local web dashboard reading the history files, with a live map (D-38, D-39; it replaced the planned Power BI dashboard)
- Full documentation (this folder)

## Out of scope (for this demo)

- Alerts (email, Teams). Listed in the improvement plan
- Journeys for individual staff (needs home locations, which is personal data)
- National Rail live departures (needs a separate key)
- Running anywhere but the owner's PC; publishing the dashboard to other people
- Running unattended long term (the demo needs to work today)

## Assumptions

| # | Assumption |
|---|---|
| A1 | The TfL Unified API stays free and needs no key at this volume (checked 2026-12-17) |
| A2 | The postcode's centre point (51.534084, -0.268441) is close enough to the office for distances |
| A3 | The PC stays on and awake during the demo day |
| A4 | Python 3.11, the `requests` package and a web browser are available on the PC (Power BI Desktop no longer needed: D-38) |
| A5 | Public transport data isn't commercially sensitive or personal |

## Constraints

- The course expects the deliverable file names `config.json`, `automation.log`, `test_results.txt`,
  `README.md`, with the script and report named after the project. They become `commute_monitor.py` and
  `commute_report.txt`
- Course and repo rules: settings in config, not code; no secrets in the repo; test without side effects
- Generic User-Agent; no personal or company details sent to outside services

## Requirements

Each requirement has an ID. Test cases (in [07_test_plan.md](07_test_plan.md)) and the traceability matrix
refer to these.

### Functional

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Get the status of each configured rail line (tube, Overground, Elizabeth line) | Must |
| FR-02 | Get the status of each configured bus route | Must |
| FR-03 | Get the status of each configured National Rail operator | Should |
| FR-04 | Get the status of each configured road | Must |
| FR-05 | Get road disruptions; keep only those within the configured radius of HQ and active now; flag those that close a road | Must |
| FR-06 | Get live arrivals for each configured station and bus stop; keep only those within the arrivals window, up to the per-direction limit | Must |
| FR-07 | Mark each line and route as disrupted (not Good Service) and/or severe (status in the severe list) | Must |
| FR-08 | Tag each run with its day of week and period (AM peak, PM peak, off-peak, weekend) | Must |
| FR-09 | Add each run's results to the history files, and remove rows older than the retention period | Must |
| FR-10 | Write a plain-English report of the current position | Must |
| FR-11 | Read every setting from `config.json`. Allow `--config` and one-off overrides on the command line | Must |
| FR-12 | Repeat every N minutes when asked (`--every`), for the demo day | Should |
| FR-13 | Provide a dashboard reading the history files (a local web dashboard since D-38; first planned in Power BI) | Must |
| FR-14 | Warn when an ID in the config doesn't exist at TfL (TfL silently drops unknown line IDs) | Must |

### Non-functional

| ID | Requirement | Priority |
|---|---|---|
| NFR-01 | Check the config before calling TfL. A bad setting stops the run with one clear sentence, an ERROR in the log, and exit code 1 | Must |
| NFR-02 | Handle network failures, timeouts (10 s), HTTP errors and rate limiting (429: wait and retry) without a traceback | Must |
| NFR-03 | One feed failing doesn't stop the others. The run is recorded as "partial" and the failure is logged | Must |
| NFR-04 | Log every run to `automation.log` in the course format (`%(asctime)s - %(levelname)s - %(message)s`) | Must |
| NFR-05 | No secrets, keys or personal data in code, config, logs or output | Must |
| NFR-06 | A run finishes in under 60 seconds, with no more than 20 TfL calls | Should |
| NFR-07 | History files are UTF-8 CSV, with fixed column order and ISO 8601 times, ready for the web dashboard (and for Excel or Power BI if wanted later) | Must |
| NFR-08 | If a history file is locked (e.g. open in Excel), stop with a clear message and don't corrupt the file | Must |
| NFR-09 | Only the Python standard library plus `requests` | Should |
| NFR-10 | Show "Powered by TfL Open Data" in the report and the dashboard | Must |
| NFR-11 | Another person can run, check and support it from the documentation alone | Must |

## Success criteria

The demo is successful when:

1. Every "Must" requirement is met, and shown by a passed test case or other evidence.
2. Every course workshop success criterion (EG_02 2.10.1) is evidenced in
   [14_course_requirements_traceability.md](14_course_requirements_traceability.md).
3. It runs every 15 minutes for the demo day with no failed runs that weren't explained in the log.
4. The dashboard shows the current position and at least one breakdown by hour.
