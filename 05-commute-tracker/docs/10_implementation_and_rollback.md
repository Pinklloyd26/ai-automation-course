# Implementation and rollback plan

## Phases

| # | Phase | What | Done when | Course part |
|---|---|---|---|---|
| 0 | Design approval | This document set reviewed | Change request approved (or the course leader agrees the design) | Part 1 |
| 1 | Starting script | AI-generated script for one endpoint; reviewed | Review questions answered (06_ai_development_plan.md) | Part 2 |
| 2 | Process data | All six feeds; fields from the data dictionary | TC-01 and TC-25 pass | Part 3 |
| 3 | Business rules | Rules 1–5 | TC-03 to TC-11 pass | Part 4 |
| 4 | Configuration | `config.json`, validation, command-line options | TC-12, TC-14 to TC-22 pass | Part 5 |
| 5 | Logging | As in the logging plan | Log checks pass (TC-01, TC-14, TC-28) | Part 7 |
| 6 | Full testing | Every test case; `test_results.txt` | Exit criteria in the test plan met | Part 6 |
| 7 | Demo day run | `--every 15` (or Task Scheduler) through the day | At least 6 hours of runs in `runs.csv` | — |
| 8 | Dashboard | Local web dashboard and live map as specified (D-38, D-39) | TC-30, TC-38, TC-39 pass | Extra |
| 9 | Documentation and handover | README; evidence folder; traceability filled in | Every row in the traceability matrix has evidence | Part 8 |

**Progress (2026-12-17):** phases 0–6, 8 and 9 done (see `test_results.txt` and the traceability matrix).
To do: phase 7 (demo-day run).

Logging (Part 7) is built before full testing (Part 6) on purpose. The tests check the log, so it has to
exist first. The workshop's order is kept for the documents.

## Demo-day schedule

| Time | Action |
|---|---|
| Morning | Final TC-01. Start `python commute_monitor.py --every 15` in a terminal that stays open |
| Through the day | Check the log tail and `runs.csv` at midday and mid-afternoon |
| After the PM peak | Stop with Ctrl+C. Capture dashboard screenshots for `evidence/` |

**Why a loop, not Task Scheduler, for the demo:** one command, visible in a terminal, nothing to undo
afterwards. Task Scheduler is the workplace approach. Its setup is documented in the support guide and
listed in the improvement plan.

## Pre-implementation checklist

- [ ] Design documents reviewed
- [ ] `requirements.txt` includes `requests` and `tzdata`
- [ ] PC power settings won't sleep during the demo day
- [ ] `output/` is git-ignored (it is: repo `.gitignore`)
- [ ] No secrets needed (none: no TfL key)

## Rollback (backout) plan

Nothing outside the project folder is changed, so backing out is simple:

| Step | Action | Time |
|---|---|---|
| 1 | Stop the run: Ctrl+C in its terminal (or disable the Task Scheduler task if one was created) | 1 min |
| 2 | Delete `05-commute-tracker/output/` (history and report) | 1 min |
| 3 | Optionally delete `automation.log` | 1 min |
| 4 | To remove the project entirely, revert its commits in git | 2 min |

**Backout triggers:**
- It produces wrong information that can't be fixed quickly.
- TfL asks for usage to stop.
- It causes any problem on the PC or network.

**Verification after backout:**
- No `commute_monitor` process is running.
- No scheduled task exists.
- `output/` is gone.

## Communications

| Who | What | When |
|---|---|---|
| Course leader | Design documents; then the demo and the evidence | Before the build; at the workshop |
| CAB / IT | This change request, if it's taken beyond the demo | Before any wider use |
| HQ staff | Nothing during the demo | Only after an approved roll-out |
