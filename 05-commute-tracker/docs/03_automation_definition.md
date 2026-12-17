# Automation definition worksheet

Workshop Part 1 (EG_02, section 2.2): "Complete an Automation Definition Worksheet". It uses the repo's
spec template ([02-automation-design/automation_spec_template.md](../../02-automation-design/automation_spec_template.md)).
The workshop's four headings come first: Inputs, Processing, Outputs, Business Rules.
Agreed 2026-12-17, before any code was written. Every value was checked against the live TfL API that day.

## The worksheet (EG_02 2.2)

| Heading | This automation |
|---|---|
| **Inputs** | Location (HQ); lines, routes, operators and roads to watch; stations and stops for arrivals; rule settings (radius, window, peak times); output files. All in `config.json` |
| **Processing** | Call the API → extract the data → apply the filters and rules → create the report and history |
| **Outputs** | Commute report (`commute_report.txt`); history files for the dashboard; log file (`automation.log`) |
| **Business rules** | Only report disrupted lines; flag severe ones; only road works near HQ and active now; only arrivals in the next 30 minutes; tag each run with its peak period |

The brief's football fields map across like this:

| Football brief | Commute monitor |
|---|---|
| League (`sco.1`) | Location and the lines, roads and stops to watch |
| Team filter (`Celtic`) | Lines, routes, stations and roads listed in config |
| Home team, away team, status, score | Line, mode, status, reason; arrival line, destination, minutes away; road work, severity, distance |
| "Only completed matches" | "Only disrupted lines", "only works within 5 km and active now" |
| `football_report.txt` | `commute_report.txt` |

## 1. The task today

- **What happens now?** Before travelling to HQ, staff check the TfL website or app for their line, maybe a bus
  app, and a map for traffic. Each source is separate.
- **Who, and how often?** Any of the HQ staff, every working day, before both journeys.
- **How long?** A few minutes each time, more when there's disruption and they need another route.
- **What goes wrong?** People miss disruption on a line they don't usually check. There's no record of which
  routes are unreliable at which times.

## 2. Is it worth automating?

| Question | Answer |
|---|---|
| Does it happen often? | Yes: twice a day, every working day, for many people |
| Rule-based, or judgement? | Rule-based: statuses, distances and times. Choosing a route stays with the person |
| Clearly defined? | Yes: the rules fit in one table (below) |
| Stable process? | Yes. TfL's API is long-established and versioned |
| Structured inputs? | Yes: JSON from one API |
| Time-consuming or error-prone by hand? | A few minutes each, but across many people. Building a history by hand is impractical |
| What does a mistake cost? | Low: someone is late. The dashboard advises, it doesn't decide |
| Time saved vs effort | Saves minutes per person per day; the build is one workshop |
| Simplify instead? | TfL's own app covers single journeys well. The new value is the combined HQ view and the history |

**Verdict:** automate the collection and rules; the person still chooses their route.

### Which platform?

**Choice: Python, with a local web dashboard.** Python does what it's strongest at: calling an API, processing
JSON, applying rules, and writing files on a schedule. A small Python web server on the PC shows the history
as an interactive dashboard with a live map, which updates itself and can be tested automatically. Power Automate isn't needed: there are no alerts in this scope, though it's the obvious
route for them later (see the improvement plan).

*Changed during the build:* the first plan was a Power BI dashboard (D-03), the owner's existing skill. It
became the local web dashboard (D-38), so nothing has to be built or refreshed by hand.

**Who maintains it, and where does it run?** Nick Lloyd, on the owner's PC, for the demo.

## 3. Inputs

| Input | Type | Format | Where from | How it arrives | Known problems |
|---|---|---|---|---|---|
| Settings | Configuration file | JSON | `config.json` | Read at the start of each run | Typos in IDs; invalid values |
| Line status (rail, bus, National Rail) | Data source | JSON | TfL `/Line/{ids}/Status`, `/Line/Mode/national-rail/Status` | Each run | Unknown line IDs are dropped silently |
| Road status | Data source | JSON | TfL `/Road/{id}/Status` | Each run, one call per road | One unknown road fails the whole call (so one road per call) |
| Road disruptions | Data source | JSON | TfL `/Road/all/Disruption` | Each run | Covers all London; must be filtered by distance |
| Live arrivals | Data source | JSON | TfL `/StopPoint/{id}/Arrivals` | Each run, one call per station or stop | Empty at night; unknown stops give 404 |
| Run options | Command line | Text | `--config`, `--every` and so on | When started | Invalid values |

## 4. Outputs

| Output | Type | Format | Who uses it | What they do with it |
|---|---|---|---|---|
| `commute_report.txt` | Report | Plain text | Anyone checking now; the course | Read the current position |
| `output/history/*.csv` (5 files) | Data | CSV | Web dashboard | Breakdowns and trends |
| Web dashboard | Web page | `dashboard/` (served on 127.0.0.1:8765) | Owner; course leader; future staff | See now, the live map and patterns |
| `automation.log` | Log | Text | Support | Check it ran; investigate failures |
| `test_results.txt` | Evidence | Text | Course leader; CAB | See what was tested |

