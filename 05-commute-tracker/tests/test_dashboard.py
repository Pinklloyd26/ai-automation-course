"""
Dashboard tests (D-38, D-39): the figures on each page, the local web server's safety rules, and the
map shapes (fetch, save, reuse, and what happens when TfL can't be reached).

Uses known history written to a temporary folder and a fake TfL: no real TfL calls, and nothing real
is changed (the real config.json is only read). Run from the 05-commute-tracker folder:
    python tests/test_dashboard.py

Test IDs match docs/07_test_plan.md. Exit code 0 means every check passed.
"""
import copy
import csv
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "dashboard"))
import commute_monitor as cm  # noqa: E402
import dashboard_server as ds  # noqa: E402

REAL_CONFIG = PROJECT / "config.json"
original_text = REAL_CONFIG.read_text(encoding="utf-8")
work = Path(tempfile.mkdtemp(prefix="commute_dashboard_tests_"))
results = []


def check(test_id, description, passed):
    results.append(bool(passed))
    print(f"{'PASS' if passed else 'FAIL'}  {test_id}  {description}")


def no_real_tfl(*args, **kwargs):
    raise AssertionError("A test tried to call the real TfL")


ds.requests.get = no_real_tfl          # belt and braces: any real call fails the test run

CONFIG = json.loads(original_text)
CONFIG["stations"] = [{"id": "940GZZLUHSN", "name": "Harlesden (Underground)"}]
CONFIG["bus_stops"] = [{"id": "490000001A", "name": "Test Stop (A)"}]
CONFIG["output_folder"] = str(work / "output")          # absolute, so nothing lands in the real output folder

# =====================================================================================
# Known history. "Now" is 2026-12-17 12:00. Two runs today, one 16 days ago.
# =====================================================================================
NOW = datetime(2026, 12, 17, 12, 0, 0)


def run(run_id, hour, period, status, calls=16, failed=0, warnings=0, duration=5.0):
    day = f"{run_id[:4]}-{run_id[4:6]}-{run_id[6:8]}"
    started = f"{day}T{run_id[9:11]}:{run_id[11:13]}:{run_id[13:15]}"
    return {"run_id": run_id, "started_local": started, "started_utc": started + "Z", "date": day,
            "day_of_week": "Thursday", "hour": hour, "period": period, "status": status, "calls_made": calls,
            "calls_failed": failed, "warnings": warnings, "duration_seconds": duration}


def line(run_id, line_id, name, status, disrupted=False, severe=False, mode="tube", reason=""):
    return {"run_id": run_id, "mode": mode, "line_id": line_id, "line_name": name, "status": status,
            "all_statuses": status, "severity_code": 10, "disrupted": str(disrupted).lower(),
            "severe": str(severe).lower(), "reason": reason, "planned": "false", "planned_statuses": ""}


def arrival(run_id, minutes, stop_id="490000001A", stop="Test Stop (A)", line_name="226", direction="outbound"):
    return {"run_id": run_id, "stop_id": stop_id, "stop_name": stop, "stop_type": "bus stop", "mode": "bus",
            "line_name": line_name, "direction": direction, "destination": "Golders Green",
            "minutes_away": minutes, "expected_local": "2026-12-17T11:05:00"}


def work_row(run_id, work_id, km, closes):
    return {"run_id": run_id, "disruption_id": work_id, "road": "A4000", "category": "Works",
            "sub_category": "Utility works", "severity": "Moderate", "closes_road": str(closes).lower(),
            "location": "High Street", "distance_km": km, "latitude": 51.53, "longitude": -0.27,
            "start_local": "2026-12-11T00:00:00", "end_local": "2026-12-18T18:00:00",
            "last_updated_local": "2026-12-17T06:00:00"}


