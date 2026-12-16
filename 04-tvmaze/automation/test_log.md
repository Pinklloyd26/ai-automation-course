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
| Power Automate flow triggered | ⬜ Not tested | No flow set up yet. Set up: point `output_folder` at the flow's watched folder |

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
