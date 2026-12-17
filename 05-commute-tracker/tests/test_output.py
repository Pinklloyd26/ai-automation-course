"""
Output and logging tests (workshop Part 7): the report, the six history files, retention,
a locked file, failed runs and what goes into automation.log.

No TfL calls: a fake TfL stands in for requests.get and answers with small, made-up replies in
TfL's format. Everything is written to a temporary folder, so the real config.json, output
folder and automation.log are never touched.
Run from the 05-commute-tracker folder:
    python tests/test_output.py

Test IDs match docs/07_test_plan.md. Exit code 0 means every check passed.
"""
import contextlib
import copy
import csv
import ctypes
import io
import json
import logging
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
import commute_monitor as cm  # noqa: E402

REAL_CONFIG = PROJECT / "config.json"
original_text = REAL_CONFIG.read_text(encoding="utf-8")
REAL_LOG = PROJECT / "automation.log"
real_log_before = REAL_LOG.read_bytes() if REAL_LOG.exists() else None
work = Path(tempfile.mkdtemp(prefix="commute_output_tests_"))
cm.LOG_FILE = work / "automation.log"
cm.time.sleep = lambda seconds: None       # no real waiting when the fake TfL says "busy"
results = []


def check(test_id, description, passed):
    results.append(bool(passed))
    print(f"{'PASS' if passed else 'FAIL'}  {test_id}  {description}")


# ----- A fake TfL ---------------------------------------------------------------------------
def utc(minutes_from_now):
    moment = datetime.now(timezone.utc) + timedelta(minutes=minutes_from_now)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def line(mode, line_id, name, status="Good Service", reason="", is_now=True):
    periods = [] if status == "Good Service" else [{"isNow": is_now}]
    return {"modeName": mode, "id": line_id, "name": name,
            "lineStatuses": [{"statusSeverity": 10 if status == "Good Service" else 9,
                              "statusSeverityDescription": status, "reason": reason, "validityPeriods": periods}]}


scenario = {"name": "normal", "busy_left": 0}


def fake_reply(path, config):
    """What the fake TfL says for each address. 'normal' has one disrupted line and one closure nearby."""
    all_good = scenario["name"] == "all good"
    if path.startswith("/Line/Mode/national-rail"):
        return [line("national-rail", op, op.replace("-", " ").title()) for op in config["rail_operators"]]
    if path.startswith("/Line/") and path.split("/")[2].startswith("bakerloo"):
        return [line("tube", "central", "Central", "Minor Delays", reason="Central line: minor delays – signal failure")
                if line_id == "central" and not all_good else line("tube", line_id, line_id.title())
                for line_id in config["rail_lines"]]
    if path.startswith("/Line/"):
        return [line("bus", route, route) for route in config["bus_routes"]]
    if path.startswith("/Road/all/Disruption"):
        if all_good:
            return [{"id": "TIMS-FAR", "point": "[-0.10,51.50]", "location": "[A1] FAR AWAY", "category": "Works",
                     "subCategory": "Utility", "severity": "Minimal", "hasClosures": False,
                     "startDateTime": utc(-600), "endDateTime": utc(600), "lastModifiedTime": utc(-60)}]
        return [{"id": "TIMS-NEAR", "point": "[-0.27,51.54]", "location": "[A4000] HIGH STREET (W3) (Ealing)",
                 "category": "Works", "subCategory": "Utility", "severity": "Moderate", "hasClosures": True,
                 "startDateTime": utc(-600), "endDateTime": utc(600), "lastModifiedTime": utc(-60)},
                {"id": "TIMS-FAR", "point": "[-0.10,51.50]", "location": "[A1] FAR AWAY", "category": "Works",
                 "subCategory": "Utility", "severity": "Minimal", "hasClosures": False,
                 "startDateTime": utc(-600), "endDateTime": "", "lastModifiedTime": utc(-60)}]
    if path.startswith("/Road/"):
        road = path.split("/")[2]
        return [{"id": road, "displayName": road.upper(), "statusSeverity": "Good",
                 "statusSeverityDescription": "No Exceptional Delays"}]
    if path.startswith("/Crowding/"):      # D-46: Park Royal answers "no data", as some real stations do
        if path.split("/")[2] == "940GZZLUPKR":
            return {"dataAvailable": False, "percentageOfBaseline": 0, "timeUtc": None, "timeLocal": None}
        return {"dataAvailable": True, "percentageOfBaseline": 0.14396887, "timeUtc": utc(-1), "timeLocal": ""}
    if path.startswith("/StopPoint/"):
        return [{"modeName": "bus", "lineName": "187", "platformName": "", "towards": "Harlesden",
                 "destinationName": "Central Middlesex Hospital", "timeToStation": seconds,
                 "expectedArrival": utc(seconds / 60)} for seconds in (120, 600)]
    raise AssertionError(f"Fake TfL wasn't expecting {path}")