R1, R2, R3 = "20261217-080000", "20261217-110000", "20261201-090000"
HISTORY = {
    "runs.csv": [run(R1, 8, "AM peak", "ok"), run(R2, 11, "off-peak", "partial", failed=2, duration=7.0),
                 run(R3, 9, "AM peak", "failed", calls=20, failed=20, duration=30.0)],
    "line_status.csv": [line(R1, "central", "Central", "Good Service"),
                        line(R1, "bakerloo", "Bakerloo", "Good Service"),
                        line(R2, "central", "Central", "Minor Delays", disrupted=True, reason="Train cancellations"),
                        line(R2, "bakerloo", "Bakerloo", "Good Service"),
                        line(R3, "central", "Central", "Suspended", disrupted=True, severe=True)],
    "arrivals.csv": [arrival(R1, 5), arrival(R1, 3), arrival(R2, 7),
                     arrival(R2, 2, stop_id="940GZZLUHSN", stop="Harlesden (Underground)", line_name="Bakerloo")],
    "road_status.csv": [{"run_id": R1, "road_id": "a40", "road_name": "A40", "status": "Good", "status_description": "No Exceptional Delays"},
                        {"run_id": R2, "road_id": "a40", "road_name": "A40", "status": "Serious", "status_description": "Serious"}],
    "road_disruptions.csv": [work_row(R1, "TIMS-1", 1.0, False), work_row(R2, "TIMS-1", 1.0, False),
                             work_row(R2, "TIMS-2", 2.5, True)],
}


def write_history(folder, tables):
    folder.mkdir(parents=True, exist_ok=True)
    for name, columns in cm.HISTORY_COLUMNS.items():
        with open(folder / name, "w", newline="", encoding=cm.CSV_ENCODING) as file:     # with the Excel marker (D-32)
            writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(tables.get(name, []))


history_folder = work / "history"
write_history(history_folder, HISTORY)
history = ds.read_all_history(history_folder)

# ----- Reading the files --------------------------------------------------------------------
check("TC-30", "read_all_history reads all five files (with the UTF-8 marker) by name",
      sorted(history) == ["arrivals", "line_status", "road_disruptions", "road_status", "runs"]
      and len(history["runs"]) == 3 and "run_id" in history["runs"][0])
check("TC-30", "A missing history folder reads as empty, not an error",
      all(rows == [] for rows in ds.read_all_history(work / "nowhere").values()))

# ----- Now page -----------------------------------------------------------------------------
data = ds.build_dashboard(history, CONFIG, NOW, "7d", "all")
now = data["now"]
check("TC-30", "Now: the latest run is shown (11:00), 60 minutes old, status partial; the page is told how often checks run",
      now["run_id"] == R2 and now["minutes_since"] == 60 and now["status"] == "partial"
      and data["hq"]["every_minutes"] == CONFIG["run_every_minutes"])
check("TC-30", "Now: counts 1 disrupted, 0 severe, 2 lines, 2 works, 1 closure",
      now["counts"] == {"disrupted": 1, "severe": 0, "lines": 2, "works": 2, "closures": 1})
check("TC-30", "Now: problem lines first (Central before Bakerloo), with line id, reason and status level",
      [l["name"] for l in now["lines"]] == ["Central", "Bakerloo"] and now["lines"][0]["id"] == "central"
      and now["lines"][0]["reason"] == "Train cancellations"
      and [l["level"] for l in now["lines"]] == ["warning", "good"])
check("TC-30", "Now: works nearest first, with map position",
      [w["distance_km"] for w in now["works"]] == [1.0, 2.5] and now["works"][0]["lat"] == 51.53)
check("TC-30", "Now: stops in config order (station first), with ids and expected times",
      [s["id"] for s in now["stops"]] == ["940GZZLUHSN", "490000001A"]
      and now["stops"][1]["departures"][0]["expected"] == "2026-12-17T11:05:00")

# ----- Filters ------------------------------------------------------------------------------
check("TC-30", "Last 7 days: 2 runs; last 30 days: 3 runs",
      data["filters"]["runs"] == 2 and ds.build_dashboard(history, CONFIG, NOW, "30d")["filters"]["runs"] == 3)
check("TC-30", "AM peak over 30 days: the 08:00 and 09:00 runs only",
      ds.build_dashboard(history, CONFIG, NOW, "30d", "AM peak")["filters"]["runs"] == 2)
odd = ds.build_dashboard(history, CONFIG, NOW, "forever", "lunchtime")["filters"]
check("TC-30", "Unknown filter values fall back to last 7 days, all day",
      odd["range"] == "7d" and odd["period"] == "all")

