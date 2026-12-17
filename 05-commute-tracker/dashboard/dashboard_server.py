"""
Commute dashboard: a small local web server that shows the commute monitor's history in a browser.

It reads the six history CSV files that commute_monitor.py writes, works out the figures for each
page (Now, Live map, Lines, Buses and waits, Roads, Data health), and serves them to a page in web/.
It never changes the history. Its only internet calls are to TfL, about once a month, to get the shapes
of the lines for the map (D-39) and a usual day's station busyness (D-46); they are saved to
output/map_geometry.json and output/crowding_typical.json.

Run it from the 05-commute-tracker folder:
    python dashboard/dashboard_server.py                 opens http://127.0.0.1:8765/ in your browser
    python dashboard/dashboard_server.py --port 8800     use another port
    python dashboard/dashboard_server.py --no-browser    don't open the browser
    python dashboard/dashboard_server.py --config other.json
    python dashboard/dashboard_server.py --refresh-map   fetch the map shapes again now

Leave commute_monitor.py --every 15 running in another window; the page refreshes itself every minute.
Decision D-38 replaced the planned Power BI dashboard with this page.
"""
import argparse
import csv
import json
import math
import os
import sys
import threading
import time
import webbrowser
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import requests

DASHBOARD_FOLDER = Path(__file__).resolve().parent
PROJECT_FOLDER = DASHBOARD_FOLDER.parent
sys.path.insert(0, str(PROJECT_FOLDER))
import commute_monitor as cm  # noqa: E402  (reuses its settings check and history column lists)

WEB_FOLDER = DASHBOARD_FOLDER / "web"
HOST = "127.0.0.1"          # this computer only: nobody else on the network can open it
DEFAULT_PORT = 8765
PORTS_TO_TRY = 10

# The only files the page needs. Anything else gets "not found", so no other file can be read.
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}