## 5. Processing steps

| # | Step | Kind | Rule or judgement? | Tool | If it fails |
|---|---|---|---|---|---|
| 1 | Load and check `config.json` | Validation | Rule | Code | Stop, ERROR, exit 1 |
| 2 | Tag the run (time, day, period) | Calculation | Rule | Code | n/a |
| 3 | Rail and bus line status (two calls) | Retrieval | Rule | Code | Log WARNING, carry on (run "partial") |
| 4 | National Rail status (one call) | Retrieval | Rule | Code | As step 3 |
| 5 | Road status (one call per road) | Retrieval | Rule | Code | As step 3, for that road only |
| 6 | Road disruptions (one call) | Retrieval | Rule | Code | As step 3 |
| 7 | Arrivals (one call per station and stop) | Retrieval | Rule | Code | As step 3, for that stop only |
| 8 | Check every configured ID came back | Validation | Rule | Code | WARNING naming the missing ID |
| 9 | Apply business rules 1–5 | Transformation | Rule | Code | n/a |
| 10 | Add to history, remove old rows | Output | Rule | Code | Stop, ERROR, exit 1 (e.g. file locked) |
| 11 | Write the report | Output | Rule | Code | Stop, ERROR, exit 1 |
| 12 | Log a summary: counts, duration, status | Logging | Rule | Code | n/a |
| 13 | Choose a route | Decision | **Judgement** | **Person** | — |

Keeping the step count down:
- [x] Each step is needed. Removing any one loses a feed or a requirement
- [x] Rules everywhere; no AI at run time. Judgement (choosing a route) stays with the person
- [x] The config is checked first, so a bad setting fails before any API call
- [ ] It runs when the input changes, not on a timer. **Not possible:** TfL doesn't push changes, so it
      polls every 15 minutes (TfL's own cache is 30–60 seconds, so this is well within it)
- [x] Work is done once: each feed is fetched once per run and reused by the report and the history
- [x] Items are grouped: all rail lines in one call, all buses in one, all road works in one
- [x] A person only looks at exceptions: the report leads with disruptions

## 6. Edge cases and checks

| Bad day | What happens |
|---|---|
| A line ID is misspelt in config | TfL drops it silently, so the script compares requested and returned IDs, and logs a WARNING |
| A road ID is misspelt | That road's call gets 404. WARNING logged; other roads carry on |
| TfL is down or there's no network | Each feed fails. ERROR logged; run recorded as failed; exit code 1 |
| TfL says "too many requests" (429) | Wait and retry (2 attempts), then WARNING |
| Night time: no arrivals | Not an error. The report says "no arrivals in the next 30 minutes" |
| Nothing disrupted | Not an error. The report says "Good service on all watched lines" |
| A road work with no end date | Treated as ongoing |
| A road work with no location point | Can't measure its distance, so it's left out with a WARNING count |
| History file open in Excel | Clear message, ERROR, exit 1. No half-written rows |
| TfL changes a field name | Missing fields are logged, and that record is skipped rather than crashing |

**How we'll know the output is right:** spot-check the report against TfL's status page at the same time
(test TC-25). Rules are checked with test data where the right answer is known (TC-03 to TC-10).

## 7. Brief for the AI (workshop Part 2)

The starting prompt and the review questions are in [06_ai_development_plan.md](06_ai_development_plan.md).
The full brief for the finished script:

```
Build a Python 3.11 script, commute_monitor.py, using only the standard library and requests.
Read every setting from config.json (path can be overridden with --config). Validate the config
first and stop with one clear sentence and exit code 1 if anything is wrong.
Each run, call the TfL Unified API (https://api.tfl.gov.uk, no key, generic User-Agent, 10 s
timeout, retry 429 twice): line status for the configured rail lines and bus routes, National
Rail operator status, road status one road per call, all road disruptions, and arrivals for each
configured station and stop. Warn about any configured ID that TfL didn't return. If one feed
fails, log it and carry on with the others; mark the run "partial".
Rules: a line is disrupted if its status isn't "Good Service", and severe if its status is in
severe_statuses. Keep road disruptions within road_radius_km of hq_location and active now; flag
hasClosures. Keep arrivals within arrivals_window_minutes, at most arrivals_per_direction per line
and direction. Tag each run with day of week and period from peak_windows.
Append to five CSV history files (runs, line_status, arrivals, road_status, road_disruptions) with
fixed columns and ISO times; delete rows older than retention_days. Write commute_report.txt in
plain English, disruptions first, ending "Powered by TfL Open Data". Log each step to
automation.log as "%(asctime)s - %(levelname)s - %(message)s". With --every N, repeat every N
minutes until stopped. Never write secrets or personal data anywhere.
```
