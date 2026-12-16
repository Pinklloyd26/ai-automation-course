# Test log: TVmaze automation

Module 7 exercise: test the automation against a checklist, with evidence.

## Run 1: current configuration

| | |
|---|---|
| **Date** | 2026-12-16 11:02 |
| **Script** | `tvmaze_automation.py` |
| **Config** | `config.json`: search_term `comedy`, match_on `genre`, minimum_rating `8`, include_unrated `false`, pages_to_scan `3` |
| **Result** | Exit code 0. Log ends `Script completed successfully` |

### Checklist

| Check | Result | Evidence |
|---|---|---|
| Configuration file exists | ✅ Pass | `config.json` present. Log: `Configuration loaded from config.json` |
| API returned data | ✅ Pass | Log: `Shows returned: 727` |
| Results match the search term | ✅ Pass | All 52 rows in `results.txt` list Comedy among their genres (0 rows without it) |
| Results meet the rating threshold | ✅ Pass | 0 rows below 8. Lowest rating in the file is 8.0 |
| Correct shows returned (nothing missed) | ✅ Pass | Independent count straight from TVmaze, not using the script: 52 rated comedies at 8 or above, the same as the script. Correctly excluded: 74 comedies rated 7.5–7.9 and 7 unrated comedies |
| Output file is created | ✅ Pass | `output/results.txt` written during this run (timestamp checked). Log: `Results written to ...results.txt` |
| Power Automate flow triggered | ⬜ Not tested | No flow at the time of Run 1. See Run 2 |

## Run 2: Power Automate integration

Design change: no OneDrive on this PC, so a folder-watching flow wasn't possible. Instead, the script POSTs its results straight to a flow with an HTTP trigger (see `power_automate.md`).

### Tested before the real flow existed (fake local flow and bad URLs)

| Scenario | Expected | Actual | Result |
|---|---|---|---|
| `send_to_flow` true, no `.env` | Clear message, file still saved, exit 1 | `send_to_flow is true but no flow URL was found...` | ✅ Pass |
| `.env` still holds the example value | Clear message | `.env still has the example value` | ✅ Pass |
| `--no-flow`, or the sci-fi config (`send_to_flow` false) | Runs as before, nothing sent | Exit 0, log `send_to_flow is off` | ✅ Pass |
| Fake flow accepts (202) | Payload matches the flow's schema | All 7 fields received, ratings numeric, `Content-Type: application/json` | ✅ Pass |
| Fake flow rejects (400, "flow turned off") | Reason shown, no secret | `Power Automate rejected the results: HTTP 400. ...WorkflowNotEnabled...` | ✅ Pass |
| Unreachable flow URL holding a fake secret | Clean error, secret never logged | `Couldn't reach Power Automate`. Secret not in message or `automation.log` | ✅ Pass |

### Real flow (2026-12-16, 13:59 and 14:04)

| Check | Result | Evidence |
|---|---|---|
| Script reports the flow accepted the results | ✅ Pass | Terminal `Sent: to Power Automate (HTTP 202)`. Log `Results sent to Power Automate (HTTP 202)`. Log checked: the URL (`sig=`) isn't in it |
| Flow run succeeded | ✅ Pass | Email delivered for both runs (run history not checked separately) |
| Email received | ✅ Pass | `TVmaze: 52 comedy shows rated 8+` arrived in the owner's inbox |
| Email contains the expected results | ✅ Pass | 52 rows, same order and top shows as `output/results.txt` (Rick and Morty, The IT Crowd, Fargo...) |
| Styled email (second version, `report_html`) | ✅ Pass | Header, numbered rows, ratings, genres, year, channel and TVmaze links shown correctly in Outlook (dark mode) |
| Changing config changes the email, no code change | ⬜ Not tested | e.g. `--minimum-rating 8.5`: expect fewer rows |
| Flow turned off: script reports it | ⬜ Not tested | Turn the flow off, run, expect an HTTP 4xx error and exit 1; then turn it back on |

### Issues found in Run 2

| # | Issue found | Impact | How it was resolved |
|---|---|---|---|
| 6 | No OneDrive on this PC, so a cloud flow can't watch the output folder | The course's folder-trigger design isn't possible | Switched to an HTTP trigger: the script POSTs its results to the flow |
| 7 | "Any user in my tenant" trigger needs a Microsoft sign-in token on every call | A simple script can't call the flow | Trigger set to "Anyone". The URL's signed key protects it, so the URL is kept in git-ignored `.env` and never logged |
| 8 | The flow schema generated `minimum_rating` as integer | Thresholds like 8.5 would fail the schema | Changed to number in the flow |
| 9 | Two different shows called "Shameless" (US 2011, UK 2004) looked like a duplicate | Readers can't tell rows apart | Email now shows year and channel for every show |
| 10 | The plain table from "Create HTML table" had no styling options | Hard-to-read email | Python builds the styled HTML (`report_html`). The flow just sends it, and the table step was removed |
| 11 | The flow URL was pasted into an AI chat during setup | Anyone with the URL could trigger the flow | **Open:** regenerate the URL in the flow and update `.env` |

## Issues found during build and testing

| # | Issue found | Impact | How it was resolved |
|---|---|---|---|
| 1 | TVmaze search matches show **titles**, not genres: searching "comedy" returns shows called "...Comedy..." | Results don't match what the user asked for | Added the `match_on` setting. `genre` reads TVmaze's show index and checks each show's genres |
| 2 | Many shows have **no rating** (`null`). The course's sample code `show["rating"]["average"] >= minimum_rating` crashes on these | Script crashes partway through | Unrated shows are handled explicitly, controlled by the `include_unrated` setting |
| 3 | TVmaze's genre is named `Science-Fiction`. The course's example `sci-fi` matches nothing in genre mode | Empty results, which look like "no sci-fi shows exist" | Documented. `config.scifi.json` uses the correct name. Also, an empty result now logs a WARNING |
| 4 | Genre mode only checks the first `pages_to_scan` pages (≈240 shows each) of TVmaze's index | Matching shows beyond those pages aren't found | Known limitation. Raise `pages_to_scan` for wider coverage (more API calls, slower) |
| 5 | The first independent check miscounted (3 instead of 727) because PowerShell treated each page as one item | Wrong evidence: the test method was faulty, not the script | Fixed the check and re-ran it. Lesson: verify the test itself, not just the result |

## Failure scenarios already confirmed (from the logging work)

| Scenario | Expected | Actual | Result |
|---|---|---|---|
| Config file missing | Clear message, error logged, exit code 1 | `Stopped: Config file not found` + ERROR line in log | ✅ Pass |
| Invalid output location (`Z:\results.txt`) | Clear message, error logged | `Couldn't write the results file Z:\results.txt` + ERROR line | ✅ Pass |
| API unreachable (bad `api_root`) | Clear message, error logged | `Couldn't reach TVmaze` + ERROR line | ✅ Pass |
| Rating so high nothing matches (9.5) | Runs, empty results file, warning | `Shows matched: 0` + WARNING line | ✅ Pass |

## Still to test (Module 7 "break it" challenge)

- `minimum_rating` set to 20 or -1. No range check yet: expected to run and quietly return nothing or everything
- Blank `search_term`
- Nonsense `search_term` (`xyz123`)
- A required setting deleted from `config.json`
- Real network disconnection (only simulated so far, with a bad address)