class FakeResponse:
    def __init__(self, status_code, data=None):
        self.status_code, self.data = status_code, data

    def json(self):
        if self.data == "not json":
            raise ValueError("Expecting value")      # what requests raises for a non-JSON reply
        return self.data


requested = []     # every address asked for, with its headers, for the privacy check (NC-01)


def fake_get(url, headers=None, timeout=None):
    requested.append(f"{url} {headers}")
    if scenario["name"] == "offline":
        raise requests.exceptions.ConnectionError("no network")
    if scenario["busy_left"] > 0:
        scenario["busy_left"] -= 1
        return FakeResponse(429)
    path = url.replace(config["api_root"], "")
    name = scenario["name"]
    if name == "bus routes down" and path.startswith("/Line/187"):
        return FakeResponse(500)
    if name == "garbled disruptions" and path.startswith("/Road/all/Disruption"):
        return FakeResponse(200, "not json")
    if name == "slow once" and path.startswith("/Road/all/Disruption") and not scenario.get("was_slow"):
        scenario["was_slow"] = True
        raise requests.exceptions.ReadTimeout("slow")
    data = fake_reply(path, config)
    if name == "broken data":          # TC-26: TfL changes its format and drops fields
        if path.startswith("/Line/bakerloo") and data:
            data[0].pop("lineStatuses")
            data[0].pop("id")
        if path.startswith("/Road/all/Disruption"):
            data[0].pop("point")
    return FakeResponse(200, data)


cm.requests.get = fake_get


# ----- Helpers ------------------------------------------------------------------------------
config = json.loads(original_text)
config.update(output_folder=str(work / "output"), history_folder=str(work / "output" / "history"))
config_path = work / "config.json"
config_path.write_text(json.dumps(config), encoding="utf-8")
history = work / "output" / "history"
report_path = work / "output" / config["report_file"]


def run(name="normal", busy=0, arguments=None):
    """One run through main(). Returns (exit code, what was printed, the new part of the log)."""
    scenario.update(name=name, busy_left=busy)
    log_before = cm.LOG_FILE.read_text(encoding="utf-8") if cm.LOG_FILE.exists() else ""
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        code = cm.main(arguments or ["--config", str(config_path)])
    logging.getLogger().handlers[0].flush()
    return code, printed.getvalue(), cm.LOG_FILE.read_text(encoding="utf-8")[len(log_before):]


def rows(file_name):
    with open(history / file_name, newline="", encoding=cm.CSV_ENCODING) as file:
        return list(csv.DictReader(file))


def raw(file_name):
    return (history / file_name).read_text(encoding=cm.CSV_ENCODING)


def snapshot():
    return {path.name: path.read_bytes() for path in history.glob("*.csv")}


# ----- TC-01 (offline version): one normal run ----------------------------------------------
code, out, log = run()
check("TC-01", "Normal run: exit 0", code == 0)
check("TC-01", "Report written, starting with the COMMUTE TO header",
      report_path.exists() and report_path.read_text(encoding="utf-8").startswith("COMMUTE TO BIGHAMS HQ"))
check("TC-01", "All 6 history files created, each with its header from the data dictionary",
      all((history / name).exists() and raw(name).splitlines()[0] == ",".join(columns)
          for name, columns in cm.HISTORY_COLUMNS.items()))
runs = rows("runs.csv")
check("TC-01", "runs.csv: 1 row, status ok, 19 calls (16 + 3 busyness, D-46), 0 failed",
      len(runs) == 1 and runs[0]["status"] == "ok" and runs[0]["calls_made"] == "19" and runs[0]["calls_failed"] == "0")
check("TC-01", "runs.csv counts: 1 line disrupted, 1 road work nearby, 1 closing a road",
      runs[0]["lines_disrupted"] == "1" and runs[0]["road_works_nearby"] == "1" and runs[0]["road_closures_nearby"] == "1")
check("TC-01", "line_status.csv: one row per line, route and operator (6 + 7 + 2 = 15)", len(rows("line_status.csv")) == 15)
check("TC-01", "road_disruptions.csv: only the nearby work (TIMS-NEAR), not the far one",
      [row["disruption_id"] for row in rows("road_disruptions.csv")] == ["TIMS-NEAR"])