# The page may only use its own files: no inline scripts or styles, nothing from other sites.
SECURITY_HEADERS = {
    # Map pictures come straight from OpenStreetMap's tile server (D-40); nothing else from outside.
    "Content-Security-Policy": ("default-src 'none'; script-src 'self'; style-src 'self'; "
                                "img-src 'self' https://tile.openstreetmap.org; "
                                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

RANGES = {"today": 0, "7d": 6, "30d": 29, "all": None}          # days back from today (inclusive)
PERIODS = ("all", "AM peak", "PM peak", "off-peak", "weekend")
MODE_ORDER = {"tube": 0, "elizabeth-line": 1, "overground": 2, "national-rail": 3, "bus": 4}


# =====================================================================================
# 1. Reading the history files
# =====================================================================================

def read_all_history(history_folder):
    """All six history files as lists of dicts (text values). A missing file is just empty.

    (The monitor has its own read_history(), which reads one file to add to it. This one only reads.)
    """
    history = {}
    for name in cm.HISTORY_COLUMNS:
        path = Path(history_folder) / name
        rows = []
        for attempt in range(5):
            try:
                if path.exists():
                    with open(path, newline="", encoding=cm.CSV_ENCODING) as file:
                        rows = list(csv.DictReader(file))
                break
            except PermissionError:      # the monitor is swapping the file in this instant: try again
                time.sleep(0.1)
        history[name.removesuffix(".csv")] = rows
    return history


def to_int(text, default=0):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def to_float(text, default=None):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def yes(text):
    """The history files store true/false as text."""
    return text == "true"


def average(values):
    """The mean to one decimal place, or None if there's nothing to average."""
    return round(sum(values) / len(values), 1) if values else None


# =====================================================================================
# 2. The figures for each page. Pure functions of the history, so they can be tested.
# =====================================================================================

def pick_runs(runs, range_name, period, today):
    """The runs inside the chosen date range and period."""
    back = RANGES.get(range_name, RANGES["7d"])
    first_day = None if back is None else (today - timedelta(days=back)).isoformat()
    return [run for run in runs
            if (first_day is None or run["date"] >= first_day)
            and (period == "all" or run["period"] == period)]


def now_page(history, config, now):
    """The latest run: can I get in right now?"""
    runs = history["runs"]
    if not runs:
        return None
    latest = max(runs, key=lambda run: run["run_id"])
    run_id = latest["run_id"]
    started = datetime.fromisoformat(latest["started_local"])
    lines = [row for row in history["line_status"] if row["run_id"] == run_id]
    lines.sort(key=lambda row: (not yes(row["severe"]), not yes(row["disrupted"]),
                                MODE_ORDER.get(row["mode"], 9), row["line_name"]))
    works = [row for row in history["road_disruptions"] if row["run_id"] == run_id]
    works.sort(key=lambda row: to_float(row["distance_km"], 99))

    # Next departures, in the order the stops are listed in the config (then any others in the history)
    arrivals = [row for row in history["arrivals"] if row["run_id"] == run_id]
    watched = {stop["id"]: stop for stop in cm.watched_stops(config)}
    stops = []
    for stop_id in list(watched) + sorted({row["stop_id"] for row in arrivals} - set(watched)):
        due = sorted((row for row in arrivals if row["stop_id"] == stop_id), key=lambda row: to_int(row["minutes_away"]))
        stop = watched.get(stop_id) or {"name": due[0]["stop_name"] if due else stop_id, "type": "bus stop"}
        stops.append({"id": stop_id, "stop": stop["name"], "type": stop["type"],
                      "departures": [{"line": row["line_name"], "destination": row["destination"],
                                      "minutes": to_int(row["minutes_away"]), "mode": row["mode"],
                                      "expected": row["expected_local"]} for row in due[:6]]})

    return {
        "run_id": run_id,
        "started": latest["started_local"],
        "minutes_since": max(0, int((now - started).total_seconds() // 60)),
        "status": latest["status"],
        "counts": {
            "disrupted": sum(yes(row["disrupted"]) for row in lines),
            "severe": sum(yes(row["severe"]) for row in lines),
            "lines": len(lines),
            "works": len(works),
            "closures": sum(yes(row["closes_road"]) for row in works),
        },
        "lines": [{"id": row["line_id"], "name": row["line_name"], "mode": row["mode"], "status": row["status"],
                   "level": line_level(row), "disrupted": yes(row["disrupted"]), "severe": yes(row["severe"]),
                   "reason": row["reason"], "planned": row["planned_statuses"]} for row in lines],
        "roads": [{"name": row["road_name"], "status": row["status"], "description": row["status_description"],
                   "level": road_level(row["status"])}
                  for row in history["road_status"] if row["run_id"] == run_id],
        "works": [{"road": row["road"], "location": row["location"], "severity": row["severity"],
                   "category": row["category"], "sub_category": row["sub_category"],
                   "distance_km": to_float(row["distance_km"]),
                   "lat": to_float(row["latitude"]), "lon": to_float(row["longitude"]),
                   "closes_road": yes(row["closes_road"]), "end": row["end_local"]} for row in works],
        "stops": stops,
    }


# ---- Status levels, used by every page: good, warning, serious, critical (worst last) ----
# The page colours these, always with an icon and a label. They're worked out here, once, so the page
# doesn't need its own copy of the rules.

LEVEL_RANK = {"good": 0, "warning": 1, "serious": 2, "critical": 3}
BLOCK_SIZES = [(1, 15), (7, 120), (31, 480), (None, 1440)]   # history up to N days -> block minutes
COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


def line_level(row):
    """good / warning / critical for one line_status row (severe beats disrupted)."""
    return "critical" if yes(row["severe"]) else "warning" if yes(row["disrupted"]) else "good"


def road_level(status):
    """TfL's road ratings in the same three-plus-one levels the page uses."""
    text = (status or "").lower()
    if text.startswith("good"):
        return "good"
    if any(word in text for word in ("clos", "severe", "suspend")):
        return "critical"
    return "serious" if "serious" in text else "warning"


def time_blocks(range_name, runs, now):
    """The blocks for the status strips: from the first check in the range (not before the monitor started),
    sized to suit how much history there is: 15 minutes up to a day, 2 hours up to a week, then 8 hours, then days."""
    back = RANGES[range_name]
    first = min((datetime.fromisoformat(run["started_local"]) for run in runs), default=now)
    if back is not None:
        first = max(first, datetime.combine(now.date() - timedelta(days=back), datetime.min.time()))
    span_days = (now - first).total_seconds() / 86400
    minutes = next(size for days, size in BLOCK_SIZES if days is None or span_days <= days)
    midnight = datetime.combine(first.date(), datetime.min.time())
    start = midnight + timedelta(minutes=(first - midnight).total_seconds() // 60 // minutes * minutes)
    count = max(1, math.ceil((now - start).total_seconds() / 60 / minutes))
    return {"start": start.strftime("%Y-%m-%dT%H:%M:%S"), "minutes": minutes, "count": count}


def status_history(items, blocks):
    """items: (started_local, level, status) -> one entry per block: [worst level, its status, checks, problems]."""
    start = datetime.fromisoformat(blocks["start"])
    cells = [None] * blocks["count"]
    for started, level, status in items:
        index = int((datetime.fromisoformat(started) - start).total_seconds() // 60 // blocks["minutes"])
        if not 0 <= index < len(cells):
            continue
        cell = cells[index] or ["good", "", 0, 0]
        if LEVEL_RANK[level] > LEVEL_RANK[cell[0]] or not cell[1]:     # keep the worst status seen in the block
            cell[0], cell[1] = level, status
        cell[2] += 1
        cell[3] += level != "good"
        cells[index] = cell
    return cells


def spells(items, every_minutes, now):
    """items: (started_local, level, status) in time order -> spells of one status: [{start, end, level, status}].

    A spell runs from its first check to the next check with a different status (D-48). If the next check is more
    than two intervals away, the monitor wasn't running: the spell ends one interval after its last check and the
    gap is left out, so the page can show "no checks" there instead of guessing.
    """
    step = timedelta(minutes=every_minutes)
    out = []
    for i, (started, level, status) in enumerate(items):
        at = datetime.fromisoformat(started)
        following = datetime.fromisoformat(items[i + 1][0]) if i + 1 < len(items) else None
        end = following if following and following - at <= 2 * step else min(at + step, max(now, at))
        text = lambda moment: moment.strftime("%Y-%m-%dT%H:%M:%S")      # noqa: E731
        if out and out[-1]["level"] == level and out[-1]["status"] == status and out[-1]["end"] == text(at):
            out[-1]["end"] = text(end)
        else:
            out.append({"start": text(at), "end": text(end), "level": level, "status": status})
    return out


def spell_summary(line_spells):
    """How long the problems lasted, and what's happening now (status, level and since when)."""
    minutes = sum((datetime.fromisoformat(s["end"]) - datetime.fromisoformat(s["start"])).total_seconds() / 60
                  for s in line_spells if s["level"] != "good")
    last = line_spells[-1] if line_spells else None
    return {"problem_minutes": round(minutes),
            "now": {"status": last["status"], "level": last["level"], "since": last["start"]} if last else None}


def timeline_window(runs, now):
    """The time the timelines cover: from the hour of the first check in the range to now."""
    first = min((datetime.fromisoformat(run["started_local"]) for run in runs), default=now)
    return {"start": first.replace(minute=0, second=0).strftime("%Y-%m-%dT%H:%M:%S"),
            "end": now.strftime("%Y-%m-%dT%H:%M:%S")}


def lines_page(history, runs, blocks, every_minutes=15, now=None):
    """For each line: how often it had problems, what kind, when, and its status over time."""
    by_id = {run["run_id"]: run for run in runs}
    groups = defaultdict(list)
    for row in history["line_status"]:
        if row["run_id"] in by_id:
            groups[(row["line_name"], row["mode"])].append(row)
    lines = []
    for (name, mode), rows in groups.items():
        rows.sort(key=lambda row: row["run_id"])
        problems = [row for row in rows if yes(row["disrupted"])]
        by_period = defaultdict(lambda: [0, 0])                       # period -> [problem checks, checks]
        for row in rows:
            cell = by_period[by_id[row["run_id"]]["period"]]
            cell[0] += yes(row["disrupted"])
            cell[1] += 1
        latest = rows[-1]
        items = [(by_id[row["run_id"]]["started_local"], line_level(row), row["status"]) for row in rows]
        line_spells = spells(items, every_minutes, now or datetime.fromisoformat(items[-1][0]))
        lines.append({
            "id": latest["line_id"], "name": name, "mode": mode, "checks": len(rows), "problems": len(problems),
            "severe": sum(yes(row["severe"]) for row in rows),
            "usual_problem": Counter(row["status"] for row in problems).most_common(1)[0][0] if problems else "",
            "last_problem": by_id[problems[-1]["run_id"]]["started_local"] if problems else None,
            "latest_status": latest["status"], "latest_level": line_level(latest),
            "by_period": dict(by_period),
            "history": status_history(items, blocks),
            "spells": line_spells, **spell_summary(line_spells),            # the timeline (D-48)
        })
    lines.sort(key=lambda line: (-line["problems"] / line["checks"], -line["severe"],
                                 MODE_ORDER.get(line["mode"], 9), line["name"]))
    return {"blocks": blocks, "lines": lines, "window": timeline_window(runs, now or datetime.now())}


def waits_page(history, run_ids, run_hour, config):
    """If I turn up at a stop, how long until my bus or train? Soonest departure per check, per service."""
    soonest = {}
    for row in history["arrivals"]:
        if row["run_id"] in run_ids:
            key = (row["run_id"], row["stop_id"], row["line_name"], row["direction"])
            minutes = to_int(row["minutes_away"])
            if key not in soonest or minutes < soonest[key][0]:
                soonest[key] = (minutes, row["destination"], row["stop_name"], row["stop_type"])
    services = defaultdict(lambda: {"waits": [], "towards": Counter(), "stop_name": "", "type": ""})
    by_hour = defaultdict(list)
    for (run_id, stop_id, line, direction), (minutes, destination, stop_name, stop_type) in soonest.items():
        service = services[(stop_id, line, direction)]
        service["waits"].append(minutes)
        service["towards"][destination] += 1
        service["stop_name"], service["type"] = stop_name, stop_type
        by_hour[run_hour[run_id]].append(minutes)

    names = {stop["id"]: stop["name"] for stop in cm.watched_stops(config)}     # in config order
    stops = {}
    for (stop_id, line, direction), service in services.items():
        waits = sorted(service["waits"])
        stop = stops.setdefault(stop_id, {"id": stop_id, "name": names.get(stop_id, service["stop_name"]),
                                          "type": service["type"], "services": []})
        stop["services"].append({
            "line": line, "direction": direction, "towards": service["towards"].most_common(1)[0][0],
            "typical": average(waits), "median": waits[len(waits) // 2],
            "shortest": waits[0], "longest": waits[-1], "samples": len(waits)})
    for stop in stops.values():
        stop["services"].sort(key=lambda service: (service["typical"], service["line"]))
    ordered = [stops[stop_id] for stop_id in names if stop_id in stops] + \
              [stop for stop_id, stop in sorted(stops.items()) if stop_id not in names]
    return {
        "stops": ordered,
        "by_hour": [{"hour": hour, "avg_wait": average(waits), "samples": len(waits)}
                    for hour, waits in sorted(by_hour.items())],
        "overall": average([minutes for minutes, *_ in soonest.values()]),
    }


def compass(hq, lat, lon):
    """Which way a point is from HQ, in words ("south-west")."""
    if lat is None or lon is None:
        return ""
    east = (lon - hq["lon"]) * math.cos(math.radians(hq["lat"]))
    north = lat - hq["lat"]
    angle = (math.degrees(math.atan2(east, north)) + 360) % 360
    return COMPASS[int((angle + 22.5) // 45) % 8]


def roads_page(history, runs, blocks, config, now=None):
    """Road works near HQ (where, which way, how long), and how each main road was rated over time."""
    by_id = {run["run_id"]: run for run in runs}
    latest_id = max(by_id, default=None)
    works = {}
    for row in sorted((r for r in history["road_disruptions"] if r["run_id"] in by_id), key=lambda r: r["run_id"]):
        work = works.setdefault(row["disruption_id"], {"first_seen": by_id[row["run_id"]]["started_local"],
                                                       "times_seen": 0})
        lat, lon = to_float(row["latitude"]), to_float(row["longitude"])
        work.update({"id": row["disruption_id"], "road": row["road"], "location": row["location"],
                     "category": row["category"], "sub_category": row["sub_category"], "severity": row["severity"],
                     "closes_road": yes(row["closes_road"]), "distance_km": to_float(row["distance_km"]),
                     "lat": lat, "lon": lon, "direction": compass(config["hq_location"], lat, lon),
                     "end": row["end_local"], "now": row["run_id"] == latest_id})
        work["times_seen"] += 1
    rows_by_road = defaultdict(list)
    for row in sorted((r for r in history["road_status"] if r["run_id"] in by_id), key=lambda r: r["run_id"]):
        rows_by_road[row["road_name"]].append(row)
    roads = []
    for name, rows in rows_by_road.items():
        latest = rows[-1]
        items = [(by_id[row["run_id"]]["started_local"], road_level(row["status"]),
                  row["status_description"] or row["status"]) for row in rows]
        road_spells = spells(items, config["run_every_minutes"], now or datetime.fromisoformat(items[-1][0]))
        roads.append({"name": name, "checks": len(rows),
                      "problems": sum(road_level(row["status"]) != "good" for row in rows),
                      "latest_status": latest["status"], "latest_description": latest["status_description"],
                      "latest_level": road_level(latest["status"]),
                      "history": status_history(items, blocks),
                      "spells": road_spells, **spell_summary(road_spells)})      # the timeline (D-48)
    return {"blocks": blocks, "window": timeline_window(runs, now or datetime.now()),
            "works": sorted(works.values(), key=lambda w: (not w["now"], w["distance_km"] is None, w["distance_km"])),
            "roads": roads}


def health_page(runs):
    """Is the automation working? Runs per hour (4 expected), and every run that wasn't ok."""
    per_hour = Counter(run["started_local"][:13] for run in runs)        # "2026-12-17T10"
    buckets = sorted(per_hour)[-48:]                                     # the latest 48 hours with runs
    durations = [to_float(run["duration_seconds"], 0) for run in runs]
    return {
        "runs": len(runs),
        "ok": sum(run["status"] == "ok" for run in runs),
        "partial": sum(run["status"] == "partial" for run in runs),
        "failed": sum(run["status"] == "failed" for run in runs),
        "max_calls": max((to_int(run["calls_made"]) for run in runs), default=0),
        "avg_duration": average(durations),
        "per_hour": [{"hour": bucket, "runs": per_hour[bucket]} for bucket in buckets],
        "problems": [{"started": run["started_local"], "status": run["status"], "calls": to_int(run["calls_made"]),
                      "failed": to_int(run["calls_failed"]), "warnings": to_int(run["warnings"]),
                      "duration": to_float(run["duration_seconds"])}
                     for run in sorted(runs, key=lambda r: r["run_id"], reverse=True) if run["status"] != "ok"][:50],
    }


# ---- Getting busier or quieter? Running better or worse? (D-46) ----
# These compare the latest check with earlier ones, so they always use the whole history, not the filters.
# The thresholds are judgement calls, kept here so they're easy to find and change.

DAY_CODES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]   # TfL's names, Monday first like weekday()
BUSY_CHANGE_POINTS = 2       # busyness moving this much since the last check counts as busier or quieter
USUAL_MARGIN = 0.25          # 25% above or below the usual level for this time counts as busier or quieter
USUAL_MIN_POINTS = 2         # ...but only if it's at least this many points away (very quiet times are jumpy)
PREVIOUS_WITHIN_MINUTES = 45 # a "last check" older than this is too old to compare with
COMPARE_AFTER_MINUTES = 45   # lines are compared with a check at least this long before the latest one...
COMPARE_WITHIN_MINUTES = 180 # ...and no more than this long before
WAIT_WINDOW_MINUTES = 60     # waits: the last hour against the hour before it
WAIT_CHANGE_MINUTES = 2      # a typical wait moving this much counts as longer or shorter
MIN_CHECKS_PER_WINDOW = 2    # fewer checks than this in either hour and a wait isn't compared
# How busy, in words (D-46, reworked after Nick's review): against the station's own usual rush hour (the busiest
# 15 minutes of its usual week), because "half as busy as rush hour" means something and TfL's raw figure doesn't.
BUSY_FROM = 0.40             # from 40% of the usual rush hour: "Busy"
VERY_BUSY_FROM = 0.85        # from 85%: "Very busy", about rush-hour crowds


def busy_level(share):
    """'quiet', 'busy' or 'very busy' from a share of the station's usual rush hour (None if unknown)."""
    if share is None:
        return None
    return "very busy" if share >= VERY_BUSY_FROM else "busy" if share >= BUSY_FROM else "quiet"


def usual_busyness(typical, station_id, moment):
    """TfL's typical busyness for this station, day and 15-minute slot, as a percentage (or None)."""
    days = ((typical or {}).get("stations") or {}).get(station_id) or {}
    slots = days.get(DAY_CODES[moment.weekday()])
    slot = (moment.hour * 60 + moment.minute) // 15
    return slots[slot] if slots and slot < len(slots) else None


def busier_or_quieter(value, compared_with, margin_points):
    if value is None or compared_with is None:
        return None
    if value - compared_with >= margin_points:
        return "busier"
    if compared_with - value >= margin_points:
        return "quieter"
    return "steady"


def crowding_trends(history, config, typical, run_times):
    """For each station in crowding_stations: busyness now, at the check before, and on a usual day."""
    readings = defaultdict(list)
    for row in history.get("crowding", []):
        if yes(row["data_available"]) and row["run_id"] in run_times:
            readings[row["stop_id"]].append(row)
    names = {stop["id"]: stop["name"] for stop in config["stations"]}
    stations = []
    for station_id in config.get("crowding_stations", []):
        rows = sorted(readings.get(station_id, []), key=lambda row: row["run_id"])
        entry = {"id": station_id, "name": names.get(station_id, station_id), "now": None}
        stations.append(entry)
        if not rows:
            continue
        latest = rows[-1]
        at = run_times[latest["run_id"]]
        value = to_float(latest["percent_of_baseline"])
        usual = usual_busyness(typical, station_id, at)
        week = ((typical or {}).get("stations") or {}).get(station_id) or {}
        before = rows[-2] if len(rows) > 1 else None
        if before and (at - run_times[before["run_id"]]).total_seconds() > PREVIOUS_WITHIN_MINUTES * 60:
            before = None
        previous = to_float(before["percent_of_baseline"]) if before else None
        usual_margin = None if usual is None else max(USUAL_MIN_POINTS, usual * USUAL_MARGIN)
        peak = max((max(slots) for slots in week.values() if slots), default=None)
        share = round(value / peak, 2) if peak else None
        entry.update({
            "now": value, "at": at.strftime("%Y-%m-%dT%H:%M:%S"), "usual": usual, "peak": peak,
            "share": share,                                               # of the usual rush hour, 1.0 = as busy
            "usual_share": round(usual / peak, 2) if peak and usual is not None else None,
            "level": busy_level(share),
            "previous": previous,
            "previous_at": run_times[before["run_id"]].strftime("%Y-%m-%dT%H:%M:%S") if before else None,
            "trend": busier_or_quieter(value, previous, BUSY_CHANGE_POINTS),
            "vs_usual": busier_or_quieter(value, usual, usual_margin) if usual_margin else None,
        })
    trends = [s["trend"] for s in stations if s.get("trend")]
    if not trends:
        headline = None
    elif trends.count("busier") > trends.count("quieter"):
        headline = "busier"
    elif trends.count("quieter") > trends.count("busier"):
        headline = "quieter"
    else:
        headline = "steady"
    return {"headline": headline, "stations": stations, "has_typical": bool((typical or {}).get("stations"))}


def typical_waits(history, run_ids):
    """line name (lower case) -> typical wait over these checks: the soonest departure per stop and direction,
    averaged per check, then over the checks. Also how many checks it's based on."""
    soonest = {}
    for row in history["arrivals"]:
        if row["run_id"] in run_ids:
            key = (row["run_id"], row["line_name"].lower(), row["stop_id"], row["direction"])
            minutes = to_int(row["minutes_away"])
            soonest[key] = min(minutes, soonest.get(key, minutes))
    per_check = defaultdict(lambda: defaultdict(list))
    for (run_id, line, _stop, _direction), minutes in soonest.items():
        per_check[line][run_id].append(minutes)
    return {line: (average([sum(w) / len(w) for w in checks.values()]), len(checks))
            for line, checks in per_check.items()}


def service_trends(history, run_times):
    """Is each line, route and operator running better or worse than an hour or so ago?

    Its TfL status now against a check COMPARE_AFTER..COMPARE_WITHIN minutes earlier, and its typical wait in
    the last hour against the hour before. A change of status counts first; if the status is the same, the wait decides.
    """
    if not run_times:
        return {"ready": False}
    latest_id = max(run_times)
    latest = run_times[latest_id]
    earlier = [run_id for run_id, at in run_times.items()
               if COMPARE_AFTER_MINUTES * 60 <= (latest - at).total_seconds() <= COMPARE_WITHIN_MINUTES * 60]
    if not earlier:
        return {"ready": False}
    then_id = max(earlier)
    status = {run_id: {} for run_id in (latest_id, then_id)}
    for row in history["line_status"]:
        if row["run_id"] in status:
            status[row["run_id"]][row["line_id"]] = row

    def checks_aged(low, high):
        """The checks that ran between `low` and `high` minutes before the latest one (latest = 0)."""
        return {run_id for run_id, at in run_times.items() if low <= (latest - at).total_seconds() / 60 < high}
    recent = typical_waits(history, checks_aged(0, WAIT_WINDOW_MINUTES))
    before = typical_waits(history, checks_aged(WAIT_WINDOW_MINUTES, 2 * WAIT_WINDOW_MINUTES))

    lines = []
    for line_id, row in status[latest_id].items():
        old = status[then_id].get(line_id)
        level_now, level_then = line_level(row), line_level(old) if old else None
        change = 0 if old is None else (LEVEL_RANK[level_now] > LEVEL_RANK[level_then]) - (LEVEL_RANK[level_now] < LEVEL_RANK[level_then])
        wait_now, checks_now = recent.get(row["line_name"].lower(), (None, 0))
        wait_then, checks_then = before.get(row["line_name"].lower(), (None, 0))
        wait_change = None
        if checks_now >= MIN_CHECKS_PER_WINDOW and checks_then >= MIN_CHECKS_PER_WINDOW:
            wait_change = round(wait_now - wait_then, 1)
        if change:
            verdict = "worse" if change > 0 else "better"
        elif wait_change is not None and abs(wait_change) >= WAIT_CHANGE_MINUTES:
            verdict = "worse" if wait_change > 0 else "better"
        else:
            verdict = "same"
        lines.append({"id": line_id, "name": row["line_name"], "mode": row["mode"], "verdict": verdict,
                      "status": row["status"], "level": level_now,
                      "then_status": old["status"] if old else None, "then_level": level_then,
                      "wait_now": round(wait_now, 1) if wait_change is not None else None,
                      "wait_then": round(wait_then, 1) if wait_change is not None else None,
                      "wait_change": wait_change})
    order = {"worse": 0, "better": 1, "same": 2}
    lines.sort(key=lambda line: (order[line["verdict"]], MODE_ORDER.get(line["mode"], 9), line["name"]))
    return {"ready": True, "since": run_times[then_id].strftime("%Y-%m-%dT%H:%M:%S"),
            "better": sum(line["verdict"] == "better" for line in lines),
            "worse": sum(line["verdict"] == "worse" for line in lines), "lines": lines}


def trends_page(history, config, typical):
    """Both halves of the 'Getting busier or quieter?' panel on the Commute page."""
    run_times = {run["run_id"]: datetime.fromisoformat(run["started_local"]) for run in history["runs"]
                 if run["status"] != "failed"}
    return {"crowding": crowding_trends(history, config, typical, run_times),
            "services": service_trends(history, run_times)}


def build_dashboard(history, config, now, range_name="7d", period="all", typical=None):
    """Everything the page shows, as one JSON-ready dict. `typical` is TfL's usual busyness (D-46), if loaded."""
    if range_name not in RANGES:
        range_name = "7d"
    if period not in PERIODS:
        period = "all"
    runs = pick_runs(history["runs"], range_name, period, now.date())
    run_ids = {run["run_id"] for run in runs}
    run_hour = {run["run_id"]: to_int(run["hour"]) for run in history["runs"]}
    blocks = time_blocks(range_name, runs, now)
    return {
        "generated": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "hq": {"name": config["hq_name"], "postcode": config["hq_postcode"], "radius_km": config["road_radius_km"],
               "lat": config["hq_location"]["lat"], "lon": config["hq_location"]["lon"],
               # how often the monitor checks TfL, so the page can tell a late check from an on-time one (D-45)
               "every_minutes": config["run_every_minutes"]},
        "peaks": config["peak_windows"],
        "filters": {"range": range_name, "period": period, "runs": len(runs),
                    "first": min((run["started_local"] for run in runs), default=None),
                    "last": max((run["started_local"] for run in runs), default=None)},
        "now": now_page(history, config, now),
        "trends": trends_page(history, config, typical) if history["runs"] else None,
        "lines": lines_page(history, runs, blocks, config["run_every_minutes"], now),
        "waits": waits_page(history, run_ids, run_hour, config),
        "roads": roads_page(history, runs, blocks, config, now),
        "health": health_page(runs),
    }


# =====================================================================================
# 3. Map shapes (D-39): where the lines run and where the stops are
# =====================================================================================
# Line shapes hardly ever change, so they are fetched from TfL once, saved to output/map_geometry.json and
# reused for MAP_MAX_AGE_DAYS. The map's colours come from the monitor's latest run, not from these calls.

MAP_FILE_NAME = "map_geometry.json"
MAP_MAX_AGE_DAYS = 30
CONTEXT_MODES = "tube,elizabeth-line,overground,dlr"   # the whole rail network, drawn grey for context
MAP_CALL_GAP_SECONDS = 1.2                              # spaced out, so TfL's rate limit isn't hit (B8)
THIN_METRES = 15                                        # drop points closer together than this


class MapState:
    """Where the map shapes have got to, shared between the background fetch and the web server.

    status: 'missing' (not started), 'loading', 'ready' or 'failed'. The lock stops the two threads
    reading and writing it at the same moment.
    """
    def __init__(self):
        self.lock = threading.Lock()
        self.status = "missing"
        self.message = ""
        self.data = None


def tfl_get(config, path):
    """One TfL call with the monitor's generic User-Agent. One retry if TfL says 'too many requests'."""
    url = config["api_root"].rstrip("/") + path
    for attempt in range(2):
        response = requests.get(url, headers={"User-Agent": cm.USER_AGENT}, timeout=config["timeout_seconds"] * 2)
        if response.status_code == 429 and attempt == 0:
            time.sleep(10)
            continue
        response.raise_for_status()
        return response.json()


def thin(points):
    """Fewer points along a path: keeps the shape, makes the file much smaller. Points are [lon, lat]."""
    kept = [points[0]]
    for lon, lat in points[1:-1]:
        last_lon, last_lat = kept[-1]
        dx = (lon - last_lon) * 111320 * math.cos(math.radians(lat))
        dy = (lat - last_lat) * 110570
        if dx * dx + dy * dy >= THIN_METRES ** 2:
            kept.append([lon, lat])
    if len(points) > 1:
        kept.append(points[-1])
    return [[round(lon, 5), round(lat, 5)] for lon, lat in kept]


def short_station_name(name):
    """'Harlesden Underground Station' -> 'Harlesden', for labels on the map."""
    for ending in (" Underground Station", " Rail Station", " DLR Station", " (London) Rail Station", " Station"):
        if name.endswith(ending):
            return name[: -len(ending)]
    return name


def fetch_map_geometry(config, get=tfl_get, pause=MAP_CALL_GAP_SECONDS, say=print):
    """Ask TfL for the route of every rail line, and both directions of each line and bus route we watch."""
    watched = list(config["rail_lines"]) + list(config["bus_routes"])
    network = get(config, f"/Line/Mode/{CONTEXT_MODES}")
    wanted = watched + [line["id"] for line in network if line["id"] not in watched]
    lines, points = [], {}
    for number, line_id in enumerate(wanted, start=1):
        is_watched = line_id in watched
        paths, name, mode = [], line_id, ""
        for direction in ("outbound", "inbound") if is_watched else ("outbound",):
            time.sleep(pause)
            data = get(config, f"/Line/{line_id}/Route/Sequence/{direction}")
            name, mode = data.get("lineName", name), data.get("mode", mode)
            for line_string in data.get("lineStrings", []):
                for part in json.loads(line_string):
                    if len(part) >= 2:
                        path = thin(part)
                        if path not in paths:
                            paths.append(path)
            for sequence in data.get("stopPointSequences", []):
                for stop in sequence.get("stopPoint", []):
                    point = points.setdefault(stop["id"], {"id": stop["id"], "name": short_station_name(stop["name"]),
                                                           "lat": round(stop["lat"], 5), "lon": round(stop["lon"], 5),
                                                           "lines": []})
                    if line_id not in point["lines"]:
                        point["lines"].append(line_id)
        lines.append({"id": line_id, "name": name, "mode": mode, "watched": is_watched, "paths": paths})
        say(f"  map: {number}/{len(wanted)} {name}")

    # The stops we watch; any not found on a route are looked up on their own
    stops = []
    for stop in cm.watched_stops(config):
        point = points.get(stop["id"])
        if point is None:
            time.sleep(pause)
            found = get(config, f"/StopPoint/{stop['id']}")
            point = {"lat": round(found["lat"], 5), "lon": round(found["lon"], 5), "lines": []}
        stops.append({"id": stop["id"], "name": stop["name"], "type": stop["type"],
                      "lat": point["lat"], "lon": point["lon"], "lines": point["lines"]})
    stations = [point for point in points.values() if not point["id"].startswith("490")]   # 490... = bus stops
    return {"fetched": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "lines": lines, "stations": stations,
            "stops": stops}


def load_map_geometry(config, map_state, refresh=False, say=print):
    """Use the saved shapes if they're recent enough; otherwise fetch them (runs in a background thread)."""
    path = cm.SCRIPT_FOLDER / config["output_folder"] / MAP_FILE_NAME
    if path.exists() and not refresh:
        age_days = (time.time() - path.stat().st_mtime) / 86400
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            with map_state.lock:
                map_state.status, map_state.data = "ready", data
            if age_days < MAP_MAX_AGE_DAYS:
                return
            say("Map shapes are over 30 days old: refreshing them from TfL in the background.")
        except (OSError, ValueError):
            say("The saved map shapes couldn't be read: fetching them again.")
    with map_state.lock:
        if map_state.status != "ready":
            map_state.status = "loading"
    say("Fetching the map shapes from TfL (about a minute, once a month)...")
    try:
        data = fetch_map_geometry(config, say=say)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, path)
        with map_state.lock:
            map_state.status, map_state.data, map_state.message = "ready", data, ""
        say(f"Map shapes saved to {path.name}.")
    except Exception as error:                     # offline, TfL down, or an unexpected answer
        say(f"Couldn't fetch the map shapes: {error!r}")
        with map_state.lock:
            if map_state.status != "ready":
                map_state.status = "failed"
                map_state.message = "Couldn't get the map shapes from TfL. Restart the dashboard to try again."


# =====================================================================================
# 3b. A usual day's busyness (D-46): TfL's typical profile for each station in crowding_stations
# =====================================================================================
# Like the map shapes, this hardly changes, so it's fetched once, saved to output/crowding_typical.json and
# reused for TYPICAL_MAX_AGE_DAYS. The live readings come from the monitor (crowding.csv), not from here.

TYPICAL_FILE_NAME = "crowding_typical.json"
TYPICAL_MAX_AGE_DAYS = 30


def typical_slots(day):
    """One day of TfL's profile -> 96 percentages, one per 15 minutes from midnight (or None if any is missing).

    TfL gives {"timeBand": "07:45-08:00", "percentageOfBaseLine": 0.27}; the start time says which slot it is.
    """
    slots = [None] * 96
    for band in day.get("timeBands") or []:
        hours, minutes = band["timeBand"][:5].split(":")
        index = (int(hours) * 60 + int(minutes)) // 15
        if 0 <= index < 96:
            slots[index] = round(band["percentageOfBaseLine"] * 100, 1)
    return None if None in slots else slots


def fetch_typical_crowding(config, get=tfl_get, pause=MAP_CALL_GAP_SECONDS):
    """One call per station. A station with no profile (Overground and National Rail, checked 2026-12-17) is left out."""
    stations = {}
    for station_id in config["crowding_stations"]:
        time.sleep(pause)
        days = {}
        for day in get(config, f"/Crowding/{station_id}").get("daysOfWeek") or []:
            slots = typical_slots(day)
            if slots and day.get("dayOfWeek") in DAY_CODES:
                days[day["dayOfWeek"]] = slots
        if days:
            stations[station_id] = days
    return {"fetched": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "stations": stations}


def load_typical_crowding(config, typical_state, refresh=False, say=print, fetch=None):
    """Use the saved profile if it's recent and covers the same stations; otherwise fetch it. Never stops the
    dashboard: without it the panel still shows busyness now and since the last check, just not 'usual'."""
    if not config["crowding_stations"]:
        return
    path = cm.SCRIPT_FOLDER / config["output_folder"] / TYPICAL_FILE_NAME
    if path.exists() and not refresh:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            with typical_state.lock:
                typical_state.status, typical_state.data = "ready", data
            fresh = (time.time() - path.stat().st_mtime) / 86400 < TYPICAL_MAX_AGE_DAYS
            if fresh and data.get("asked_for") == list(config["crowding_stations"]):
                return
        except (OSError, ValueError):
            pass
    try:
        data = (fetch or fetch_typical_crowding)(config)
        data["asked_for"] = list(config["crowding_stations"])
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        os.replace(temp, path)
        with typical_state.lock:
            typical_state.status, typical_state.data = "ready", data
        say(f"Usual station busyness saved to {path.name}.")
    except Exception as error:                     # offline, TfL down, or an unexpected answer
        say(f"Couldn't fetch the usual station busyness: {error!r}")
        with typical_state.lock:
            if typical_state.status != "ready":
                typical_state.status = "failed"


def load_reference_data(config, map_state, typical_state, refresh=False):
    """The background job at start-up: the map shapes, then a usual day's busyness."""
    load_map_geometry(config, map_state, refresh)
    load_typical_crowding(config, typical_state, refresh)


# =====================================================================================
# 4. The web server
# =====================================================================================

class DashboardHandler(BaseHTTPRequestHandler):
    config = None             # set by make_server()
    history_folder = None
    map_state = None
    typical_state = None      # a usual day's busyness (D-46); same shape as map_state

    def do_GET(self):
        if not self.host_is_ours():
            self.send_text(403, "This dashboard only answers to its own address.")
            return
        address = urlparse(self.path)
        if address.path == "/api/dashboard":
            self.send_dashboard(parse_qs(address.query))
        elif address.path == "/api/map":
            self.send_map()
        elif address.path in STATIC_FILES:
            name, content_type = STATIC_FILES[address.path]
            self.send_bytes(200, (WEB_FOLDER / name).read_bytes(), content_type)
        else:
            self.send_text(404, "Not found.")

    def do_HEAD(self):
        self.send_text(405, "Only GET is allowed.")

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD     # read-only: nothing can change anything

    def host_is_ours(self):
        """Another website open in the browser can't use this server: its requests carry a different Host.

        (This stops "DNS rebinding", where a site points its own name at 127.0.0.1.)
        """
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def send_dashboard(self, params):
        def first(name, default):
            return params.get(name, [default])[0]
        try:
            zone = ZoneInfo(self.config["timezone"])
            now = datetime.now(zone).replace(tzinfo=None)
            with self.typical_state.lock:
                typical = self.typical_state.data
            data = build_dashboard(read_all_history(self.history_folder), self.config, now,
                                   first("range", "7d"), first("period", "all"), typical)
            self.send_bytes(200, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")
        except Exception as error:                                   # a bug: details in the terminal only
            print(f"Dashboard error: {error!r}")
            self.send_text(500, "Something went wrong reading the history. Details are in the terminal.")

    def send_map(self):
        """The line shapes, or where they've got to ('loading' or 'failed')."""
        with self.map_state.lock:
            answer = {"status": self.map_state.status, "message": self.map_state.message, "map": self.map_state.data}
        self.send_bytes(200, json.dumps(answer, separators=(",", ":")).encode("utf-8"), "application/json; charset=utf-8")

    def send_text(self, status, message):
        self.send_bytes(status, message.encode("utf-8"), "text/plain; charset=utf-8")

    def send_bytes(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        """Keep the terminal quiet: only show problems."""
        if args and str(args[1])[:1] in "45":
            super().log_message(format, *args)


def make_server(config, port, map_state=None, typical_state=None):
    """Start on the first free port from `port` upwards."""
    DashboardHandler.config = config
    DashboardHandler.map_state = map_state or MapState()
    DashboardHandler.typical_state = typical_state or MapState()
    DashboardHandler.history_folder = cm.SCRIPT_FOLDER / config["history_folder"]
    for candidate in range(port, port + PORTS_TO_TRY):
        try:
            return ThreadingHTTPServer((HOST, candidate), DashboardHandler)
        except OSError:
            print(f"Port {candidate} is in use, trying the next one...")
    raise SystemExit(f"No free port between {port} and {port + PORTS_TO_TRY - 1}. Try --port.")


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Show the commute monitor's history in your browser.")
    parser.add_argument("--config", default=str(cm.DEFAULT_CONFIG), help="settings file (default config.json)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port to use (default {DEFAULT_PORT})")
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    parser.add_argument("--refresh-map", action="store_true",
                        help="fetch the map's line shapes and the usual station busyness from TfL again")
    options = parser.parse_args(arguments)
    try:
        config = cm.check_config(cm.load_config(options.config), Path(options.config).name)
    except cm.ConfigError as error:
        print(f"Stopped: {error}")
        return 1
    map_state, typical_state = MapState(), MapState()
    server = make_server(config, options.port, map_state, typical_state)
    threading.Thread(target=load_reference_data, args=(config, map_state, typical_state, options.refresh_map),
                     daemon=True).start()
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"Commute dashboard running at {url}\nReading {DashboardHandler.history_folder}\nPress Ctrl+C to stop.")
    if not options.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
