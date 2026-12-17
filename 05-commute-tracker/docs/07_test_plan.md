# Test plan

Workshop Part 6 and course module 7. Tests cover **inputs, processing and outputs**, not just whether the
script runs (DG_07). Cases are **normal, boundary and invalid**, plus deliberate attempts to break it. Each
expected result was written **before** running, as DG_07 asks ("predict what will happen"). Results go in
[../test_results.txt](../test_results.txt): expected, actual, pass/fail, and any issue with how it was resolved.

## How tests are run

| Kind | How | Real TfL? |
|---|---|---|
| Live | Run the script normally, or with a test config | Yes |
| Test data | The script reads saved TfL replies from `tests/data/` instead of calling TfL (fixtures with known answers, e.g. a "Severe Delays" line) | No |
| Fake TfL | A local test server that answers like TfL but can return 429, 500, or broken data | No |
| Manual | Steps done by hand (lock a file in Excel, unplug the network, open Power BI) | Varies |

Tests never edit the real `config.json`. They use `--config tests/config.test.json` or a copy.

## Manual checklist (DG_07 "Manual testing checklist")

| Before running | After running | Integration checks |
|---|---|---|
| ☐ `config.json` exists and is valid | ☐ No errors reported | ☐ TfL returned data for every feed |
| ☐ Lines, stops and roads are correct | ☐ Report created and readable | ☐ History files updated |
| ☐ Radius and window are sensible | ☐ Report matches TfL's status page | ☐ Power BI refresh shows the new run |
| ☐ Output folder is writable | ☐ Log has a new entry | ☐ Scheduled run happened on time |

## Test cases

Requirement IDs are from [02_scope_and_requirements.md](02_scope_and_requirements.md).

### Functional: does it do what it should?

| ID | Test | How | Expected (predicted before running) | Covers |
|---|---|---|---|---|
| TC-01 | Normal run | Live, real config | Exit 0. Report written; 5 history files created with headers; log shows start → feeds → counts → files → finished. 16 calls | FR-01–06, FR-10, NFR-04 |
| TC-02 | Second run adds to history | Run twice | Each history file gains the second run's rows; header appears once; `runs.csv` has 2 rows | FR-09 |
| TC-03 | Disrupted rule | Test data: Central "Minor Delays" | Central `disrupted=true`, `severe=false`; listed under DISRUPTION | FR-07 |
| TC-04 | Severe rule | Test data: Central "Severe Delays" | `severe=true`; report flags it as severe | FR-07 |
| TC-05 | Several statuses on one line | Test data: "Part Closure" and "Minor Delays" | Status = Part Closure (most serious); `all_statuses` lists both | FR-07 |
| TC-06 | Radius filter | Live: radius 3, then 5 | Fewer works at 3 km than at 5 km (on 2026-12-17: 1 and 7) | FR-05 |
| TC-07 | Active-now filter | Test data: one work starting tomorrow, one ended yesterday, one with no end date | Only the no-end-date work is kept | FR-05 |
| TC-08 | Road closure flag | Test data: work with `hasClosures=true` | `closes_road=true`; report says it closes the road | FR-05 |
| TC-09 | Arrivals window and limit | Live: window 5, then 30; limit 1 | Fewer arrivals at 5 than 30; never more than 1 per stop, line and direction with limit 1 | FR-06 |
| TC-10 | Period tags (boundaries) | Test data: 06:59, 07:00, 09:59, 10:00, 16:00, 19:00 on a weekday; 08:00 on a Saturday | off-peak, AM peak, AM peak, off-peak, PM peak, off-peak, weekend | FR-08 |
| TC-11 | Retention | Test data: history with rows 91 and 89 days old | 91-day rows removed; 89-day rows kept | FR-09 |
| TC-12 | Command-line override | `--road-radius-km 3` | Uses 3 km for this run; `config.json` unchanged | FR-11 |
| TC-13 | Repeat mode | `--every 1` for 3 minutes | 3 runs logged about 1 minute apart; Ctrl+C stops it cleanly | FR-12 |

### Input: valid, invalid, missing (the workshop's "valid team / invalid team")

