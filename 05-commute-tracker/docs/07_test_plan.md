# Test plan

Workshop Part 6 and course module 7. Tests cover **inputs, processing and outputs**, not just whether the
script runs (DG_07). Cases are **normal, boundary and invalid**, plus deliberate attempts to break it. Each
expected result was written **before** running, as DG_07 asks ("predict what will happen"). Results go in
[../test_results.txt](../test_results.txt): expected, actual, pass/fail, and any issue with how it was resolved.

## How tests are run

| Kind | How (as built) | Real TfL? |
|---|---|---|
| Live | Run the script normally, or with a copy of the config whose output goes to a temporary folder | Yes |
| Test data | Known records written inside the test files, e.g. a "Severe Delays" line (`tests/test_rules.py`) | No |
| Fake TfL | Inside `tests/test_output.py`: a stand-in for `requests.get` that answers like TfL, or returns 429, 500, a non-JSON reply, a timeout or broken data (D-35). Simpler than the local test server first planned, and it tests the same code | No |
| Manual | Steps done by hand (lock a file in Excel, open the dashboard, compare with tfl.gov.uk) | Varies |

**Run every repeatable test with one command:** `python tests/run_all.py` (exit 0 = all passed). Run it after
any change to the script or config.

Tests never edit the real `config.json`, history or log: they use copies in temporary folders. Leave about
a minute between live runs: TfL limits back-to-back calls without a key (issue B8 in `test_results.txt`).

## Manual checklist (DG_07 "Manual testing checklist")

| Before running | After running | Integration checks |
|---|---|---|
| ☐ `config.json` exists and is valid | ☐ No errors reported | ☐ TfL returned data for every feed |
| ☐ Lines, stops and roads are correct | ☐ Report created and readable | ☐ History files updated |
| ☐ Radius and window are sensible | ☐ Report matches TfL's status page | ☐ Dashboard shows the new run |
| ☐ Output folder is writable | ☐ Log has a new entry | ☐ Scheduled run happened on time |

## Test cases

Requirement IDs are from [02_scope_and_requirements.md](02_scope_and_requirements.md).

### Functional: does it do what it should?

| ID | Test | How | Expected (predicted before running) | Covers |
|---|---|---|---|---|
| TC-01 | Normal run | Live, real config | Exit 0. Report written; 6 history files created with headers; log shows start → feeds → counts → files → finished. 19 calls (16 before D-46) | FR-01–06, FR-10, NFR-04 |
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
| TC-30 | Dashboard figures (reworded for D-38; figures from D-41) | Known history in a temporary folder → `build_dashboard()`; then open every page in a browser | Every page's figures match a hand count (latest run, counts, problems per line and part of day, status blocks, typical/shortest/longest waits, works with direction, road ratings, run health); filters change them; empty history doesn't break it; every page draws with no script errors | FR-13 |

### Added in Part 6 (from the AI test-design review below)

Expected results written before running, like the rest.

