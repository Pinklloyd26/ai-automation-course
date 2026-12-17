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

| When | Level | Example message |
|---|---|---|
| **Script started** | INFO | `Script started (run 20261217-081500, AM peak)` |
| Config loaded | INFO | `Configuration loaded from config.json` |
| **Selection (the brief's "league selected")** | INFO | `Watching 6 rail lines, 7 bus routes, 2 operators, 2 roads, 6 stations, 4 bus stops near NW10 7AW` |
| **Number processed**, per feed | INFO | `Rail lines: 6 checked, 1 disrupted (Central: Minor Delays)` |
| | INFO | `Road works: 82 across London, 7 within 5 km, 0 closing a road` |
| | INFO | `Arrivals: 58 kept from 10 stations and stops` |
| Something skipped | WARNING | `TfL didn't return line "notaline". Check rail_lines in config.json` |
| | WARNING | `Bus stop 490NOTASTOP: TfL says it doesn't exist (404). Skipped` |
| | WARNING | `TfL busy (429) on Arrivals for 940GZZLUHSN; retrying in 2 s` |
| **Output files created** | INFO | `History updated: 5 files, 81 rows added, 0 old rows removed` |
| | INFO | `Report written to output/commute_report.txt` |
| **Errors encountered** | ERROR | `Couldn't reach TfL (no connection). Check the network` |
| | ERROR | `line_status.csv is open in another program. Close it and run again` |
| Finished | INFO | `Script completed: ok, 16 calls, 0 failed, 4.2 s` |
| | WARNING | `Script completed: partial, 16 calls, 1 failed, 2 warnings, 5.0 s` |

Unexpected errors (bugs) are logged with `logging.exception`, which records the full traceback **in the log**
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
| Data freshness | Dashboard "Now" page | Latest run more than 30 minutes old | Shown on the page: "Last updated" |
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