# ----- Lines page (D-41): problems in plain counts, and status over time in blocks --------
lines = {l["name"]: l for l in data["lines"]["lines"]}
central = lines["Central"]
check("TC-30", "Lines (7 days): Central had problems in 1 of 2 checks, usually Minor Delays, last at 11:00",
      (central["problems"], central["checks"], central["usual_problem"], central["last_problem"])
      == (1, 2, "Minor Delays", "2026-12-17T11:00:00") and central["latest_status"] == "Minor Delays")
check("TC-30", "Lines: Bakerloo no problems; worst line listed first",
      lines["Bakerloo"]["problems"] == 0 and data["lines"]["lines"][0]["name"] == "Central")
check("TC-30", "Lines: problems by part of the day (AM peak 0 of 1, off-peak 1 of 1)",
      central["by_period"] == {"AM peak": [0, 1], "off-peak": [1, 1]})
blocks = data["lines"]["blocks"]
check("TC-30", "Blocks start at the first check, not 7 days back: 4 hours of history -> 16 blocks of 15 minutes",
      blocks == {"start": "2026-12-17T08:00:00", "minutes": 15, "count": 16})
check("TC-30", "Central's strip: good at 08:00, Minor Delays at 11:00, nothing between",
      central["history"][0] == ["good", "Good Service", 1, 0] and central["history"][12] == ["warning", "Minor Delays", 1, 1]
      and central["history"][1] is None)
month = ds.build_dashboard(history, CONFIG, NOW, "30d")["lines"]
m_central = next(l for l in month["lines"] if l["name"] == "Central")
check("TC-30", "30 days (16 days of history): 8-hour blocks from 1 Dec 08:00, 49 of them",
      month["blocks"] == {"start": "2026-12-01T08:00:00", "minutes": 480, "count": 49})
check("TC-30", "A block keeps its worst status: 1 Dec Suspended (severe); 17 Dec morning Minor Delays, 1 of 2 checks",
      m_central["history"][0] == ["critical", "Suspended", 1, 1] and m_central["history"][48] == ["warning", "Minor Delays", 2, 1]
      and m_central["severe"] == 1 and m_central["problems"] == 2)

# ----- Waits page (D-41): per stop and service, typical / shortest / longest ---------------
waits = data["waits"]
check("TC-30", "Waits: stops in config order (station, then bus stop)",
      [stop["id"] for stop in waits["stops"]] == ["940GZZLUHSN", "490000001A"])
bus = waits["stops"][1]["services"][0]
check("TC-30", "Waits: the 226 typical 5.0 min (soonest 3 then 7), shortest 3, longest 7, towards Golders Green",
      (bus["line"], bus["typical"], bus["shortest"], bus["longest"], bus["samples"], bus["towards"])
      == ("226", 5.0, 3, 7, 2, "Golders Green"))
check("TC-30", "Waits by hour: 08:00 is 3.0; overall typical 4.0 (3, 7 and 2)",
      waits["by_hour"][0] == {"hour": 8, "avg_wait": 3.0, "samples": 1} and waits["overall"] == 4.0)

# ----- Roads page (D-41): works with direction from HQ; main roads over time ---------------
roads = data["roads"]
check("TC-30", "Roads: 2 works, current ones nearest first; TIMS-1 seen twice, since 08:00",
      [w["id"] for w in roads["works"]] == ["TIMS-1", "TIMS-2"] and roads["works"][0]["times_seen"] == 2
      and roads["works"][0]["first_seen"] == "2026-12-17T08:00:00" and all(w["now"] for w in roads["works"]))
check("TC-30", "Roads: direction from HQ in words (the test works are south of HQ)",
      roads["works"][0]["direction"] == "south"
      and ds.compass(CONFIG["hq_location"], CONFIG["hq_location"]["lat"], CONFIG["hq_location"]["lon"] + 0.05) == "east")
a40 = roads["roads"][0]
check("TC-30", "Main roads: A40 not good in 1 of 2 checks, now Serious; strip good then serious",
      (a40["name"], a40["problems"], a40["checks"], a40["latest_level"]) == ("A40", 1, 2, "serious")
      and a40["history"][0][0] == "good" and a40["history"][12][0] == "serious")

# ----- Data health page ---------------------------------------------------------------------
health = ds.build_dashboard(history, CONFIG, NOW, "30d")["health"]
check("TC-30", "Health (30 days): 3 runs, 1 ok, 1 partial, 1 failed, most calls 20",
      (health["runs"], health["ok"], health["partial"], health["failed"], health["max_calls"]) == (3, 1, 1, 1, 20))
