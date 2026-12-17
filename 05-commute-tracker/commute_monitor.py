"""
Park Royal Commute Monitor: how is the journey to Bighams HQ running?

Reads Transport for London's open data for the tube, Overground, Elizabeth line, National Rail,
buses and roads around HQ, applies the business rules, and shows the result, disruption first.

Each run writes:
  output/commute_report.txt        the position right now, in plain English
  output/history/*.csv             six history files for the dashboard (kept retention_days)
  automation.log                   what happened, with times (adds to the end each run)

Built in the workshop's parts 2 to 8; the README explains how to run, configure and support it.
The Part 2 starting script it grew from is in evidence/part2_starting_script.py.

Run it from this folder:
    python commute_monitor.py                      one run, using config.json
    python commute_monitor.py --every              repeat every run_every_minutes until Ctrl+C
    python commute_monitor.py --every 5            repeat every 5 minutes
    python commute_monitor.py --config other.json  use a different settings file
    python commute_monitor.py --road-radius-km 3 --arrivals-window 10   one-off overrides
Exit codes: 0 ok, 2 partial (something was skipped), 1 failed (bad settings or nothing fetched).
"""
import argparse
import csv
import json
import logging
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

SCRIPT_FOLDER = Path(__file__).resolve().parent
DEFAULT_CONFIG = SCRIPT_FOLDER / "config.json"
LOG_FILE = SCRIPT_FOLDER / "automation.log"   # the course's file name, next to the script

# How the code talks to TfL. These are how the program works, not business settings, so they stay
# in the code (docs/05_configuration_guide.md, "Configuration or business logic?").
USER_AGENT = "ai-automation-course-commute-monitor/1.0"   # says what's calling; nothing personal
RETRIES = 2              # if TfL says "too many requests" (429) or is slow, retry this many times...
RETRY_WAIT_SECONDS = 2   # ...waiting this long each time
MAX_CALLS_PER_RUN = 20   # NFR-06. Retries only use what's left after the planned calls (D-37)

EXIT_OK, EXIT_FAILED, EXIT_PARTIAL = 0, 1, 2
EXIT_CODES = {"ok": EXIT_OK, "partial": EXIT_PARTIAL, "failed": EXIT_FAILED}   # a run's status -> exit code


class TflError(Exception):
    """A TfL call that didn't work, with a plain-English message saying why."""


class ConfigError(Exception):
    """config.json can't be used. The message lists every problem found."""


class OutputError(Exception):
    """A report or history file couldn't be written (e.g. it's open in Excel)."""


def start_logging():
    """Send log messages to automation.log in the course's format (DG_08).

    Each run adds to the end, so the file builds up a history. force=True means calling this
    again (e.g. from the tests, with a different LOG_FILE) starts afresh rather than being ignored.
    """
    logging.basicConfig(
        filename=LOG_FILE,
        encoding="utf-8",
        level=logging.INFO,                                # record INFO and above (INFO, WARNING, ERROR)
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",                       # e.g. 2026-12-17 08:15:02
        force=True,
    )


def say(message, level=logging.INFO):
    """Show a message on screen and record the same words in the log (at INFO unless told otherwise)."""
    print(message)
    logging.log(level, message.strip())


# Problems that didn't stop the run (a stop or road skipped, incomplete data). They make the run
# "partial" and are logged as warnings.
warnings = []

# TfL calls made, failed and answered this run. "made" and "failed" go in runs.csv (NFR-06: no more
# than 20 a run); "answered" tells a run with no network apart from one with some data.
# "retries_left" is this run's retry budget, so retries can't push a run past MAX_CALLS_PER_RUN (D-37), and
# "said_no_retries" makes sure the log mentions a used-up budget only once a run. run_once() resets them all.
calls = {"made": 0, "failed": 0, "answered": 0, "retries_left": RETRIES, "said_no_retries": False}


def warn(message):
    warnings.append(message)
    print(f"   Warning: {message}")
    logging.warning(message)


# =====================================================================================
# 1. Configuration (workshop Part 5). Every setting and its valid values are listed in
#    docs/05_configuration_guide.md; check_config() enforces that list.
# =====================================================================================

REQUIRED_SETTINGS = [
    "api_root", "timeout_seconds", "hq_name", "hq_postcode", "hq_location",
    "rail_lines", "bus_routes", "rail_operators", "roads", "stations", "bus_stops",
    "crowding_stations",
    "road_radius_km", "arrivals_window_minutes", "arrivals_per_direction",
    "good_statuses", "severe_statuses", "peak_windows", "timezone",
    "output_folder", "history_folder", "report_file", "retention_days", "run_every_minutes",
]