check("TC-01", "Every row in every file carries this run's run_id",
      all(row["run_id"] == runs[0]["run_id"] for name in cm.HISTORY_COLUMNS for row in rows(name)))
order = ["Script started", "Configuration loaded from config.json", "Watching 6 rail lines",
         "Run started (run", "Rail lines: 6 checked, 1 disrupted (Central: Minor Delays)",
         "Bus routes: 7 checked, 0 disrupted", "Road works: 2 across London, 1 within 5 km, 1 closing a road",
         "Arrivals: ", "Station busyness: ", "History updated: 6 files", f"Report written to {report_path.as_posix()}",
         "Run completed: ok, 19 calls, 0 failed", "Script completed (exit code 0)"]
positions = [log.find(text) for text in order]
check("TC-01", "Log shows start -> config -> selection -> counts per feed -> files -> finished, in order",
      -1 not in positions and positions == sorted(positions))
check("TC-01", "Log lines use the course format (date time - LEVEL - message)",
      all(len(entry) > 22 and entry[4] == "-" and entry[19:22] == " - " for entry in log.splitlines()))

# ----- TC-40: station busyness (D-46) -------------------------------------------------------
busy = {row["stop_id"]: row for row in rows("crowding.csv")}
check("TC-40", "crowding.csv: one row per station in crowding_stations (3), in this run",
      list(busy) == config["crowding_stations"] and all(row["run_id"] == runs[0]["run_id"] for row in busy.values()))
check("TC-40", "TfL's 0.14396887 saved as 14.4 (a percentage), with the station's name and a local time",
      busy["940GZZLUHSN"]["percent_of_baseline"] == "14.4" and busy["940GZZLUHSN"]["data_available"] == "true"
      and busy["940GZZLUHSN"]["stop_name"] == "Harlesden (Underground)" and len(busy["940GZZLUHSN"]["measured_local"]) == 19)
check("TC-40", "A station with no data is kept, marked false, with blanks (not 0%)",
      busy["940GZZLUPKR"]["data_available"] == "false" and busy["940GZZLUPKR"]["percent_of_baseline"] == ""
      and busy["940GZZLUPKR"]["measured_local"] == "")
report_text = report_path.read_text(encoding="utf-8")
check("TC-40", "Report lists busyness: 14.4% for Harlesden, 'no live data' for Park Royal; logged at INFO",
      "STATION BUSYNESS" in report_text and "Harlesden (Underground): 14.4%" in report_text
      and "Park Royal: no live data from TfL" in report_text and "INFO - Station busyness: Harlesden (Underground) 14.4%" in log)

# ----- NC-03: CSV format --------------------------------------------------------------------
check("NC-03", "Files start with the UTF-8 marker (utf-8-sig, D-32)", (history / "runs.csv").read_bytes()[:3] == b"\xef\xbb\xbf")
central = next(row for row in rows("line_status.csv") if row["line_id"] == "central")
check("NC-03", "true/false columns are 'true' / 'false'",
      central["disrupted"] == "true" and central["severe"] == "false" and central["planned"] == "false")
check("NC-03", "Non-English characters survive (the – in Central's reason)", "–" in central["reason"])
check("NC-03", "Times are ISO local (2026-12-17T08:15:00 style), UTC ends in Z",
      len(runs[0]["started_local"]) == 19 and runs[0]["started_local"][10] == "T" and runs[0]["started_utc"].endswith("Z"))
check("NC-03", "Working fields (statuses, seconds_away) are not written", "seconds_away" not in raw("arrivals.csv")
      and "statuses" not in raw("line_status.csv").splitlines()[0].replace("all_statuses", "").replace("planned_statuses", ""))

# ----- TC-02: a second run adds to history --------------------------------------------------
before = {name: len(rows(name)) for name in cm.HISTORY_COLUMNS}
code, out, log = run()
check("TC-02", "Second run: runs.csv has 2 rows", len(rows("runs.csv")) == 2)
check("TC-02", "Every file gained the second run's rows",
      all(len(rows(name)) == before[name] * 2 for name in cm.HISTORY_COLUMNS))
check("TC-02", "Header appears once in each file",
      all(raw(name).count(cm.HISTORY_COLUMNS[name][1]) == 1 for name in ("runs.csv", "road_status.csv")))
check("TC-02", "No .tmp files left behind", not list(history.glob("*.tmp")) and not list((work / "output").glob("*.tmp")))

