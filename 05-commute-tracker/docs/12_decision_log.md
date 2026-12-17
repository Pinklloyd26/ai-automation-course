# Decision log

Course module 8: "Document automation assumptions and decisions". Every significant choice, why it was made,
and what else was considered. Add new decisions at the bottom; never rewrite old ones. If a decision changes,
add a new row that replaces it.

| ID | Date | Decision | Why | Alternatives considered | By |
|---|---|---|---|---|---|
| D-01 | 2026-12-17 | Use TfL instead of the brief's football (ESPN) API | The workshop allows another API with the same outcomes. TfL is official, documented and keyless, with a real business use for HQ staff | ESPN rugby/NBA, F1 (Jolpica), FSA hygiene ratings, Environment Agency floods, Carbon Intensity, FX rates | Nick |
| D-02 | 2026-12-17 | Cover rail, bus, National Rail and roads | Every way into HQ; the owner wanted several integrations | Tube only (too thin for breakdowns) | Nick |
| D-03 | 2026-12-17 | Power BI dashboard from CSV history | Owner's Power Platform skill; slicers and breakdowns built in; shareable at Bighams later | Python HTML page; live web app; Excel | Nick |
| D-04 | 2026-12-17 | Run every 15 minutes, all day | Fuller picture of disruption patterns than peak-only runs | Peak windows only; on demand | Nick |
| D-05 | 2026-12-17 | Demo scope: it must work today, not unattended for weeks | Course workshop deliverable | Production hosting (improvement plan) | Nick |
| D-06 | 2026-12-17 | No TfL key | Demo volume (16 calls / 15 min) works without one; nothing secret to manage | Free key in `.env` | Nick |
| D-07 | 2026-12-17 | No alerts | Keeps the workshop scope tight | Email via the existing Power Automate flow; Teams | Nick |
| D-08 | 2026-12-17 | HQ location from the real postcode, NW10 7AW (51.534084, -0.268441) | Distances should be from the office, not a station | Park Royal station as a stand-in (1.4 km off) | Nick |
| D-09 | 2026-12-17 | Postcode looked up once (postcodes.io), coordinates stored in config; the script never sends it | Least data sent outside; no runtime dependency on another service | Geocoding each run | Claude (agreed by Nick) |
| D-10 | 2026-12-17 | Stations: the two Harlesdens, North Acton, Park Royal, Willesden Junction, Acton Main Line | Nearest station on each line serving the area; Stonebridge Park left out (same lines as Harlesden) | Park Royal-centred set (before the real postcode) | Claude ("be logical") |
| D-11 | 2026-12-17 | Bus stops: Barretts Green Road U and W, Central Middlesex Hospital C and A | The nearest stops that, between them, cover all 7 HQ routes in both directions | The two nearest stops (487 only) | Claude ("be logical") |
| D-12 | 2026-12-17 | Night buses not included | Not commute routes for HQ hours | Include N-routes | Claude |
| D-13 | 2026-12-17 | Road radius 5 km | 3 km gave 1 work on the day; 5 km gave 7, enough for a meaningful dashboard | 3 km | Claude (agreed by Nick) |
| D-14 | 2026-12-17 | Retention 90 days | Enough for patterns; keeps files small | Keep all | Nick |
| D-15 | 2026-12-17 | Roads fetched one per call | TfL fails the whole call (404) if one road ID in a list is wrong | One call for all roads | Claude (from a live test) |
| D-16 | 2026-12-17 | Check every configured ID came back | TfL silently drops unknown line IDs from a list (200) | Trust the reply | Claude (from a live test) |
| D-17 | 2026-12-17 | One feed failing doesn't stop the others; run marked "partial"; exit code 2 | Partial data is still useful; the scheduler can tell partial from failed | Stop on first failure | Claude |
| D-18 | 2026-12-17 | One row per line per run, recording the most serious status | Simple, correct counts in Power BI; all statuses kept in a second column | One row per status | Claude |
| D-19 | 2026-12-17 | Tidy ("long") CSV files linked by `run_id` | Power BI works best with this; easy to append | One wide CSV; SQLite | Claude |
| D-20 | 2026-12-17 | `--every` loop for the demo day; Task Scheduler documented as the workplace option | One visible command, nothing to undo | Task Scheduler only | Claude |
| D-21 | 2026-12-17 | Build logging before full testing | The tests check the log, so it must exist first (the documents keep the workshop's order) | Strict workshop order | Claude |
| D-22 | 2026-12-17 | Project-specific repeatable tests live in `tests/` (an exception to the repo's "test scripts in the scratchpad" rule) | Evidence for the course and CAB must be repeatable by someone else | Scratchpad only | Claude (approved by Nick, 2026-12-17) |
| D-23 | 2026-12-17 | Claude Code instead of Copilot for the AI-assisted parts | The AI tool used across this repo; same draft-review-test method | Copilot | Nick |
| D-24 | 2026-12-17 | Retry a timed-out TfL call (same 2 retries as 429) | In the first Part 3 run, Willesden Junction took over 10 s once, then answered in 0.1 s: a blip, not an outage | Fail immediately; longer timeout | Claude (from a live run) |
| D-25 | 2026-12-17 | Extract each status's `isNow` flag | TfL lists planned events: route 228 and both National Rail operators showed "Special Service" for future dates, flagged isNow: false. Counting them would show false disruption. The rule for using it is decided in Part 4 | Ignore validity periods | Claude (from a live run) |
| D-26 | 2026-12-17 | Statuses that don't apply now are ignored for disrupted/severe, but kept in history (`planned`, `planned_statuses`). A line with only planned statuses counts as Good Service | Shows only real disruption now, while the dashboard can still show what's coming | Ignore them completely; count them as disrupted | Nick (Claude's recommendation) |
| D-27 | 2026-12-17 | Report every config problem at once, naming the file used | One fix-and-rerun instead of one per problem; clear when testing with other files | Stop at the first problem | Claude |
| D-28 | 2026-12-17 | Settings passed into functions as arguments, not read from globals | Tests can give each rule its own values; the same code serves any config file | Module-level constants set from config | Claude |
| D-29 | 2026-12-17 | With `--every`, config is read once at the start | A bad edit mid-run can't break a running demo; restart to pick up changes | Re-read every run | Claude |
| D-30 | 2026-12-17 | API retries and User-Agent stay in code, not config | They're how the program works, not business settings (DG_06 configuration vs logic) | All in config | Claude |
| D-31 | 2026-12-17 | Log "Script started / completed" for the program and "Run started / completed" for each run | With `--every`, one script runs many times; each run still needs its own start, counts and finish (EG_02 2.8). Changes the example wording in the logging plan | One "Script started" per run | Claude |
| D-32 | 2026-12-17 | History CSVs written as UTF-8 with a byte-order mark (`utf-8-sig`) | Power BI reads it as UTF-8; without the mark Excel garbles characters like the "–" in TfL's reasons. Still UTF-8, so NFR-07 holds | Plain UTF-8 | Claude |
| D-33 | 2026-12-17 | A run is `failed` when TfL answered no call at all | Stops and roads fail one at a time (D-24), so with no network every feed returned empty rather than failing, and the run showed as `partial`. Found by the TC-23 test (B4) | "Every feed raised an error" | Claude (from a test) |
| D-34 | 2026-12-17 | History saved all or nothing: check all 5 files for locks, write 5 temporary files, then swap. A locked file stops the run with nothing changed, so that run is in the log but not `runs.csv`. When nothing could be fetched, the report is replaced by a "NO DATA" notice | NFR-08: a half-updated history would give Power BI mismatched files. A stale report could be mistaken for current | Save file by file; keep the last good report | Claude |
| D-35 | 2026-12-17 | Output and logging tests use a fake TfL (replacing `requests.get`) and imitate Excel's lock with a Windows file handle | Repeatable offline, with no calls to TfL. A real Excel check is still part of TC-28 in Part 6 | Only manual tests | Claude |
| D-36 | 2026-12-17 | NC-01's expected result becomes "no personal data or secrets in outputs, and requests carry only TfL IDs". The HQ postcode and name stay in the report heading and the log's selection line | The design puts them there on purpose. They're the company's business address, not personal data, and never sent to TfL. The original wording ("nothing found") contradicted the design | Remove the postcode from the report and log | Nick (Claude's recommendation) |
| D-37 | 2026-12-17 | Retry budget: a run's retries only use what's left of 20 calls after its planned calls (4 with the standard config). Once used up, a failing call isn't retried, and the log says so once | Back-to-back test runs hit TfL's rate limit and retries pushed a run to 36 calls, breaking NFR-06 (B8). Retrying harder when TfL says "busy" also makes the limit worse | Count only planned calls towards NFR-06; accept as a known limitation | Nick (Claude's recommendation) |
