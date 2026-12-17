# Logging and monitoring

Workshop Part 7 and course module 8. "If you can't see what happened, you can't support it" (DG_08).

## Logging

- **File:** `automation.log`, next to the script. Each run adds to the end, so it builds up a history.
- **Format** (the course's):

  ```python
  logging.basicConfig(
      filename="automation.log",
      encoding="utf-8",
      level=logging.INFO,
      format="%(asctime)s - %(levelname)s - %(message)s",
      datefmt="%Y-%m-%d %H:%M:%S",
  )
  ```
- **Levels:**
  - **INFO:** normal progress.
  - **WARNING:** something was skipped, but the run carried on.
  - **ERROR:** the run stopped or a feed failed completely.
- **Never logged:** secrets (there are none), personal data, or full TfL replies.

### What each run logs

The workshop's list (EG_02 2.8) is in bold. The rest is added for support.

Messages below are the script's real wording (2026-12-17): from the live log in `evidence/part7_automation_log.txt`,
or, for problems that can't be caused safely live (404, 429, no network, a locked file), from `tests/test_output.py`.
"Script" is the program; "Run" is one check of TfL. With `--every`, one script does many runs (D-31).

| When | Level | Real message |
|---|---|---|
| **Script started** | INFO | `Script started` (or `Script started (repeating with --every)`) |
| Config loaded | INFO | `Configuration loaded from config.json` |
| **Selection (the brief's "league selected")** | INFO | `Watching 6 rail lines, 7 bus routes, 2 operators, 2 roads, 6 stations, 4 bus stops near NW10 7AW` |
| Each run starts | INFO | `Run started (run 20261217-102816, off-peak)` |
| **Number processed**, per feed | INFO | `Rail lines: 6 checked, 1 disrupted (Central: Minor Delays)` |
| | INFO | `Bus routes: 7 checked, 1 disrupted (226: Special Service)` |
| | INFO | `Road status: A40 Serious, North Circular (A406) Serious` |
| | INFO | `Road works: 82 across London, 7 within 5 km, 0 closing a road` |
| | INFO | `Arrivals fetched from 10 of 10 stations and stops`, then `Arrivals: 73 kept of 142 due` |
| | INFO | `Station busyness: Harlesden (Underground) 12.5%, North Acton 13.7%, Park Royal 14.5%` (D-46) |
| | INFO | `Bus routes: none listed in the config (bus_routes), so skipped` |
| Something skipped | WARNING | `TfL didn't return rail line "notaline". Check the ID` |
| | WARNING | `Park Royal skipped: TfL doesn't recognise /StopPoint/{id}/Arrivals (404). Check the ID` |
| | WARNING | `TfL busy (429) on /Line/…/Status; retrying in 2 s` and `TfL was slow (/StopPoint/…); trying again` |
| **Output files created** | INFO | `History updated: 6 files, 98 rows added, 0 old rows removed` |
| | INFO | `Report written to output/commute_report.txt` |
| **Errors encountered** | ERROR | `Rail lines failed: Couldn't reach TfL. Check the internet connection` |
| | ERROR | `Nothing could be fetched from TfL this run` |
| | ERROR | `line_status.csv is open in another program (Excel?). Close it and run again` |
| | ERROR | `Stopped: config file not found: …` (each config problem on its own line) |
| Each run finishes | INFO | `Run completed: ok, 19 calls, 0 failed, 0 warnings, 5.3 s` (16 calls before D-46) |
| | WARNING | `Run completed: partial, 19 calls, 0 failed, 1 warnings, 5.1 s` |
| | ERROR | `Run completed: failed, …` |
| **Script completed** | INFO | `Script completed (exit code 0)`, or with `--every`: `Script completed: stopped by you (Ctrl+C) after 12 runs` |

Every message on screen during a run is also in the log, so the log alone tells the story.

Unexpected errors (bugs) are logged with `logging.exception("Unexpected error")`, which records the full traceback **in the log**
for support. The person running it sees one plain sentence: "Something unexpected went wrong. Details are in automation.log".

### Log size

At about 12 lines a run and 96 runs a day, the log grows by about 1,200 lines a day, roughly 100 KB. That's
fine for a demo. For long-term running, the improvement plan adds a rotating log (keep 30 days).

## Monitoring

Logging records what happened. Monitoring spots when something's wrong (DG_08).

| Signal | Where | What "wrong" looks like | Who notices |
|---|---|---|---|
| Run status | `runs.csv` → dashboard "Data health" page | Any `failed`; a lot of `partial` | Owner, at a glance |
| Missed runs | `runs.csv` → runs per hour | Fewer than 4 runs in an hour (expected every 15 minutes) | Dashboard shows the gap |
| Recurring warnings | `automation.log` | The same warning many times (e.g. a stop that no longer exists) | Owner's daily check; AI log summary |
| Data freshness | Dashboard header, every page (was the "Now" page; D-44) | Next run more than 5 minutes overdue (amber, LATE; D-45); latest run more than 30 minutes old (red, STALE) | Shown on the page: the LIVE marker changes colour and word, next to the last check's time |
| Exit code | Windows Task Scheduler "Last Run Result" | `0x1` (failed) or `0x2` (partial) | Owner |

**Demo day:** the owner checks the dashboard's Data health page and the log tail morning, midday and
afternoon. **Beyond the demo:** the improvement plan adds an automatic alert, using the existing Power
Automate HTTP pattern, when a run fails or no run has happened for 45 minutes.

## Audit trail

| Question someone might ask | Answer from |
|---|---|
| Did it run at 08:15? | `runs.csv` row and log lines for run 20261217-081500 |
| What did it see then? | `line_status.csv`, `arrivals.csv`, `road_disruptions.csv` for that `run_id` |
| Why was a line shown as severe? | `status` / `all_statuses` / `reason` in `line_status.csv`, plus the rules in the solution design |
| What settings were in force? | `config.json` in git history at that date |
| Who changed the code or settings, and when? | git history |

## Reviewing logs with AI (DG_08)

Allowed, with the course's rules:
1. Remove sensitive information first. These logs contain none, but check every time.
2. Ask focused questions, e.g. "Summarise these log entries", "Which warnings appear most often?", "What failures occurred today?"
3. Confirm each finding against the log before acting on it. AI is an assistant, not the decision-maker.