check("TC-30", "Health: average run time 14.0 s; problem runs newest first",
      health["avg_duration"] == 14.0 and [p["status"] for p in health["problems"]] == ["partial", "failed"])

# ----- No history yet -----------------------------------------------------------------------
empty = ds.build_dashboard(ds.read_all_history(work / "nowhere"), CONFIG, NOW)
check("TC-30", "No history yet: the page data still builds (no latest run, no averages)",
      empty["now"] is None and empty["waits"]["overall"] is None and empty["health"]["runs"] == 0)
check("TC-30", "Whole dashboard turns into JSON", isinstance(json.dumps(data), str))

# =====================================================================================
# TC-38: the server is local, read-only and strict
# =====================================================================================
map_state = ds.MapState()
server = ds.make_server(CONFIG, 0, map_state)            # port 0 = any free port
ds.DashboardHandler.history_folder = history_folder       # the test history, not the real one
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()


def request(method, path, host=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(method, path, headers={"Host": host or f"127.0.0.1:{port}"})
    response = connection.getresponse()
    body = response.read()
    connection.close()
    return response.status, dict(response.getheaders()), body


check("TC-38", "Server listens on 127.0.0.1 only (this computer)", server.server_address[0] == "127.0.0.1")
status, headers, body = request("GET", "/")
csp = headers.get("Content-Security-Policy", "")
check("TC-38", "GET / gives the page, with a strict Content Security Policy",
      status == 200 and b"<title>" in body and "script-src 'self'" in csp and "unsafe" not in csp
      and "default-src 'none'" in csp and headers.get("X-Content-Type-Options") == "nosniff")
status, _, body = request("GET", "/api/dashboard?range=30d&period=all")
answer = json.loads(body)
check("TC-38", "GET /api/dashboard gives the figures for the chosen filters",
      status == 200 and answer["filters"]["runs"] == 3 and set(answer) >= {"now", "lines", "waits", "roads", "health"})
check("TC-38", "Another site's address in the Host header is refused (403)", request("GET", "/", "evil.example")[0] == 403)
check("TC-38", "Other files can't be read: config.json, .env, the server's code, ../ (all 404)",
      all(request("GET", path)[0] == 404 for path in ("/config.json", "/.env", "/dashboard_server.py",
                                                       "/../config.json", "/web/app.js/../../config.json")))
check("TC-38", "Read-only: POST, PUT and DELETE are refused (405)",
      all(request(method, "/api/dashboard")[0] == 405 for method in ("POST", "PUT", "DELETE")))

web = PROJECT / "dashboard" / "web"
html = (web / "index.html").read_text(encoding="utf-8")
script = (web / "app.js").read_text(encoding="utf-8")
check("TC-38", "Page has no inline script or style (the CSP would block them anyway)",
      "<style" not in html and " style=" not in html and html.count("<script") == html.count('<script src="/'))
check("TC-38", "Data is shown as text: app.js never uses innerHTML or sets a style attribute",
      ".innerHTML" not in script and ".outerHTML" not in script and "insertAdjacentHTML" not in script and 'setAttribute("style"' not in script)
check("TC-38", "Only the street map comes from outside: the policy allows OpenStreetMap's tiles and nothing else (D-40)",
      "img-src 'self' https://tile.openstreetmap.org;" in csp and csp.count("https://") == 1)
addresses = set(re.findall(r"https?://[^\s\"'`]+", html + script))
check("TC-38", "The page and script name no other web address (only the tiles, the map credit link, the SVG namespace)",
      "http" not in html and addresses <= {"https://tile.openstreetmap.org/", "https://www.openstreetmap.org/copyright",
                                           "http://www.w3.org/2000/svg"})

# =====================================================================================
# TC-39: map shapes (fake TfL)
# =====================================================================================
calls = []
LONG_PATH = [[-0.30 + i * 0.00001, 51.53] for i in range(200)]       # 200 points about 0.7 m apart, ~138 m in all


def fake_get(config, path):
    calls.append(path)
    if path.startswith("/Line/Mode/"):
        return [{"id": "bakerloo"}, {"id": "victoria"}]
    if path.startswith("/StopPoint/"):
        return {"lat": 51.531234567, "lon": -0.271234567}
    line_id = path.split("/")[2]
    stop = {"id": "940GZZLUHSN" if line_id == "bakerloo" else ("490000009Z" if line_id == "226" else "940GZZLUVIC"),
            "name": "Harlesden Underground Station", "lat": 51.5363, "lon": -0.2579}
    return {"lineName": line_id.title(), "mode": "bus" if line_id == "226" else "tube",
            "lineStrings": [json.dumps([LONG_PATH]), json.dumps([LONG_PATH])],     # the same path twice
            "stopPointSequences": [{"stopPoint": [stop]}]}


map_config = copy.deepcopy(CONFIG)
map_config["rail_lines"], map_config["bus_routes"] = ["bakerloo"], ["226"]
shapes = ds.fetch_map_geometry(map_config, get=fake_get, pause=0, say=lambda text: None)
by_id = {l["id"]: l for l in shapes["lines"]}
check("TC-39", "Watched lines fetched both ways; the rest of the network one way; 1 network list; 1 stop lookup",
      calls.count("/Line/bakerloo/Route/Sequence/inbound") == 1 and calls.count("/Line/226/Route/Sequence/outbound") == 1
      and "/Line/victoria/Route/Sequence/inbound" not in calls and calls.count("/StopPoint/490000001A") == 1
      and len(calls) == 7)
check("TC-39", "Watched and context lines are marked", by_id["bakerloo"]["watched"] and not by_id["victoria"]["watched"])
kept = by_id["bakerloo"]["paths"][0] if by_id["bakerloo"]["paths"] else []
check("TC-39", "Paths thinned (200 points over ~138 m -> about one per 15 m, ends kept); duplicate path dropped",
      len(by_id["bakerloo"]["paths"]) == 1 and 8 <= len(kept) <= 12
      and kept[0] == [-0.3, 51.53] and kept[-1] == [round(LONG_PATH[-1][0], 5), 51.53])
stops = {s["id"]: s for s in shapes["stops"]}
check("TC-39", "Watched stops are placed: from the route, or looked up (rounded to 5 places)",
      stops["940GZZLUHSN"]["lines"] == ["bakerloo"] and stops["490000001A"]["lat"] == 51.53123)
check("TC-39", "Station names are shortened and bus stops kept off the station list",
      any(s["name"] == "Harlesden" for s in shapes["stations"])
      and not any(s["id"].startswith("490") for s in shapes["stations"]))

saved_file = Path(map_config["output_folder"]) / ds.MAP_FILE_NAME
real_fetch = ds.fetch_map_geometry
fetches = []
ds.fetch_map_geometry = lambda config, say=print: fetches.append(1) or shapes
state = ds.MapState()
ds.load_map_geometry(map_config, state, say=lambda text: None)
check("TC-39", "No saved shapes: fetched once, saved, and ready",
      fetches == [1] and saved_file.exists() and state.status == "ready" and state.data["lines"])
state = ds.MapState()
ds.load_map_geometry(map_config, state, say=lambda text: None)
check("TC-39", "Saved shapes under 30 days old are reused: no second fetch", fetches == [1] and state.status == "ready")
status, _, body = request("GET", "/api/map")
check("TC-39", "GET /api/map says 'missing' before the shapes load (the page then waits)",
      status == 200 and json.loads(body)["status"] == "missing")


def offline(config, say=print):
    raise ConnectionError("TfL can't be reached")


ds.fetch_map_geometry = offline
old = time.time() - 40 * 86400
os.utime(saved_file, (old, old))
state = ds.MapState()
ds.load_map_geometry(map_config, state, say=lambda text: None)
check("TC-39", "Shapes over 30 days old and TfL offline: the old shapes are still used", state.status == "ready")
saved_file.unlink()
state = ds.MapState()
ds.load_map_geometry(map_config, state, say=lambda text: None)
check("TC-39", "No saved shapes and TfL offline: 'failed' with a plain message, no crash",
      state.status == "failed" and "Restart the dashboard" in state.message)
ds.fetch_map_geometry = real_fetch

server.shutdown()
server.server_close()

# ----- The real config.json was never touched -----------------------------------------------
check("--", "Real config.json unchanged by these tests", REAL_CONFIG.read_text(encoding="utf-8") == original_text)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