# ----- TC-11: retention ---------------------------------------------------------------------
def old_run_id(days):
    return (datetime.now() - timedelta(days=days)).strftime("%Y%m%d-%H%M%S")


with open(history / "road_status.csv", "a", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow([old_run_id(91), "a40", "A40", "Good", "91 days old"])
    writer.writerow([old_run_id(89), "a40", "A40", "Good", "89 days old"])
code, out, log = run()
descriptions = [row["status_description"] for row in rows("road_status.csv")]
check("TC-11", "Row 91 days old removed", "91 days old" not in descriptions)
check("TC-11", "Row 89 days old kept", "89 days old" in descriptions)
check("TC-11", "Log reports 1 old row removed", "1 old rows removed" in log)

# ----- TC-28: a history file open in Excel --------------------------------------------------
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.restype = ctypes.c_void_p
kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                 ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]


def open_like_excel(path):
    """Open the file the way Excel does: others may read it, but not write to it."""
    GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING = 0x80000000, 0x1, 3
    return kernel32.CreateFileW(str(path), GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)


files_before = snapshot()
handle = open_like_excel(history / "line_status.csv")
try:
    code, out, log = run()
finally:
    kernel32.CloseHandle(ctypes.c_void_p(handle))
check("TC-28", "line_status.csv locked: exit 1", code == 1)
check("TC-28", "Plain message naming the file",
      "line_status.csv is open in another program (Excel?). Close it and run again" in out and "Traceback" not in out)
check("TC-28", "ERROR in the log", "ERROR - line_status.csv is open in another program" in log)
check("TC-28", "Every history file unchanged (not just the locked one)", snapshot() == files_before)
check("TC-28", "Run recorded as failed in the log", "ERROR - Run completed: failed" in log)

# ----- A history file with the wrong columns ------------------------------------------------
(history / "road_status.csv").write_text("run_id,something_else\n1,2\n", encoding="utf-8")
files_before = snapshot()
code, out, log = run()
check("--", "Wrong columns in road_status.csv: exit 1, plain message, no files changed",
      code == 1 and "road_status.csv has different columns" in out and snapshot() == files_before)
(history / "road_status.csv").unlink()     # a fresh one is started next run

# ----- TC-29: nothing to report -------------------------------------------------------------
code, out, log = run("all good")
report = report_path.read_text(encoding="utf-8")
check("TC-29", "All good: exit 0", code == 0)
check("TC-29", "Report says good service on every watched line",
      "Good service on every watched line, route and operator" in report)
check("TC-29", "Report says no road works within 5 km", "no road works within 5 km of HQ" in report)

# ----- TC-24: TfL busy (429), then fine -----------------------------------------------------
code, out, log = run(busy=1)
check("TC-24", "One 429 then 200: run still ok (exit 0)", code == 0)
check("TC-24", "Retry logged as a WARNING", "WARNING - TfL busy (429) on /Line/" in log)
check("TC-24", "runs.csv counts the retry as a call (20)", rows("runs.csv")[-1]["calls_made"] == "20")
code, out, log = run(busy=2)
check("TC-24", "429 twice on the first feed (its retry is the run's only one, D-46): that feed fails, run is partial (exit 2)", code == 2)
check("TC-24", "runs.csv records 'partial' and 1 failed call",
      rows("runs.csv")[-1]["status"] == "partial" and rows("runs.csv")[-1]["calls_failed"] == "1")

# ----- TC-37: TfL busy for a long time: retries can't push a run past 20 calls (B8, D-37) ---
check("TC-37", "Standard config plans 19 calls (16 + 3 busyness, D-46)", cm.planned_calls(config) == 19)
code, out, log = run(busy=100)
last = rows("runs.csv")[-1]
check("TC-37", "TfL busy on every call: no more than 20 calls made (19 planned + 1 retry)",
      last["calls_made"] == "20")
check("TC-37", "...run recorded as failed (nothing answered), no traceback",
      code == 1 and last["status"] == "failed" and "Traceback" not in out)
check("TC-37", "...log says once (not for every call) that the retries are used up",
      log.count("this run's retries are used up") == 1)
code, out, log = run(busy=6)
last = rows("runs.csv")[-1]
check("TC-37", "Busy for the first 6 calls: the 1 retry used, then the budget stops retries; under 21 calls",
      int(last["calls_made"]) <= 20 and last["status"] == "partial")