| ID | Test | How | Expected | Covers |
|---|---|---|---|---|
| TC-31 | Config saved "UTF-8 with BOM" | Save a valid config the way Notepad's "UTF-8 with BOM" option does | Loads normally, same settings | NFR-01 |
| TC-32 | TfL server error | Fake TfL returns 500 for bus routes | Bus routes ERROR; other feeds saved; partial; exit 2 | NFR-02, NFR-03 |
| TC-33 | Reply that isn't JSON | Fake TfL returns text for road disruptions | Plain message; partial; no traceback | NFR-02 |
| TC-34 | Slow, then fine | Fake TfL times out once, then answers | Retried (D-24); WARNING logged; run ok | NFR-02 |
| TC-35 | Empty history file | Replace a history file with a 0-byte file | Started afresh with its header; run ok | NFR-07 |
| TC-36 | Invalid repeat interval | `--every -1` | Refused with a plain message; exit 1; no TfL calls | NFR-01 |
| TC-37 | TfL busy for a long time (added after B8) | Fake TfL returns 429 to every call, then to the first 6 | Never more than 20 calls a run (19 planned + 1 retry since D-46; 16 + 4 before); log says once when retries are used up | NFR-06 |
| TC-38 | Dashboard server safety (added for D-38) | Start the server; send requests with another Host, for other files, and with POST/PUT/DELETE; read the page's files | 127.0.0.1 only; strict Content Security Policy; 403 for another Host; 404 for `config.json`, `.env`, the code and `../`; 405 for anything but GET; no inline script or style; no `innerHTML`; nothing from the internet except OpenStreetMap's map pictures (D-40) | NFR-09, R-11 |
| TC-39 | Map shapes (added for D-39) | Fake TfL; then no saved file, a recent file, an old file with TfL offline, no file with TfL offline | Watched lines fetched both ways, others once; shapes saved and reused under 30 days; old shapes still used if TfL is offline; plain "failed" message if there are none; never a crash | FR-13, R-03 |
| TC-40 | Busier or quieter, better or worse (added for D-46) | Fake TfL busyness replies (one with no data); known history of five checks with status, wait and busyness changes; a fake typical-day profile; TfL offline | Busyness saved as a percentage per station, a no-data station kept as blank (never 0); report and log list it. Dashboard: trend against the check before (only within 45 min), comparison with the usual level, headline; lines better/worse by status, then by typical wait (2+ min); "not ready" with one check; usual profile fetched once, reused, refetched when the stations change, no crash offline | FR-13, NFR-06 |
| TC-41 | Demo history: save and load (added for D-49) | Temporary live and demo folders and a config copy: live history of 3 runs; save; load into a live history of 1 run that overlaps 1 saved run; load again; a locked live file; nothing saved; a run older than retention_days | `save` copies all six files; `load` adds only the missing runs (matched by run_id), all six files, in time order, and changes no live row; loading twice adds nothing; a locked file stops it with the Excel message and leaves every file as it was; nothing saved gives a plain message and exit 1; a run older than retention_days is added with a note that the monitor will remove it | FR-13, NFR-08 |

## AI test-design review (Part 6, DG_07)

**Prompt:** "Suggest test cases, boundary values and invalid inputs for this script" (DG_07), given
`commute_monitor.py` and this plan. **AI:** Claude Code, 2026-12-17. A person decides what's kept.

| Suggestion | Decision | Why |
|---|---|---|
| Config saved with a BOM by Notepad | Added as TC-31 | Checked first: it **failed** (B6). Fixed |
| TfL 500, non-JSON reply, timeout then success | Added as TC-32 to TC-34 | Each is a separate code path in `get_json()` that no test reached |
| A field missing from a line (TC-26 made concrete) | Built | It **failed**: the line showed as Good Service (B7). Fixed |
| Empty history file | Added as TC-35 | Possible after a crash or a hand edit |
| `--every 0` and negative values | Added as TC-36 (negative); 0 already means "use the config" (TC-13) | |
| Negative `timeToStation` (a vehicle already gone) | Not added | Checked 146 live arrivals: lowest was 0. Nothing to suggest TfL sends negatives; not tested on a guess |
| Two runs in the same second share a `run_id` | Not added | Runs are 15 minutes apart. Seen only in the fast test suite, which counts rows instead |
| Many back-to-back live runs | Not planned, but **happened**: TfL rate-limited them | B8. Nick chose a retry budget (D-37); TC-37 added |

### Non-functional checks (by inspection)

| ID | Check | How | Expected | Covers |
|---|---|---|---|---|
| NC-01 | No secrets or personal data | Search the log, report, history files and request URLs for names, emails and secrets; check what requests contain | No personal data or secrets in any output; requests contain only line, stop and road IDs and the generic User-Agent. The HQ postcode and name appear in the report heading and log by design: the company's address, not personal data (reworded 2026-12-17, D-36) | NFR-05 |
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
