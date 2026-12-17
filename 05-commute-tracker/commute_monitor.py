"""
Park Royal Commute Monitor: how is the journey to Bighams HQ running?

Reads Transport for London's open data for the tube, Overground, Elizabeth line, National Rail,
buses and roads around HQ, applies the business rules, and shows the result, disruption first.

Build stage: workshop Part 5 (configuration). Still to come, as planned in docs/:
  Part 7  logging to automation.log, history files and the report file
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
import json
import math
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

SCRIPT_FOLDER = Path(__file__).resolve().parent
DEFAULT_CONFIG = SCRIPT_FOLDER / "config.json"

# How the code talks to TfL. These are how the program works, not business settings, so they stay
# in the code (docs/05_configuration_guide.md, "Configuration or business logic?").
USER_AGENT = "ai-automation-course-commute-monitor/1.0"   # says what's calling; nothing personal
RETRIES = 2              # if TfL says "too many requests" (429) or is slow, retry this many times...
RETRY_WAIT_SECONDS = 2   # ...waiting this long each time

EXIT_OK, EXIT_FAILED, EXIT_PARTIAL = 0, 1, 2


class TflError(Exception):
    """A TfL call that didn't work, with a plain-English message saying why."""


class ConfigError(Exception):
    """config.json can't be used. The message lists every problem found."""


# Problems that didn't stop the run (a stop or road skipped, incomplete data). They make the run
# "partial". From Part 7 they're also logged as warnings.
warnings = []


def warn(message):
    warnings.append(message)
    print(f"   Warning: {message}")


# =====================================================================================
# 1. Configuration (workshop Part 5). Every setting and its valid values are listed in
#    docs/05_configuration_guide.md; check_config() enforces that list.
# =====================================================================================

REQUIRED_SETTINGS = [
    "api_root", "timeout_seconds", "hq_name", "hq_postcode", "hq_location",
    "rail_lines", "bus_routes", "rail_operators", "roads", "stations", "bus_stops",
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
        return json.loads(path.read_text(encoding="utf-8"))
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
        retries_left = attempt < RETRIES
        try:
            response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        except requests.exceptions.Timeout:
            # Seen in testing: one station took over 10 s once, then answered in 0.1 s. So retry (D-24).
            if retries_left:
                print(f"   TfL was slow ({path}); trying again")
                continue
            raise TflError(f"TfL didn't answer within {timeout} seconds ({path})") from None
        except requests.exceptions.ConnectionError:
            raise TflError("Couldn't reach TfL. Check the internet connection") from None

        if response.status_code == 429 and retries_left:
            print(f"   TfL is busy (429); waiting {RETRY_WAIT_SECONDS} s and trying again")
            time.sleep(RETRY_WAIT_SECONDS)
            continue
        if response.status_code == 404:
            raise TflError(f"TfL doesn't recognise {path} (404). Check the ID")
        if response.status_code != 200:
            raise TflError(f"TfL replied with an error ({response.status_code}) for {path}")
        try:
            return response.json()
        except ValueError:
            raise TflError(f"TfL's reply for {path} wasn't valid JSON") from None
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
                for status in line.get("lineStatuses", [])]
    return {
        "mode": line.get("modeName", ""),
        "line_id": line.get("id", ""),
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
    """The tags every history row carries, so Power BI can slice by day, hour and period."""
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
    records = []
    for stop_type, setting in (("station", "stations"), ("bus stop", "bus_stops")):
        for stop in config[setting]:
            try:
                arrivals = get_json(f"/StopPoint/{stop['id']}/Arrivals", config)
            except TflError as error:
                warn(f"{stop['name']} skipped: {error}")
                continue
            records += skip_broken(arrivals, lambda item, s=stop, t=stop_type: arrival_record(item, s, t, zone),
                                   "arrivals")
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
    ]


# =====================================================================================
# 6. Showing the results, disruption first. Written to commute_report.txt from Part 7.
# =====================================================================================