def read_options(arguments=None):
    """The command-line options (course module 6: suitable for scheduled, unattended runs)."""
    parser = argparse.ArgumentParser(description="Check how the journey to Bighams HQ is running, using TfL open data.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="settings file to use (default: config.json)")
    parser.add_argument("--every", nargs="?", type=int, const=0, metavar="MINUTES",
                        help="repeat until Ctrl+C, every MINUTES (default: run_every_minutes in the config)")
    parser.add_argument("--road-radius-km", type=float, help="override road_radius_km for this run")
    parser.add_argument("--arrivals-window", type=int, help="override arrivals_window_minutes for this run")
    return parser.parse_args(arguments)


def load_config(path):
    """Read the settings file. Raises ConfigError with a plain-English message if it can't."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        # utf-8-sig also accepts a file saved as "UTF-8 with BOM" (a Notepad option), which plain
        # utf-8 wrongly reports as invalid JSON at line 1, column 1 (B6).
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ConfigError(f"{path.name} isn't valid JSON (line {error.lineno}, column {error.colno}). "
                          "Check for a missing comma or quote") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"couldn't read {path.name}: {error}") from None


def apply_overrides(config, options):
    """Command-line values replace config values for this run only. The file isn't changed."""
    if options.road_radius_km is not None:
        config["road_radius_km"] = options.road_radius_km
    if options.arrivals_window is not None:
        config["arrivals_window_minutes"] = options.arrivals_window
    return config


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_whole_number(value):
    return isinstance(value, int) and not isinstance(value, bool)


def check_config(config, file_name="config.json"):
    """Check every setting before any TfL call (NFR-01). Raises ConfigError listing ALL problems.

    Reporting everything at once saves fixing one problem, re-running, and finding the next.
    """
    if not isinstance(config, dict):
        raise ConfigError(f"{file_name} must be a JSON object ({{ ... }}) of settings")
    missing = [name for name in REQUIRED_SETTINGS if name not in config]
    if missing:
        raise ConfigError(f"{file_name} is missing these settings: {', '.join(missing)}")

    problems = []

    def need(condition, message):
        if not condition:
            problems.append(message)

    def check_range(name, low, high, whole=False, low_included=True):
        value = config[name]
        kind_ok = is_whole_number(value) if whole else is_number(value)
        if not kind_ok:
            problems.append(f"{name} must be a {'whole number' if whole else 'number'} (it's {json.dumps(value)})")
        elif not ((low <= value if low_included else low < value) and value <= high):
            lower = f"at least {low}" if low_included else f"more than {low}"
            problems.append(f"{name} must be {lower} and up to {high} (it's {value})")

    def check_text_list(name, can_be_empty):
        value = config[name]
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            problems.append(f"{name} must be a list of text values, e.g. [\"a\", \"b\"]")
        elif not value and not can_be_empty:
            problems.append(f"{name} needs at least one value")

    def check_stops(name):
        value = config[name]
        need(isinstance(value, list) and all(
            isinstance(stop, dict) and isinstance(stop.get("id"), str) and stop["id"].strip()
            and isinstance(stop.get("name"), str) and stop["name"].strip() for stop in value),
            f'{name} must be a list of {{"id": "...", "name": "..."}} entries')

    need(isinstance(config["api_root"], str) and config["api_root"].startswith("https://"),
         "api_root must be an https:// address")
    check_range("timeout_seconds", 1, 60)
    need(isinstance(config["hq_name"], str) and config["hq_name"].strip(), "hq_name must not be blank")
    need(isinstance(config["hq_postcode"], str)
         and re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}", config["hq_postcode"].strip().upper()),
         "hq_postcode must be a UK postcode, e.g. NW10 7AW")
    location = config["hq_location"]
    if not (isinstance(location, dict) and is_number(location.get("lat")) and is_number(location.get("lon"))):
        problems.append('hq_location must be {"lat": number, "lon": number}')
    else:
        need(49 <= location["lat"] <= 61 and -9 <= location["lon"] <= 2,
             f"hq_location must be in the UK (lat 49 to 61, lon -9 to 2; it's {location['lat']}, {location['lon']})")

    check_text_list("rail_lines", can_be_empty=False)
    for name in ("bus_routes", "rail_operators", "roads"):
        check_text_list(name, can_be_empty=True)
    check_stops("stations")
    check_stops("bus_stops")
    # Station busyness (D-46): only stations already in "stations", so every reading has a name to show.
    check_text_list("crowding_stations", can_be_empty=True)
    if isinstance(config["crowding_stations"], list) and isinstance(config["stations"], list):
        station_ids = {stop.get("id") for stop in config["stations"] if isinstance(stop, dict)}
        unknown = [sid for sid in config["crowding_stations"] if isinstance(sid, str) and sid not in station_ids]
        need(not unknown, f"crowding_stations must be IDs from stations ({', '.join(unknown)} isn't)")

    check_range("road_radius_km", 0, 50, low_included=False)
    check_range("arrivals_window_minutes", 1, 120)
    check_range("arrivals_per_direction", 1, 10, whole=True)
    check_text_list("good_statuses", can_be_empty=False)
    check_text_list("severe_statuses", can_be_empty=True)
    if isinstance(config["good_statuses"], list) and isinstance(config["severe_statuses"], list):
        overlap = set(config["good_statuses"]) & set(config["severe_statuses"])
        need(not overlap, f"good_statuses and severe_statuses can't share a status ({', '.join(sorted(overlap))})")

    windows = config["peak_windows"]
    if not isinstance(windows, dict):
        problems.append('peak_windows must be like {"AM peak": ["07:00", "10:00"]}')
    else:
        spans = []
        for name, times in windows.items():
            ok = (isinstance(times, list) and len(times) == 2
                  and all(isinstance(t, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in times)
                  and times[0] < times[1])
            need(ok, f'peak_windows "{name}" must be two HH:MM times, start before end')
            if ok:
                spans.append((times[0], times[1], name))
        spans.sort()
        for (_, end, first), (start, _, second) in zip(spans, spans[1:]):
            need(start >= end, f'peak_windows "{first}" and "{second}" overlap')

    try:
        ZoneInfo(config["timezone"])
    except (ZoneInfoNotFoundError, TypeError, ValueError):
        problems.append(f"timezone must be a time zone name such as Europe/London (it's {json.dumps(config['timezone'])})")

    for name in ("output_folder", "history_folder", "report_file"):
        need(isinstance(config[name], str) and config[name].strip(), f"{name} must not be blank")
    check_range("retention_days", 1, 3650, whole=True)
    check_range("run_every_minutes", 5, 1440, whole=True)

    if problems:
        raise ConfigError(f"{file_name} has " + ("a problem" if len(problems) == 1 else f"{len(problems)} problems")
                          + ":\n   - " + "\n   - ".join(problems))
    return config


def prepare_output_folders(config):
    """Create the output folders and prove they can be written to, before any TfL call (TC-27)."""
    for name in ("output_folder", "history_folder"):
        folder = SCRIPT_FOLDER / config[name]
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError:
            raise ConfigError(f"couldn't create or write to the {name} {folder}. Check the path in the config") from None


# =====================================================================================
# 2. Talking to TfL
# =====================================================================================

def get_json(path, config):
    """Call one TfL address and return its reply as Python data.

    Fixes review findings 2, 3 and 5 from the starting script: it has a timeout, checks the
    status code before using the reply, and turns failures into a sentence a person can act on.
    """
    url = config["api_root"] + path
    timeout = config["timeout_seconds"]
    for attempt in range(RETRIES + 1):
        # Retry only if this call has retries left AND the run's budget isn't used up (D-37, B8).
        retries_left = attempt < RETRIES and calls["retries_left"] > 0
        if attempt < RETRIES and not retries_left and not calls["said_no_retries"]:
            calls["said_no_retries"] = True           # say it once per run, not for every call
            logging.info(f"Not retrying {path} if it fails: this run's retries are used up "
                         f"(limit {MAX_CALLS_PER_RUN} calls a run)")
        calls["made"] += 1
        try:
            response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        except requests.exceptions.Timeout:
            # Seen in testing: one station took over 10 s once, then answered in 0.1 s. So retry (D-24).
            if retries_left:
                calls["retries_left"] -= 1
                say(f"   TfL was slow ({path}); trying again", logging.WARNING)
                continue
            calls["failed"] += 1
            raise TflError(f"TfL didn't answer within {timeout} seconds ({path})") from None
        except requests.exceptions.ConnectionError:
            calls["failed"] += 1
            raise TflError("Couldn't reach TfL. Check the internet connection") from None

        if response.status_code == 429 and retries_left:
            calls["retries_left"] -= 1
            logging.warning(f"TfL busy (429) on {path}; retrying in {RETRY_WAIT_SECONDS} s")
            print(f"   TfL is busy (429); waiting {RETRY_WAIT_SECONDS} s and trying again")
            time.sleep(RETRY_WAIT_SECONDS)
            continue
        if response.status_code != 200:
            calls["failed"] += 1
            if response.status_code == 404:
                raise TflError(f"TfL doesn't recognise {path} (404). Check the ID")
            if response.status_code == 429:
                raise TflError(f"TfL was still busy after {attempt} retries ({path})")
            raise TflError(f"TfL replied with an error ({response.status_code}) for {path}")
        try:
            data = response.json()
            calls["answered"] += 1
            return data
        except ValueError:
            calls["failed"] += 1
            raise TflError(f"TfL's reply for {path} wasn't valid JSON") from None
    calls["failed"] += 1                          # only reached if the last try was a 429 with retries
    raise TflError(f"TfL was still busy after {RETRIES} retries ({path})")


# =====================================================================================
# 3. Turning TfL's replies into tidy records (workshop Part 3). Column names are from the
#    data dictionary in docs/04_solution_design.md.
# =====================================================================================

def local_time(utc_text, zone):
    """'2026-12-17T10:11:37Z' (TfL, UTC) -> '2026-12-17T10:11:37' (local time). Blank stays blank."""
    if not utc_text:
        return ""
    moment = datetime.fromisoformat(utc_text.replace("Z", "+00:00"))
    return moment.astimezone(zone).strftime("%Y-%m-%dT%H:%M:%S")


def distance_km(lat, lon, hq_location):
    """How far a point is from HQ, as the crow flies (the haversine formula), in kilometres."""
    earth_radius_km = 6371.0
    lat1, lat2 = math.radians(hq_location["lat"]), math.radians(lat)
    lat_change, lon_change = lat2 - lat1, math.radians(lon - hq_location["lon"])
    a = math.sin(lat_change / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(lon_change / 2) ** 2
    return round(2 * earth_radius_km * math.asin(math.sqrt(a)), 2)


def applies_now(status):
    """Does this status apply right now?

    TfL lists planned events too. On 2026-12-17 route 228 showed "Special Service" for a football
    match on 26 December, flagged isNow: false. A status with no validity periods is taken as current.
    """
    periods = status.get("validityPeriods") or []
    return not periods or any(period.get("isNow") for period in periods)


def line_record(line):
    """One line, route or operator, with ALL its statuses (review finding 4). Rules come later."""
    statuses = [{"severity_code": status.get("statusSeverity"),
                 "description": status.get("statusSeverityDescription", "Unknown"),
                 "reason": (status.get("reason") or "").strip(),
                 "is_now": applies_now(status)}
                # line["lineStatuses"], not .get(): if TfL ever drops the field, the line must be
                # skipped with a warning, not shown as Good Service because no status was found (B7).
                for status in line["lineStatuses"]]
    return {
        "mode": line.get("modeName", ""),
        "line_id": line["id"],
        "line_name": line.get("name", ""),
        "all_statuses": "; ".join(status["description"] for status in statuses),
        "statuses": statuses,    # used by the rules; not a history column
    }


def road_status_record(road):
    """One road's overall status, e.g. A40: Serious."""
    return {
        "road_id": road.get("id", ""),
        "road_name": road.get("displayName", ""),
        "status": road.get("statusSeverity", ""),
        "status_description": road.get("statusSeverityDescription", ""),
    }


def disruption_record(work, config, zone):
    """One road disruption. Its map point is '[lon,lat]' (longitude first) in TfL's reply."""
    longitude, latitude = json.loads(work["point"])
    location = work.get("location", "")
    road = re.match(r"\[([^\]]+)\]", location)           # "[A4000] HIGH STREET ..." -> "A4000"
    return {
        "disruption_id": work.get("id", ""),
        "road": road.group(1) if road else ", ".join(work.get("corridorIds", [])).upper(),
        "category": work.get("category", ""),
        "sub_category": work.get("subCategory", ""),
        "severity": work.get("severity", ""),
        "closes_road": bool(work.get("hasClosures")),
        "location": location,
        "distance_km": distance_km(latitude, longitude, config["hq_location"]),
        "latitude": latitude,
        "longitude": longitude,
        "start_local": local_time(work.get("startDateTime"), zone),
        "end_local": local_time(work.get("endDateTime"), zone),
        "last_updated_local": local_time(work.get("lastModifiedTime"), zone),
    }


def arrival_record(arrival, stop, stop_type, zone):
    """One vehicle due at a station or stop."""
    if stop_type == "bus stop":
        direction = f"towards {arrival.get('towards', '?')}"       # e.g. towards Harlesden Or Willesden
    else:
        direction = arrival.get("platformName", "")                 # e.g. Northbound - Platform 2
    destination = arrival.get("destinationName", "")
    for suffix in (" Underground Station", " Rail Station", " DLR Station"):
        destination = destination.replace(suffix, "")
    seconds = arrival.get("timeToStation", 0)
    return {
        "stop_id": stop["id"],
        "stop_name": stop["name"],
        "stop_type": stop_type,
        "mode": arrival.get("modeName", ""),
        "line_name": arrival.get("lineName", ""),
        "direction": direction,
        "destination": destination,
        "minutes_away": seconds // 60,
        "expected_local": local_time(arrival.get("expectedArrival"), zone),
        "seconds_away": seconds,     # for sorting; not a history column
    }


def crowding_record(reply, stop, zone):
    """How busy one station is right now (D-46), from TfL's /Crowding/{id}/Live.

    TfL gives a fraction of its "baseline" (0.14). It's saved as a percentage (14.4) to match the
    typical-day figures the dashboard compares it with. Checked against the live API on 2026-12-17: only
    the Underground stations have data; the others answer dataAvailable: false, which is kept as a blank.
    """
    available = bool(reply["dataAvailable"])
    return {
        "stop_id": stop["id"],
        "stop_name": stop["name"],
        "data_available": available,
        "percent_of_baseline": round(reply["percentageOfBaseline"] * 100, 1) if available else None,
        "measured_local": local_time(reply.get("timeUtc"), zone) if available else "",
    }


def watched_stops(config):
    """Every station and bus stop in the config, in order, each with its type ("station" or "bus stop").

    The arrivals feed, the report and the dashboard all need this same list, so it's made in one place.
    """
    return ([{**stop, "type": "station"} for stop in config["stations"]]
            + [{**stop, "type": "bus stop"} for stop in config["bus_stops"]])


def skip_broken(items, make_record, label):
    """Make a record from each item, skipping (and counting) any with missing fields.

    TfL could change its format: a missing field shouldn't crash the whole run (TC-26).
    """
    records, skipped = [], 0
    for item in items:
        try:
            records.append(make_record(item))
        except (KeyError, TypeError, ValueError):
            skipped += 1
    if skipped:
        warn(f"{skipped} {label} skipped because TfL's data was incomplete")
    return records


def check_all_returned(records, wanted, label):
    """TfL silently leaves out unknown IDs from a list (design issue D1), so check for gaps (FR-14)."""
    returned = {record["line_id"] for record in records}
    for missing in [line_id for line_id in wanted if line_id not in returned]:
        warn(f'TfL didn\'t return {label} "{missing}". Check the ID')
    return records


# =====================================================================================
# 4. Business rules (workshop Part 4). Each takes its settings as arguments, so tests can
#    give it known values and check the answer.
# =====================================================================================

def apply_line_rules(record, good_statuses, severe_statuses):
    """Rules 1 and 2: work out a line's overall status, and whether it's disrupted or severe.

    Only statuses that apply now count (decision D-26). Planned ones, e.g. route 228's
    "Special Service" for a match on 26 December, are kept in `planned_statuses` for the
    dashboard but don't make the line disrupted. A line with nothing current is Good Service.
    When several statuses apply at once, the most serious wins: severe, then other disruption,
    then good. Every current status is still listed in `all_statuses`.
    """
    current = [status for status in record["statuses"] if status["is_now"]]
    planned = [status for status in record["statuses"] if not status["is_now"]]

    def seriousness(status):
        if status["description"] in severe_statuses:
            return 0
        if status["description"] not in good_statuses:
            return 1
        return 2

    if current:
        worst = min(current, key=seriousness)     # min() keeps TfL's order when two are equally serious
    else:
        worst = {"severity_code": 10, "description": good_statuses[0], "reason": ""}

    record.update({
        "status": worst["description"],
        "all_statuses": "; ".join(status["description"] for status in current) or worst["description"],
        "severity_code": worst["severity_code"],
        "disrupted": worst["description"] not in good_statuses,
        "severe": worst["description"] in severe_statuses,
        "reason": worst["reason"],
        "planned": bool(planned),
        "planned_statuses": "; ".join(status["description"] for status in planned),
    })
    return record


def nearby_road_works(records, now, radius_km):
    """Rule 3: road works within the radius of HQ that are active now (no end date = ongoing).

    `now` is local time; TfL's start and end have already been converted to local time in the
    same format, so they compare directly.
    """
    now_text = now.strftime("%Y-%m-%dT%H:%M:%S")
    return sorted((record for record in records
                   if record["distance_km"] <= radius_km
                   and (not record["start_local"] or record["start_local"] <= now_text)
                   and (not record["end_local"] or now_text <= record["end_local"])),
                  key=lambda record: record["distance_km"])


def arrivals_to_keep(records, window_minutes, per_direction):
    """Rule 4: only arrivals due within the window, and only the soonest few per stop, line and direction."""
    kept, counts = [], {}
    for record in sorted(records, key=lambda record: record["seconds_away"]):
        group = (record["stop_id"], record["line_name"], record["direction"])
        if record["seconds_away"] <= window_minutes * 60 and counts.get(group, 0) < per_direction:
            counts[group] = counts.get(group, 0) + 1
            kept.append(record)
    return kept


def period_of(moment, peak_windows):
    """Rule 5: 'weekend', a peak name from peak_windows, or 'off-peak'. Start included, end excluded."""
    if moment.weekday() >= 5:                     # Saturday is 5, Sunday is 6
        return "weekend"
    clock = moment.strftime("%H:%M")
    for name, (start, end) in peak_windows.items():
        if start <= clock < end:
            return name
    return "off-peak"


def describe_run(now, peak_windows):
    """The tags every history row carries, so the dashboard can slice by day, hour and period."""
    return {
        "run_id": now.strftime("%Y%m%d-%H%M%S"),
        "started_local": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "started_utc": now.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": now.strftime("%Y-%m-%d"),
        "day_of_week": now.strftime("%A"),
        "hour": now.hour,
        "period": period_of(now, peak_windows),
    }


# =====================================================================================
# 5. The six feeds. Each returns its records; an empty list in the config skips the feed.
# =====================================================================================

def fetch_line_status(config, setting, label):
    """Rail lines or bus routes: one call for the whole list, then check nothing went missing."""
    wanted = config[setting]
    records = skip_broken(get_json(f"/Line/{','.join(wanted)}/Status", config), line_record, f"{label}s")
    return check_all_returned(records, wanted, label)


def fetch_national_rail(config):
    """TfL only offers all 25 operators at once, so keep the ones we watch."""
    wanted = config["rail_operators"]
    operators = [line for line in get_json("/Line/Mode/national-rail/Status", config) if line.get("id") in wanted]
    return check_all_returned(skip_broken(operators, line_record, "rail operators"), wanted, "rail operator")


def fetch_road_status(config):
    """One call per road: TfL fails the whole call if any road in a list is unknown (D-15).

    If one road fails, the others still count (NFR-03).
    """
    records = []
    for road in config["roads"]:
        try:
            records += skip_broken(get_json(f"/Road/{road}/Status", config), road_status_record, "roads")
        except TflError as error:
            warn(f"Road {road} skipped: {error}")
    return records


def fetch_road_disruptions(config, zone):
    return skip_broken(get_json("/Road/all/Disruption", config),
                       lambda work: disruption_record(work, config, zone), "road disruptions")


def fetch_arrivals(config, zone):
    """One call per station or stop. If one fails, the others still count (NFR-03)."""
    records, answered = [], 0
    stops = watched_stops(config)
    for stop in stops:
        try:
            arrivals = get_json(f"/StopPoint/{stop['id']}/Arrivals", config)
        except TflError as error:
            warn(f"{stop['name']} skipped: {error}")
            continue
        records += skip_broken(arrivals, lambda item, s=stop: arrival_record(item, s, s["type"], zone), "arrivals")
        answered += 1
    logging.info(f"Arrivals fetched from {answered} of {len(stops)} stations and stops")
    return records


def fetch_crowding(config, zone):
    """How busy each station in crowding_stations is (D-46). One call each; one failing doesn't stop the rest."""
    names = {stop["id"]: stop["name"] for stop in config["stations"]}
    records = []
    for station_id in config["crowding_stations"]:
        stop = {"id": station_id, "name": names[station_id]}
        try:
            reply = get_json(f"/Crowding/{station_id}/Live", config)
        except TflError as error:
            warn(f"Busyness for {stop['name']} skipped: {error}")
            continue
        records += skip_broken([reply], lambda item, s=stop: crowding_record(item, s, zone), "busyness readings")
    return records


def feeds_for(config, zone):
    """(name, setting it depends on, how to fetch it) for each feed."""
    return [
        ("Rail lines", "rail_lines", lambda: fetch_line_status(config, "rail_lines", "rail line")),
        ("Bus routes", "bus_routes", lambda: fetch_line_status(config, "bus_routes", "bus route")),
        ("National Rail", "rail_operators", lambda: fetch_national_rail(config)),
        ("Road status", "roads", lambda: fetch_road_status(config)),
        ("Road disruptions", None, lambda: fetch_road_disruptions(config, zone)),
        ("Arrivals", None, lambda: fetch_arrivals(config, zone)),
        ("Station busyness", "crowding_stations", lambda: fetch_crowding(config, zone)),
    ]


# =====================================================================================
# 6. The report, disruption first (docs/04_solution_design.md, "The report"). It's shown on
#    screen and saved as output/commute_report.txt.
# =====================================================================================

def report_heading(config, run):
    """The report's first line, e.g. COMMUTE TO BIGHAMS HQ, PARK ROYAL (NW10 7AW): Thu 17 Dec 2026, 10:28 (off-peak)."""
    started = datetime.fromisoformat(run["started_local"])
    return (f"COMMUTE TO {config['hq_name'].upper()} ({config['hq_postcode']}): "
            f"{started:%a %d %b %Y, %H:%M} ({run['period']})")


def build_report(config, run, lines, road_status, works, works_in_london, arrivals, summary, crowding=()):
    """The report as text. Nothing is printed here, so the same text goes to screen and file."""
    out = [report_heading(config, run)]

    disrupted = [line for line in lines if line["disrupted"]]
    out.append("\nDISRUPTION")
    for line in sorted(disrupted, key=lambda line: not line["severe"]):
        label = "SEVERE: " if line["severe"] else ""
        out.append(f"   {label}{line['line_name']} ({line['mode']}): {line['status']}")
        if line["reason"]:
            out.append(f"      {line['reason'][:110]}")
    if not disrupted:
        out.append("   Good service on every watched line, route and operator")
    closures = [work for work in works if work["closes_road"]]
    if works:
        out.append(f"   Roads: {len(works)} works within {config['road_radius_km']:g} km of HQ "
                   f"(of {works_in_london} across London), {len(closures)} closing a road")
    else:
        out.append(f"   Roads: no road works within {config['road_radius_km']:g} km of HQ "
                   f"({works_in_london} across London)")
    for work in works[:5]:
        closure = ", CLOSES THE ROAD" if work["closes_road"] else ""
        out.append(f"      {work['distance_km']:.1f} km  {work['road']}: {work['severity']} "
                   f"{work['category'].lower()}{closure}")

    out.append("\nGOOD SERVICE")
    for mode_label, modes in (("Rail", ("tube", "overground", "elizabeth-line")), ("Buses", ("bus",)),
                              ("National Rail", ("national-rail",))):
        names = [line["line_name"] for line in lines if line["mode"] in modes and not line["disrupted"]]
        if names:
            out.append(f"   {mode_label}: {', '.join(names)}")

    planned = [line for line in lines if line["planned"]]
    if planned:
        out.append("\nPLANNED (not affecting services now)")
        for line in planned:
            out.append(f"   {line['line_name']}: {line['planned_statuses']}")

    if road_status:
        out.append("\nWHOLE-ROAD STATUS (covers the full length of each road, not just near HQ)")
        for road in road_status:
            out.append(f"   {road['road_name']}: {road['status_description']}")

    if crowding:
        out.append("\nSTATION BUSYNESS (TfL live, as a % of TfL's baseline; the dashboard compares it with a usual day)")
        for reading in crowding:
            figure = f"{reading['percent_of_baseline']:g}%" if reading["data_available"] else "no live data from TfL"
            out.append(f"   {reading['stop_name']}: {figure}")

    out.append(f"\nNEXT DEPARTURES (next {config['arrivals_window_minutes']} minutes, "
               f"up to {config['arrivals_per_direction']} per line and direction)")
    stops = watched_stops(config)
    width = max((len(stop["name"]) for stop in stops), default=0)
    for stop in stops:
        due = [arrival for arrival in arrivals if arrival["stop_id"] == stop["id"]]
        listed = ", ".join(f"{a['line_name']} to {a['destination']} {a['minutes_away']} min" for a in due[:4])
        more = f" (+{len(due) - 4} more)" if len(due) > 4 else ""
        out.append(f"   {stop['name']:<{width}}  {listed or 'nothing due'}{more}")

    out.append(f"\n{summary}")
    return "\n".join(out) + "\n"


def failed_report(config, run, summary):
    """When nothing could be fetched, say so, rather than leave an old report that looks current."""
    return (f"{report_heading(config, run)}\n\n"
            f"NO DATA: nothing could be fetched from TfL this run. Details are in automation.log.\n\n"
            f"{summary}\n")


# =====================================================================================
# 7. Saving: the five history files for the dashboard and the report (workshop Part 7).
#    Columns and order are the data dictionary in docs/04_solution_design.md. crowding.csv was added by D-46;
#    an existing history folder just gains it on the next run.
# =====================================================================================

HISTORY_COLUMNS = {
    "runs.csv": ["run_id", "started_local", "started_utc", "date", "day_of_week", "hour", "period", "status",
                 "calls_made", "calls_failed", "warnings", "duration_seconds", "lines_disrupted",
                 "lines_severe", "road_works_nearby", "road_closures_nearby", "arrivals_recorded"],
    "line_status.csv": ["run_id", "mode", "line_id", "line_name", "status", "all_statuses", "severity_code",
                        "disrupted", "severe", "reason", "planned", "planned_statuses"],
    "arrivals.csv": ["run_id", "stop_id", "stop_name", "stop_type", "mode", "line_name", "direction",
                     "destination", "minutes_away", "expected_local"],
    "road_status.csv": ["run_id", "road_id", "road_name", "status", "status_description"],
    "road_disruptions.csv": ["run_id", "disruption_id", "road", "category", "sub_category", "severity",
                             "closes_road", "location", "distance_km", "latitude", "longitude",
                             "start_local", "end_local", "last_updated_local"],
    "crowding.csv": ["run_id", "stop_id", "stop_name", "data_available", "percent_of_baseline", "measured_local"],  # D-46
}

# "utf-8-sig" is UTF-8 with a marker at the start. The web dashboard reads it as normal UTF-8, and it stops
# Excel showing characters such as "–" in TfL's reasons as garbage (D-32).
CSV_ENCODING = "utf-8-sig"


def csv_value(value):
    """Python values -> the data dictionary's text: True -> 'true', None -> ''."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else value


def locked_message(path):
    return f"{path.name} is open in another program (Excel?). Close it and run again"


def check_not_locked(path):
    """Excel locks a CSV it has open. Find that out BEFORE changing anything (NFR-08)."""
    if path.exists():
        try:
            with open(path, "r+b"):
                pass
        except PermissionError:
            raise OutputError(locked_message(path)) from None


def read_history(path, columns):
    """The rows already in a history file. Its header must match, so the dashboard never sees mixed columns."""
    if not path.exists():
        return []
    with open(path, newline="", encoding=CSV_ENCODING) as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:          # an empty file: start it afresh
            return []
        if reader.fieldnames != columns:
            raise OutputError(f"{path.name} has different columns from the ones this script writes. "
                              f"Move it out of {path.parent.name} and run again (a new one will be started)")
        return list(reader)


def save_history(folder, rows_by_file, cutoff_run_id):
    """Add this run's rows to the six history files and drop rows older than the retention period.

    All or nothing: every file is checked, then every new version is written to a .tmp file, and
    only then are they swapped in. If anything goes wrong first, every history file is left as it was.
    Returns (rows added, old rows removed).
    """
    paths = {name: folder / name for name in HISTORY_COLUMNS}
    for path in paths.values():
        check_not_locked(path)

    added = removed = 0
    temps = []
    try:
        for name, columns in HISTORY_COLUMNS.items():
            old_rows = read_history(paths[name], columns)
            # run_id is the start time as YYYYMMDD-HHMMSS, so comparing the text compares the times.
            kept = [row for row in old_rows if row["run_id"] >= cutoff_run_id]
            new_rows = [{key: csv_value(value) for key, value in row.items()}
                        for row in rows_by_file.get(name, [])]
            removed += len(old_rows) - len(kept)
            added += len(new_rows)
            temp = paths[name].with_name(paths[name].name + ".tmp")
            temps.append(temp)
            with open(temp, "w", newline="", encoding=CSV_ENCODING) as file:
                writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")  # skip working fields
                writer.writeheader()
                writer.writerows(kept + new_rows)
        for temp in temps:
            path = temp.with_suffix("")               # runs.csv.tmp -> runs.csv
            try:
                os.replace(temp, path)                # the swap: one step, so a file is never half-written
            except PermissionError:
                raise OutputError(locked_message(path)) from None
    finally:
        for temp in temps:                            # tidy up any .tmp files a failure left behind
            temp.unlink(missing_ok=True)
    return added, removed


def write_report(path, text):
    """Save the report the same safe way: write a .tmp file, then swap it in."""
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    try:
        os.replace(temp, path)
    except PermissionError:
        temp.unlink(missing_ok=True)
        raise OutputError(locked_message(path)) from None


def history_rows(run_row, lines, road_status, works, arrivals, crowding=()):
    """This run's rows for each history file. Every row carries run_id, which links the files."""
    run_id = {"run_id": run_row["run_id"]}
    return {
        "runs.csv": [run_row],
        "line_status.csv": [{**run_id, **line} for line in lines],
        "arrivals.csv": [{**run_id, **arrival} for arrival in arrivals],
        "road_status.csv": [{**run_id, **road} for road in road_status],
        "road_disruptions.csv": [{**run_id, **work} for work in works],
        "crowding.csv": [{**run_id, **reading} for reading in crowding],
    }


# =====================================================================================
# 8. One run, and the main program
# =====================================================================================

LINE_FEEDS = ("Rail lines", "Bus routes", "National Rail")


def planned_calls(config):
    """How many TfL calls a run makes if nothing needs retrying (19 with the standard config).

    One each for rail lines, bus routes and National Rail (if any are listed), one per road, one
    for road disruptions, one per station and bus stop, and one per station in crowding_stations (D-46).
    docs/04_solution_design.md, "TfL calls per run".
    """
    return (sum(1 for setting in ("rail_lines", "bus_routes", "rail_operators") if config[setting])
            + len(config["roads"]) + 1 + len(watched_stops(config)) + len(config["crowding_stations"]))


def fetch_feeds(config, zone):
    """Call every feed. Returns (results by feed name, names of feeds that failed).

    An empty list in the config skips its feed. A feed that fails doesn't stop the others (NFR-03).
    """
    results, failed = {}, []
    for name, setting, fetch in feeds_for(config, zone):
        if setting and not config[setting]:
            say(f"   {name}: none listed in the config ({setting}), so skipped")
            continue
        try:
            results[name] = fetch()
        except TflError as error:
            failed.append(name)
            print(f"   {name}: {error}. Carrying on with the other feeds")
            logging.error(f"{name} failed: {error}")
    return results, failed


def apply_rules(results, config, now):
    """Apply business rules 1 to 4 to what was fetched, with one log line per feed (EG_02 2.8).

    Returns (lines, road status, nearby road works, every road work in London, arrivals kept, busyness).
    """
    lines = []
    for name in LINE_FEEDS:
        if name in results:
            group = [apply_line_rules(line, config["good_statuses"], config["severe_statuses"])
                     for line in results[name]]
            disrupted = [f"{line['line_name']}: {line['status']}" for line in group if line["disrupted"]]
            detail = f" ({', '.join(disrupted)})" if disrupted else ""
            logging.info(f"{name}: {len(group)} checked, {len(disrupted)} disrupted{detail}")
            lines += group

    road_status = results.get("Road status", [])
    if "Road status" in results:
        logging.info("Road status: " + (", ".join(f"{road['road_name']} {road['status']}" for road in road_status)
                                        or "none returned"))

    works_in_london = results.get("Road disruptions", [])
    works = nearby_road_works(works_in_london, now, config["road_radius_km"])
    if "Road disruptions" in results:
        logging.info(f"Road works: {len(works_in_london)} across London, {len(works)} within "
                     f"{config['road_radius_km']:g} km, {sum(work['closes_road'] for work in works)} closing a road")

    all_arrivals = results.get("Arrivals", [])
    arrivals = arrivals_to_keep(all_arrivals, config["arrivals_window_minutes"], config["arrivals_per_direction"])
    if "Arrivals" in results:
        logging.info(f"Arrivals: {len(arrivals)} kept of {len(all_arrivals)} due")

    crowding = results.get("Station busyness", [])
    if "Station busyness" in results:
        logging.info("Station busyness: " + (", ".join(
            f"{reading['stop_name']} {reading['percent_of_baseline']:g}%" if reading["data_available"]
            else f"{reading['stop_name']} no data" for reading in crowding) or "none returned"))
    return lines, road_status, works, works_in_london, arrivals, crowding


def save_outputs(config, now, run_row, lines, road_status, works, arrivals, report, crowding=()):
    """Save the history and the report. Returns False if a file couldn't be written (the run then fails)."""
    retention_cutoff = (now - timedelta(days=config["retention_days"])).strftime("%Y%m%d-%H%M%S")
    report_name = (Path(config["output_folder"]) / config["report_file"]).as_posix()
    try:
        added, removed = save_history(SCRIPT_FOLDER / config["history_folder"],
                                      history_rows(run_row, lines, road_status, works, arrivals, crowding),
                                      retention_cutoff)
        say(f"History updated: {len(HISTORY_COLUMNS)} files, {added} rows added, {removed} old rows removed")
        write_report(SCRIPT_FOLDER / config["output_folder"] / config["report_file"], report)
        say(f"Report written to {report_name}")
        return True
    except OutputError as error:
        print(f"\nStopped: {error}")
        logging.error(str(error))
        return False


def run_once(config):
    """One run: fetch, apply the rules, report, save. Returns the exit code: 0 ok, 2 partial, 1 failed."""
    started = time.monotonic()
    warnings.clear()
    planned = planned_calls(config)
    calls.update(made=0, failed=0, answered=0, retries_left=max(0, MAX_CALLS_PER_RUN - planned),
                 said_no_retries=False)
    if planned > MAX_CALLS_PER_RUN:
        logging.warning(f"The config plans {planned} TfL calls a run, more than the {MAX_CALLS_PER_RUN} "
                        f"allowed (NFR-06). Fewer stations, stops or roads would fix it")
    zone = ZoneInfo(config["timezone"])
    now = datetime.now(zone)
    run = describe_run(now, config["peak_windows"])
    print(f"Checking TfL for the journey to {config['hq_name']} (run {run['run_id']})")
    logging.info(f"Run started (run {run['run_id']}, {run['period']})")

    results, failed = fetch_feeds(config, zone)
    lines, road_status, works, works_in_london, arrivals, crowding = apply_rules(results, config, now)

    # Roads and stops are fetched one at a time and a failure there is only a warning, so with no
    # network every feed "succeeds" with nothing in it. What counts is whether TfL answered at all.
    got_data = calls["answered"] > 0
    if not got_data:
        say("\nNothing could be fetched from TfL this run", logging.ERROR)
    status = "failed" if not got_data else "partial" if failed or warnings else "ok"
    duration = round(time.monotonic() - started, 1)
    summary = (f"Run: {status}, {calls['made']} calls, {calls['failed']} failed, {len(warnings)} warnings, "
               f"{duration} s. Powered by TfL Open Data.")
    run_row = {**run, "status": status, "calls_made": calls["made"], "calls_failed": calls["failed"],
               "warnings": len(warnings), "duration_seconds": duration,
               "lines_disrupted": sum(line["disrupted"] for line in lines),
               "lines_severe": sum(line["severe"] for line in lines),
               "road_works_nearby": len(works),
               "road_closures_nearby": sum(work["closes_road"] for work in works),
               "arrivals_recorded": len(arrivals)}

    if got_data:
        report = build_report(config, run, lines, road_status, works, len(works_in_london), arrivals, summary,
                              crowding)
        print("\n" + report)
    else:
        report = failed_report(config, run, summary)

    # Save. A failed run still gets its runs.csv row, so monitoring can see it.
    if not save_outputs(config, now, run_row, lines, road_status, works, arrivals, report, crowding):
        status = "failed"

    finish = (f"Run completed: {status}, {calls['made']} calls, {calls['failed']} failed, "
              f"{len(warnings)} warnings, {time.monotonic() - started:.1f} s")
    log_at_level = {"ok": logging.INFO, "partial": logging.WARNING, "failed": logging.ERROR}[status]
    say(f"\n{finish}", log_at_level)
    return EXIT_CODES[status]


def describe_watch_list(config):
    """The 'selection' log line (the workshop's 'league selected')."""
    return (f"Watching {len(config['rail_lines'])} rail lines, {len(config['bus_routes'])} bus routes, "
            f"{len(config['rail_operators'])} operators, {len(config['roads'])} roads, "
            f"{len(config['stations'])} stations, {len(config['bus_stops'])} bus stops near {config['hq_postcode']}, "
            f"busyness at {len(config['crowding_stations'])} stations")


def run_main(arguments=None):
    options = read_options(arguments)
    config_name = Path(options.config).name
    logging.info("Script started" + (" (repeating with --every)" if options.every is not None else ""))
    try:
        config = check_config(apply_overrides(load_config(options.config), options), config_name)
        prepare_output_folders(config)
    except ConfigError as error:
        print(f"Stopped: {error}")
        # One log entry per line, so every problem in the list is easy to find in the log.
        first, *problems = str(error).splitlines()
        logging.error(f"Stopped: {first}")
        for problem in problems:
            logging.error(f"   {problem.strip()}")
        return EXIT_FAILED
    logging.info(f"Configuration loaded from {config_name}")
    logging.info(describe_watch_list(config))

    if options.every is None:
        code = run_once(config)
        logging.info(f"Script completed (exit code {code})")
        return code

    minutes = options.every or config["run_every_minutes"]
    if minutes < 1:
        say("Stopped: --every must be at least 1 minute", logging.ERROR)
        return EXIT_FAILED
    print(f"Running every {minutes} minutes. Press Ctrl+C to stop.\n")
    logging.info(f"Running every {minutes} minutes")
    runs = 0
    try:
        while True:
            next_run = datetime.now() + timedelta(minutes=minutes)   # timed from the start, so runs don't drift
            run_once(config)
            runs += 1
            print(f"\nNext run at {next_run:%H:%M}.\n")
            time.sleep(max(0.0, (next_run - datetime.now()).total_seconds()))
    except KeyboardInterrupt:
        print("\nStopped by you (Ctrl+C).")
        logging.info(f"Script completed: stopped by you (Ctrl+C) after {runs} runs")
        return EXIT_OK


def main(arguments=None):
    """Start logging, then run. A bug is logged in full for support; the person sees one sentence."""
    # When output goes to a file (e.g. Task Scheduler), Windows Python writes in an old code page and
    # crashes on characters TfL sometimes uses, such as "→". UTF-8 avoids that (B5).
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    start_logging()
    try:
        return run_main(arguments)
    except Exception:
        logging.exception("Unexpected error")      # writes the full traceback to automation.log
        print("Something unexpected went wrong. Details are in automation.log")
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