| ID | Test | How | Expected | Covers |
|---|---|---|---|---|
| TC-14 | Missing config file | Rename `config.json` | `Stopped: config file not found`; ERROR in log; exit 1; no TfL calls | NFR-01 |
| TC-15 | Invalid JSON | Remove a comma | `isn't valid JSON (line N, column N)`; exit 1 | NFR-01 |
| TC-16 | Missing setting | Delete `road_radius_km` | `missing these settings: road_radius_km`; exit 1 | NFR-01 |
| TC-17 | Out-of-range values | Radius -1; window 0; retention 0; lat 0 | Each rejected, naming the setting and the allowed range; exit 1 | NFR-01 |
| TC-18 | Empty optional list | `bus_routes: []` | Bus feed skipped with INFO; everything else normal; exit 0 | NFR-01 |
| TC-19 | Invalid line ID (like an invalid team) | Add `"notaline"` to `rail_lines` | TfL ignores it, so a WARNING names it; others fine; exit 2 (partial) | FR-14, NFR-03 |
| TC-20 | Invalid stop ID | Add stop `490NOTASTOP` | WARNING: 404 for that stop; other stops fine; exit 2 | FR-14, NFR-03 |
| TC-21 | Invalid road ID | Add road `a999` | WARNING for a999; A40 and A406 still reported; exit 2 | FR-14, NFR-03 |
| TC-22 | Different site (like the workshop's "English league") | `--config` with another location (e.g. Bighams' Somerset site has no TfL data, so use a London office location) | Distances and nearby works change; runs normally | FR-11 |

### Integration and failure: break it (DG_07 "Break the automation")

| ID | Test | How | Expected | Covers |
|---|---|---|---|---|
| TC-23 | No network | Turn off Wi-Fi | Each feed WARNING, then ERROR "couldn't reach TfL"; run recorded as failed; exit 1; no traceback | NFR-02 |
| TC-24 | TfL too busy (429) | Fake TfL returns 429, then 200 | Waits, retries, succeeds; log notes the retry. Fake returns only 429: feed fails after 2 retries; partial | NFR-02 |
| TC-25 | Output is correct (validation) | Live; compare with tfl.gov.uk status at the same time | Every line's status matches TfL's page; next arrivals look plausible against the TfL website | FR-01–06 |
| TC-26 | Unexpected data format | Fake TfL drops `lineStatuses` / `point` fields | Records skipped with a WARNING count; no crash | NFR-02 |
| TC-27 | Invalid output location | `output_folder: "Z:\\nowhere"` | `Couldn't create the output folder Z:\nowhere`; ERROR; exit 1 | NFR-01 |
| TC-28 | History file locked | Open `line_status.csv` in Excel, run | `line_status.csv is open in another program (Excel?). Close it and run again`; ERROR; exit 1; file unchanged | NFR-08 |
| TC-29 | Nothing to report | Test data: all Good Service, no works | Report says "Good service on every watched line" and "no road works within 5 km"; exit 0 | FR-10 |
| TC-30 | Power BI integration | Open the dashboard; refresh after a new run | All 5 files load; relationships on `run_id` work; slicers filter every page; the new run appears | FR-13 |

### Non-functional checks (by inspection)

| ID | Check | How | Expected | Covers |
|---|---|---|---|---|
| NC-01 | No secrets or personal data | Search the log, report, history files and request URLs for the postcode, names and emails | Nothing found; requests contain only line, stop and road IDs | NFR-05 |
| NC-02 | Speed and call count | `runs.csv` after TC-01 and the demo day | Every run under 60 s and no more than 20 calls | NFR-06 |
| NC-03 | CSV format | Open each history file in a text editor | UTF-8, header row, fixed column order, ISO times, `true`/`false` | NFR-07 |
| NC-04 | Dependencies | Read the script's imports | Standard library, `requests`, `tzdata` only | NFR-09 |
| NC-05 | Attribution | Look at the report and every dashboard page | "Powered by TfL Open Data" on each | NFR-10 |
| NC-06 | Supportable by someone else | Someone other than the owner follows the README and support guide to run it once and find that run in the log and dashboard (or the owner does it, following only the documents) | Done without help | NFR-11 |

### Logging evidence (workshop Part 7, module 8)

Checked as part of the tests above:

| Check | From |
|---|---|
| Script started, config loaded, location used, number processed per feed, output files created, errors | TC-01, TC-23 |
| An error was logged successfully (Module 8 deliverable: "Evidence that an error was logged") | TC-14, TC-28 |
| Each run adds entries rather than overwriting | TC-02 |

## The workshop's own table (EG_02 2.7)

Filled in from the results above, in the course's format, in `test_results.txt`:

| Test | Pass/Fail | From |
|---|---|---|
| API returned data | | TC-01 |
| Report created | | TC-01 |
| Team filter worked (line, stop and road filters) | | TC-06, TC-09, TC-19 |
| Configuration loaded | | TC-01, TC-14 |

## Exit criteria

- All "Must" requirements have a passed test, or an accepted exception recorded in `test_results.txt`.
- Any failure is fixed and re-tested, or recorded as a known limitation in the README.
- TC-01 is run again after the last code change.