def show_results(config, run, lines, road_status, works, works_in_london, arrivals):
    started = datetime.fromisoformat(run["started_local"])
    print(f"\nCOMMUTE TO {config['hq_name'].upper()} ({config['hq_postcode']}): "
          f"{started:%a %d %b %Y, %H:%M} ({run['period']})")

    disrupted = [line for line in lines if line["disrupted"]]
    print("\nDISRUPTION")
    for line in sorted(disrupted, key=lambda line: not line["severe"]):
        label = "SEVERE: " if line["severe"] else ""
        print(f"   {label}{line['line_name']} ({line['mode']}): {line['status']}")
        if line["reason"]:
            print(f"      {line['reason'][:110]}")
    if not disrupted:
        print("   Good service on every watched line, route and operator")
    closures = [work for work in works if work["closes_road"]]
    print(f"   Roads: {len(works)} works within {config['road_radius_km']:g} km of HQ "
          f"(of {works_in_london} across London), {len(closures)} closing a road")
    for work in works[:5]:
        closure = ", CLOSES THE ROAD" if work["closes_road"] else ""
        print(f"      {work['distance_km']:.1f} km  {work['road']}: {work['severity']} {work['category'].lower()}{closure}")

    print("\nGOOD SERVICE")
    for mode_label, modes in (("Rail", ("tube", "overground", "elizabeth-line")), ("Buses", ("bus",)),
                              ("National Rail", ("national-rail",))):
        names = [line["line_name"] for line in lines if line["mode"] in modes and not line["disrupted"]]
        if names:
            print(f"   {mode_label}: {', '.join(names)}")

    planned = [line for line in lines if line["planned"]]
    if planned:
        print("\nPLANNED (not affecting services now)")
        for line in planned:
            print(f"   {line['line_name']}: {line['planned_statuses']}")

    if road_status:
        print("\nWHOLE-ROAD STATUS (covers the full length of each road, not just near HQ)")
        for road in road_status:
            print(f"   {road['road_name']}: {road['status_description']}")

    print(f"\nNEXT DEPARTURES (next {config['arrivals_window_minutes']} minutes, "
          f"up to {config['arrivals_per_direction']} per line and direction)")
    stops = config["stations"] + config["bus_stops"]
    width = max((len(stop["name"]) for stop in stops), default=0)
    for stop in stops:
        due = [arrival for arrival in arrivals if arrival["stop_id"] == stop["id"]]
        listed = ", ".join(f"{a['line_name']} to {a['destination']} {a['minutes_away']} min" for a in due[:4])
        more = f" (+{len(due) - 4} more)" if len(due) > 4 else ""
        print(f"   {stop['name']:<{width}}  {listed or 'nothing due'}{more}")


# =====================================================================================
# 7. One run, and the main program
# =====================================================================================

def run_once(config):
    """Fetch, apply the rules, show the result. Returns the exit code: 0 ok, 2 partial, 1 failed."""
    started = time.monotonic()
    warnings.clear()
    zone = ZoneInfo(config["timezone"])
    now = datetime.now(zone)
    run = describe_run(now, config["peak_windows"])
    print(f"Checking TfL for the journey to {config['hq_name']} (run {run['run_id']})")

    results, failed = {}, []
    for name, setting, fetch in feeds_for(config, zone):
        if setting and not config[setting]:
            print(f"   {name}: none listed in the config ({setting}), so skipped")
            continue
        try:
            results[name] = fetch()
        except TflError as error:
            failed.append(name)
            print(f"   {name}: {error}. Carrying on with the other feeds")

    lines = [apply_line_rules(line, config["good_statuses"], config["severe_statuses"])
             for name in ("Rail lines", "Bus routes", "National Rail") for line in results.get(name, [])]
    works_in_london = results.get("Road disruptions", [])
    works = nearby_road_works(works_in_london, now, config["road_radius_km"])
    arrivals = arrivals_to_keep(results.get("Arrivals", []), config["arrivals_window_minutes"],
                                config["arrivals_per_direction"])

    if not results:
        print("\nStopped: nothing could be fetched from TfL this run")
        return EXIT_FAILED
    show_results(config, run, lines, results.get("Road status", []), works, len(works_in_london), arrivals)
    status = "partial" if failed or warnings else "ok"
    print(f"\nRun {status}: {len(results)} feeds fetched, {len(failed)} failed, {len(warnings)} warnings, "
          f"{time.monotonic() - started:.1f} s. Powered by TfL Open Data.")
    return EXIT_PARTIAL if status == "partial" else EXIT_OK


def main(arguments=None):
    options = read_options(arguments)
    try:
        config = check_config(apply_overrides(load_config(options.config), options), Path(options.config).name)
        prepare_output_folders(config)
    except ConfigError as error:
        print(f"Stopped: {error}")
        return EXIT_FAILED

    if options.every is None:
        return run_once(config)

    minutes = options.every or config["run_every_minutes"]
    if minutes < 1:
        print("Stopped: --every must be at least 1 minute")
        return EXIT_FAILED
    print(f"Running every {minutes} minutes. Press Ctrl+C to stop.\n")
    try:
        while True:
            next_run = datetime.now() + timedelta(minutes=minutes)   # timed from the start, so runs don't drift
            run_once(config)
            print(f"\nNext run at {next_run:%H:%M}.\n")
            time.sleep(max(0.0, (next_run - datetime.now()).total_seconds()))
    except KeyboardInterrupt:
        print("\nStopped by you (Ctrl+C).")
        return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