# ----- TC-23: no network --------------------------------------------------------------------
code, out, log = run("offline")
check("TC-23", "No network: exit 1, no traceback", code == 1 and "Traceback" not in out)
check("TC-23", "ERROR in log: couldn't reach TfL", "ERROR - Rail lines failed: Couldn't reach TfL" in log)
check("TC-23", "Failed run still recorded in runs.csv (for monitoring)", rows("runs.csv")[-1]["status"] == "failed")
check("TC-23", "Report replaced with a NO DATA notice, not left looking current",
      "NO DATA: nothing could be fetched from TfL" in report_path.read_text(encoding="utf-8"))

# ----- Gaps found in the Part 6 AI test-design review (docs/07_test_plan.md, TC-26 and TC-32 to TC-36) -----
lines_before = len(rows("line_status.csv"))
code, out, log = run("broken data")
check("TC-26", "TfL drops fields: no crash, run partial (exit 2)", code == 2 and "Traceback" not in out)
check("TC-26", "Skipped records counted in a WARNING", "WARNING - 1 road disruptions skipped because TfL's data was incomplete" in log)
check("TC-26", "A line with no lineStatuses is skipped with a WARNING, not shown as Good Service (B7)",
      "WARNING - 1 rail lines skipped because TfL's data was incomplete" in log
      and 'WARNING - TfL didn\'t return rail line "bakerloo"' in log)
# Counted as rows added: test runs fall in the same second, so they can share a run_id.
check("TC-26", "Other records still saved (14 of 15 lines)", len(rows("line_status.csv")) - lines_before == 14)

code, out, log = run("bus routes down")
check("TC-32", "TfL error 500 on bus routes: run partial (exit 2), other feeds saved",
      code == 2 and "ERROR - Bus routes failed: TfL replied with an error (500)" in log
      and rows("runs.csv")[-1]["calls_failed"] == "1" and rows("runs.csv")[-1]["status"] == "partial")

code, out, log = run("garbled disruptions")
check("TC-33", "Reply that isn't JSON: that feed fails with a plain message, run partial (exit 2)",
      code == 2 and "wasn't valid JSON" in log and "Traceback" not in out)

scenario["was_slow"] = False
code, out, log = run("slow once")
check("TC-34", "Timeout then success: retried, run ok (exit 0), WARNING logged",
      code == 0 and "WARNING - TfL was slow (/Road/all/Disruption); trying again" in log)

(history / "road_status.csv").write_text("", encoding="utf-8")
code, out, log = run()
check("TC-35", "Empty (0-byte) history file: started afresh with its header, run ok",
      code == 0 and raw("road_status.csv").startswith(",".join(cm.HISTORY_COLUMNS["road_status.csv"])))

code, out, log = run(arguments=["--config", str(config_path), "--every", "-1"])
check("TC-36", "--every -1: refused with a plain message, exit 1, no TfL calls",
      code == 1 and "--every must be at least 1 minute" in out and "Run started" not in log)

# ----- TC-14: config errors are logged too --------------------------------------------------
code, out, log = run(arguments=["--config", str(work / "missing.json")])
check("TC-14", "Missing config file: ERROR in the log", "ERROR - Stopped: config file not found" in log)

# ----- Unexpected error (a bug): one sentence on screen, full details in the log ------------
real_describe_run = cm.describe_run
cm.describe_run = lambda now, peaks: 1 / 0
try:
    code, out, log = run()
finally:
    cm.describe_run = real_describe_run
check("--", "Bug: exit 1, one plain sentence on screen, no traceback on screen",
      code == 1 and "Something unexpected went wrong. Details are in automation.log" in out and "Traceback" not in out)
check("--", "Bug: full traceback in the log (logging.exception)", "ERROR - Unexpected error" in log
      and "Traceback" in log and "ZeroDivisionError" in log)

# ----- NC-01: no postcode, names or emails sent or logged ------------------------------------
sent = " ".join(requested)
check("NC-01", f"None of the {len(requested)} requests carries the postcode, HQ location, name or company",
      requested and not any(text in sent for text in ("NW10", "7AW", "51.534", "-0.268", "Bigham", "Nick", "@")))
check("NC-01", "User-Agent is the generic one", all(cm.USER_AGENT in request for request in requested))

# ----- The real files were never touched ----------------------------------------------------
check("--", "Real config.json unchanged by these tests", REAL_CONFIG.read_text(encoding="utf-8") == original_text)
check("--", "Real automation.log not written by these tests",
      (REAL_LOG.read_bytes() if REAL_LOG.exists() else None) == real_log_before)

logging.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
