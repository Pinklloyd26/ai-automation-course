"""
Configuration tests (workshop Part 5): settings load, bad settings are refused with a clear
message, and command-line overrides work.

Uses copies of config.json in a temporary folder: the real config.json is never changed.
No TfL calls: every test stops at the settings check, before anything is fetched.
Run from the 05-commute-tracker folder:
    python tests/test_config.py

Test IDs match docs/07_test_plan.md. Exit code 0 means every check passed.
"""
import contextlib
import copy
import io
import json
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
import commute_monitor as cm  # noqa: E402

REAL_CONFIG = PROJECT / "config.json"
GOOD = json.loads(REAL_CONFIG.read_text(encoding="utf-8"))
original_text = REAL_CONFIG.read_text(encoding="utf-8")
work = Path(tempfile.mkdtemp(prefix="commute_config_tests_"))
cm.LOG_FILE = work / "automation.log"     # log to the temporary folder, never the real automation.log
results = []


def check(test_id, description, passed):
    results.append(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {test_id}  {description}")


def problems_with(change):
    """Apply `change` to a copy of the good config; return the ConfigError message, or '' if accepted."""
    config = copy.deepcopy(GOOD)
    change(config)
    try:
        cm.check_config(config)
        return ""
    except cm.ConfigError as error:
        return str(error)


def run_main(arguments):
    """Run the program's main() and capture what it prints. Returns (exit code, printed text)."""
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        code = cm.main(arguments)
    return code, printed.getvalue()


def write_config(name, text):
    path = work / name
    path.write_text(text, encoding="utf-8")
    return str(path)


# ----- The real config is valid ------------------------------------------------------------
check("TC-01", "config.json passes every check", problems_with(lambda c: None) == "")

# ----- TC-14: missing config file -----------------------------------------------------------
code, out = run_main(["--config", str(work / "no_such_config.json")])
check("TC-14", "Missing file: exit 1 and 'config file not found'", code == 1 and "config file not found" in out)
check("TC-14", "...and no traceback", "Traceback" not in out)

# ----- TC-15: invalid JSON ------------------------------------------------------------------
broken = original_text.replace('"timeout_seconds": 10,', '"timeout_seconds": 10', 1)   # remove a comma
code, out = run_main(["--config", write_config("broken.json", broken)])
check("TC-15", "Missing comma: exit 1, names the line and column", code == 1 and "isn't valid JSON (line" in out)

# ----- TC-31: config saved by Notepad as "UTF-8 with BOM" (added in Part 6, B6) -------------
bom_path = work / "bom.json"
bom_path.write_text(original_text, encoding="utf-8-sig")
check("TC-31", "Valid config saved with a BOM: loads, same settings as the original",
      cm.load_config(bom_path) == GOOD)

# ----- TC-16: missing setting ---------------------------------------------------------------
message = problems_with(lambda c: c.pop("road_radius_km"))
check("TC-16", "Deleted road_radius_km: named as missing", "missing these settings: road_radius_km" in message)

# ----- TC-17: out-of-range and wrong-type values --------------------------------------------
cases = [
    ("road_radius_km = -1", lambda c: c.update(road_radius_km=-1), "road_radius_km must be more than 0"),
    ("road_radius_km = 0", lambda c: c.update(road_radius_km=0), "road_radius_km must be more than 0"),
    ("road_radius_km = 51", lambda c: c.update(road_radius_km=51), "up to 50"),
    ("arrivals_window_minutes = 0", lambda c: c.update(arrivals_window_minutes=0), "arrivals_window_minutes must be at least 1"),
    ("arrivals_per_direction = 'three'", lambda c: c.update(arrivals_per_direction="three"), "must be a whole number"),
    ("arrivals_per_direction = 2.5", lambda c: c.update(arrivals_per_direction=2.5), "must be a whole number"),
    ("retention_days = 0", lambda c: c.update(retention_days=0), "retention_days must be at least 1"),
    ("timeout_seconds = true", lambda c: c.update(timeout_seconds=True), "timeout_seconds must be a number"),
    ("hq_location lat 0", lambda c: c.update(hq_location={"lat": 0, "lon": -0.27}), "hq_location must be in the UK"),
    ("hq_postcode 'HQ'", lambda c: c.update(hq_postcode="HQ"), "hq_postcode must be a UK postcode"),
    ("api_root http://", lambda c: c.update(api_root="http://api.tfl.gov.uk"), "api_root must be an https://"),
    ("rail_lines empty", lambda c: c.update(rail_lines=[]), "rail_lines needs at least one value"),
    ("rail_lines as text", lambda c: c.update(rail_lines="central"), "rail_lines must be a list"),
    ("station without a name", lambda c: c["stations"].append({"id": "x"}), "stations must be a list of"),
    ("good and severe overlap", lambda c: c["severe_statuses"].append("Good Service"), "can't share a status"),
    ("peak window backwards", lambda c: c["peak_windows"].update({"AM peak": ["10:00", "07:00"]}), "start before end"),
    ("peak window bad time", lambda c: c["peak_windows"].update({"AM peak": ["7am", "10:00"]}), "two HH:MM times"),
    ("peak windows overlap", lambda c: c["peak_windows"].update({"PM peak": ["09:00", "19:00"]}), "overlap"),
    ("timezone made up", lambda c: c.update(timezone="Europe/Atlantis"), "timezone must be a time zone name"),
    ("run_every_minutes = 1", lambda c: c.update(run_every_minutes=1), "run_every_minutes must be at least 5"),
    ("report_file blank", lambda c: c.update(report_file=" "), "report_file must not be blank"),
    ("crowding_stations as text (D-46)", lambda c: c.update(crowding_stations="940GZZLUHSN"), "crowding_stations must be a list"),
    ("crowding station not in stations (D-46)", lambda c: c["crowding_stations"].append("940GZZLUVIC"),
     "crowding_stations must be IDs from stations (940GZZLUVIC isn't)"),
]
for label, change, expected in cases:
    message = problems_with(change)
    check("TC-17", f"{label}: refused ('{expected}')", expected in message)

message = problems_with(lambda c: c.update(road_radius_km=-1, retention_days=0, timezone="Nowhere"))
check("TC-17", "Three problems at once: all three reported together", message.startswith("config.json has 3 problems"))

code, out = run_main(["--config", write_config("negative.json", json.dumps({**GOOD, "road_radius_km": -1}))])
check("TC-17", "Through main(): exit 1, names the file used, no traceback",
      code == 1 and out.startswith("Stopped: negative.json has a problem") and "Traceback" not in out)

# ----- TC-18: empty optional lists are allowed ----------------------------------------------
check("TC-18", "bus_routes empty: accepted (feed skipped at run time)", problems_with(lambda c: c.update(bus_routes=[])) == "")
check("TC-18", "roads, rail_operators, stations, bus_stops, crowding_stations empty: accepted",
      problems_with(lambda c: c.update(roads=[], rail_operators=[], stations=[], bus_stops=[], crowding_stations=[])) == "")
check("TC-18", "crowding_stations empty: accepted, and a run plans 3 fewer calls (16) (D-46)",
      problems_with(lambda c: c.update(crowding_stations=[])) == ""
      and cm.planned_calls({**GOOD, "crowding_stations": []}) == cm.planned_calls(GOOD) - 3 == 16)

# ----- TC-12: command-line overrides --------------------------------------------------------
options = cm.read_options(["--road-radius-km", "3", "--arrivals-window", "10"])
config = cm.apply_overrides(copy.deepcopy(GOOD), options)
check("TC-12", "--road-radius-km 3 and --arrivals-window 10 override the config",
      config["road_radius_km"] == 3 and config["arrivals_window_minutes"] == 10)
check("TC-12", "...and are checked like the file (--road-radius-km -1 refused)",
      "road_radius_km must be more than 0" in problems_with(lambda c: cm.apply_overrides(c, cm.read_options(["--road-radius-km", "-1"]))))
options = cm.read_options([])
check("TC-12", "No options: config values unchanged",
      cm.apply_overrides(copy.deepcopy(GOOD), options) == GOOD)
check("TC-13", "--every with no number uses run_every_minutes (option value 0)", cm.read_options(["--every"]).every == 0)
check("TC-13", "--every 5 gives 5", cm.read_options(["--every", "5"]).every == 5)

# ----- TC-27: output folder that can't be created -------------------------------------------
code, out = run_main(["--config", write_config("bad_output.json", json.dumps({**GOOD, "output_folder": "Z:\\nowhere"}))])
check("TC-27", "output_folder Z:\\nowhere: exit 1, plain message",
      code == 1 and "couldn't create or write to the output_folder" in out and "Traceback" not in out)

# ----- The real config.json was never touched -----------------------------------------------
check("--", "Real config.json unchanged by these tests", REAL_CONFIG.read_text(encoding="utf-8") == original_text)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
