# Support and handover

DG_08: "If you left the organisation tomorrow, could another team member support this automation without
your help?" This is the runbook for that person.

## Ownership

| Role | Who |
|---|---|
| Owner and developer | Nick Lloyd, IT Solutions Architect & AI Adoption Lead |
| Support (demo) | Owner |
| Support (beyond demo) | To be agreed through CAB |
| Data source | Transport for London (public API; no support agreement) |

## What it does, in one paragraph

Every 15 minutes, `commute_monitor.py` asks TfL for the status of the lines, buses, operators and roads around
Bighams HQ, plus the next arrivals at nearby stations and stops. It applies the rules in `config.json`, writes a
plain-English report, adds the results to six history CSV files, and logs what it did. A local web dashboard reads
the history: `python dashboard/dashboard_server.py` opens it in the browser (Ctrl+C in its window stops it).

## Run it

From the repo folder, in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
cd 05-commute-tracker
python commute_monitor.py                 # one run
python commute_monitor.py --every 15      # every 15 minutes until Ctrl+C
python commute_monitor.py --config other.json
python tests/run_all.py                   # check it still works after any change (no TfL calls)
python demo_history.py load              # add the saved demo history (demo_history/, in git) to the live history
```

The demo history (D-49) is a saved copy of real runs, for a demo on a new machine or after the history was
cleared. `load` adds only missing runs and never removes one; `save` replaces the saved copy with the live
history (then commit it). If a history file is open in Excel, `load` stops and changes nothing.

Leave about a minute between runs you start by hand: TfL limits back-to-back calls without a key.

### Run it with Windows Task Scheduler (the workplace option)

1. Task Scheduler → Create Task. Name it "Commute Monitor". Choose "Run only when user is logged on".
2. Trigger: Daily, repeat every 15 minutes for 1 day.
3. Action: Program `C:\Users\<you>\ai-automation-course\.venv\Scripts\python.exe`;
   Arguments `commute_monitor.py`; Start in `C:\Users\<you>\ai-automation-course\05-commute-tracker`.
4. Settings: "Do not start a new instance" if one is still running.
5. Check "Last Run Result": `0x0` ok, `0x2` partial, `0x1` failed.

To remove it, delete the task.

## Did it run? (daily check)

1. **Dashboard → Data health:** runs in the last hours, any failed or partial runs.
2. **Log tail:** `Get-Content automation.log -Tail 20`. Look for the last `Run completed` line: `ok`, `partial` or `failed`.
3. **Report:** `output/commute_report.txt`. The time at the top should be within 15 minutes.

## Common errors

| Message (screen and log) | Cause | Fix |
|---|---|---|
| `config file not found` | Wrong folder, or file renamed | Run from `05-commute-tracker`, or use `--config` |
| `config.json isn't valid JSON (line N, column N)` | Typing error in the file | Fix that line (missing comma or quote), or restore the backup |
| `config.json is missing these settings: ...` | Setting deleted | Add it back (see the configuration guide) |
| `... must be ... (it's ...)` | Value out of range | Use a value in the range shown |
| `TfL didn't return rail line "..."` (WARNING) | Line ID misspelt or withdrawn | Check the ID against TfL (configuration guide, "Finding TfL IDs") |
| `<stop name> skipped: TfL doesn't recognise /StopPoint/<id>/Arrivals (404)` (WARNING) | Stop ID wrong or stop removed | Find the current stop ID |
| `TfL busy (429)` (WARNING) | Rate limit | Usually clears by itself. If frequent, register a free TfL key (improvement plan) |
| `Couldn't reach TfL` | No network, or TfL down | Check the internet; check TfL's status. Next run retries automatically |
| `... is open in another program (Excel?)` | A history CSV is open in Excel | Close it. The dashboard reading it is fine; Excel locks it. Nothing was changed, so just run again |
| `... has different columns from the ones this script writes` | A history file from another version, or edited by hand | Move it out of `output/history`; a new one starts next run |
| `couldn't create or write to the output_folder ...` | Bad `output_folder`, or no permission | Fix the path in config |
| `Something unexpected went wrong. Details are in automation.log` | A bug | Read the traceback in the log; raise it with the owner |

## Change a setting

Follow "Changing a setting safely" in [05_configuration_guide.md](05_configuration_guide.md). Changes to
config are tracked in git. Commit them with a message saying why.

## Known issues and limitations

The same list as the README's "Known limitations", which is the one to keep up to date:
- National Rail is operator status only
- Road status covers the whole road
- No TfL key
- Gaps when the PC is off
- The dashboard runs on this PC only (127.0.0.1); others can't open it
- Distances are from the postcode centre
- Many runs close together hit TfL's rate limit. Runs are then partial; a run never makes more than 20 calls (D-37)
- A config path typed in full appears in the log as typed, which can include the Windows user name (B9)

## Handover checklist

- [ ] The new supporter has read the README and this guide
- [ ] They've done one manual run and found it in the log, `runs.csv` and the dashboard
- [ ] They've made and reversed one config change
- [ ] They know where the decision log is, and why the main choices were made
- [ ] They have access to the repo and the PC (or a new host; see the improvement plan)
