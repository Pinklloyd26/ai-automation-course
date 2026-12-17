"""
Demo history tests (D-49, TC-41): saving the history to demo_history/ and adding it back.

Nothing real is touched: the live history, the saved demo folder and the config are all in a
temporary folder. The real config.json, output/history and demo_history/ are checked unchanged.
Run from the 05-commute-tracker folder:
    python tests/test_demo_history.py

Exit code 0 means every check passed.
"""
import contextlib
import csv
import ctypes
import io
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
import commute_monitor as cm  # noqa: E402
import demo_history as dh  # noqa: E402

REAL_CONFIG = PROJECT / "config.json"


def snapshot(folder):
    """Every file's bytes in a folder, to prove something didn't change."""
    return {p.name: p.read_bytes() for p in sorted(folder.glob("*"))} if folder.exists() else {}


real_before = {"config": REAL_CONFIG.read_bytes(), "live": snapshot(PROJECT / "output" / "history"),
               "demo": snapshot(PROJECT / "demo_history")}

work = Path(tempfile.mkdtemp(prefix="commute_demo_tests_"))
live = work / "history"
dh.DEMO_FOLDER = work / "demo_history"          # never the real one
config = json.loads(REAL_CONFIG.read_text(encoding="utf-8"))
config.update(output_folder=str(work), history_folder=str(live))
config_path = work / "config.json"
config_path.write_text(json.dumps(config), encoding="utf-8")
results = []


def check(test_id, description, passed):
    results.append(bool(passed))
    print(f"{'PASS' if passed else 'FAIL'}  {test_id}  {description}")


def run(action):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = dh.main([action, "--config", str(config_path)])
    return code, out.getvalue()


def rows_for(run_id):
    """One run's rows in every history file (made up, in the monitor's columns)."""
    rows = {name: [] for name in cm.HISTORY_COLUMNS}
    for name, columns in cm.HISTORY_COLUMNS.items():
        count = 1 if name in ("runs.csv", "road_status.csv") else 2
        for n in range(count):
            row = {column: f"{column}-{n}" for column in columns}
            row["run_id"] = run_id
            rows[name].append(row)
    return rows


def history_of(*ids):
    rows = {name: [] for name in cm.HISTORY_COLUMNS}
    for run_id in ids:
        for name, more in rows_for(run_id).items():
            rows[name] += more
    return rows


def ids_in(folder, name="runs.csv"):
    with open(folder / name, newline="", encoding=cm.CSV_ENCODING) as file:
        return [row["run_id"] for row in csv.DictReader(file)]


A, B, C = "20261217-100000", "20261217-101500", "20261217-103000"
LATER = "20261217-110000"

# ----- Nothing saved yet -------------------------------------------------------------------
dh.write_all(live, history_of(LATER))
code, out = run("load")
check("TC-41", "Nothing saved: exit 1 with a plain message", code == 1 and "has no runs to load" in out
      and "Traceback" not in out)

# ----- save --------------------------------------------------------------------------------
dh.write_all(live, history_of(A, B, C))
code, out = run("save")
check("TC-41", "save: exit 0 and says how many runs", code == 0 and "3 runs" in out)
check("TC-41", "save: all six files copied, byte for byte",
      snapshot(dh.DEMO_FOLDER) == snapshot(live) and len(snapshot(live)) == 6)

# ----- load into a live history that overlaps one saved run --------------------------------
dh.write_all(live, history_of(C, LATER))
live_rows_before = dh.read_all(live)
code, out = run("load")
check("TC-41", "load: exit 0, adds only the 2 missing runs", code == 0 and "Added 2 saved runs" in out)
check("TC-41", "load: runs.csv in time order with no duplicates", ids_in(live) == [A, B, C, LATER])
after = dh.read_all(live)
check("TC-41", "load: all six files have the added runs' rows",
      all({r["run_id"] for r in after[name]} == {A, B, C, LATER} for name in cm.HISTORY_COLUMNS))
check("TC-41", "load: every live row still there, unchanged",
      all(all(row in after[name] for row in live_rows_before[name]) for name in cm.HISTORY_COLUMNS))
check("TC-41", "load: rows within a run keep their order",
      [r["stop_id"] for r in after["arrivals.csv"] if r["run_id"] == A] == ["stop_id-0", "stop_id-1"])
check("TC-41", "load: no .tmp files left", not list(live.glob("*.tmp")))
check("TC-41", "load: the monitor can still read every file (same columns)",
      all(cm.read_history(live / name, columns) for name, columns in cm.HISTORY_COLUMNS.items()))

# ----- load again --------------------------------------------------------------------------
before = snapshot(live)
code, out = run("load")
check("TC-41", "load twice: nothing added, files unchanged", code == 0 and "Nothing to add" in out
      and snapshot(live) == before)

# ----- a locked live file ------------------------------------------------------------------
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateFileW.restype = ctypes.c_void_p
kernel32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                 ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
dh.write_all(live, history_of(LATER))
before = snapshot(live)
handle = kernel32.CreateFileW(str(live / "arrivals.csv"), 0x80000000, 0x1, None, 3, 0, None)  # as Excel does
try:
    code, out = run("load")
finally:
    kernel32.CloseHandle(ctypes.c_void_p(handle))
check("TC-41", "Locked file: exit 1 with the Excel message", code == 1
      and "arrivals.csv is open in another program (Excel?)" in out and "Traceback" not in out)
check("TC-41", "Locked file: every live file unchanged", snapshot(live) == before)

# ----- a saved run older than retention_days -----------------------------------------------
message = dh.load(config, now=datetime(2027, 4, 1))        # after 90 days, A, B and C are too old
check("TC-41", "Older than retention_days: added, with a note the monitor will remove them",
      "Added 3 saved runs" in message and "3 of them are older than retention_days (90)" in message)

# ----- status ------------------------------------------------------------------------------
code, out = run("status")
check("TC-41", "status: describes both, exit 0", code == 0 and "Live history" in out and "Saved demo history" in out)

check("--", "Real config.json, output/history and demo_history/ unchanged by these tests",
      REAL_CONFIG.read_bytes() == real_before["config"]
      and snapshot(PROJECT / "demo_history") == real_before["demo"]
      and snapshot(PROJECT / "output" / "history").keys() == real_before["live"].keys())

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
