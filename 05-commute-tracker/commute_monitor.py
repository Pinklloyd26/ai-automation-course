"""
Park Royal Commute Monitor: how is the journey to Bighams HQ running?

Reads Transport for London's open data for the tube, Overground, Elizabeth line, National Rail,
buses and roads around HQ, and turns it into tidy records.

Build stage: workshop Part 4 (business rules). Still to come, as planned in docs/:
  Part 5  settings moved into config.json, with validation and command-line options
  Part 7  logging to automation.log, history files and the report
The Part 2 starting script it grew from is in evidence/part2_starting_script.py.

Run it from this folder:
    python commute_monitor.py
"""
import json
import math
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

# =====================================================================================
# Settings (temporary: these move into config.json in Part 5)
# =====================================================================================

API_ROOT = "https://api.tfl.gov.uk"
USER_AGENT = "ai-automation-course-commute-monitor/1.0"   # says what's calling; nothing personal
TIMEOUT_SECONDS = 10           # give up on a TfL call after this long (review finding 5)
RATE_LIMIT_RETRIES = 2         # if TfL says "too many requests" (429) or is slow, retry this many times...
RATE_LIMIT_WAIT_SECONDS = 2    # ...waiting this long each time

LOCAL_TIME = ZoneInfo("Europe/London")
HQ_LAT, HQ_LON = 51.534084, -0.268441    # NW10 7AW. Only used for distances; never sent anywhere

RAIL_LINES = ["bakerloo", "lioness", "central", "piccadilly", "elizabeth", "mildmay"]
BUS_ROUTES = ["187", "224", "226", "228", "260", "440", "487"]
RAIL_OPERATORS = ["great-western-railway", "chiltern-railways"]
ROADS = ["a40", "a406"]
STATIONS = [
    {"id": "940GZZLUHSN", "name": "Harlesden (Underground)"},
    {"id": "910GHARLSDN", "name": "Harlesden (Overground)"},
    {"id": "940GZZLUNAN", "name": "North Acton"},
    {"id": "940GZZLUPKR", "name": "Park Royal"},
    {"id": "910GWLSDJHL", "name": "Willesden Junction (Overground)"},
    {"id": "910GACTONML", "name": "Acton Main Line"},
]
BUS_STOPS = [
    {"id": "490003652E", "name": "Barretts Green Road (U)"},
    {"id": "490003652S", "name": "Barretts Green Road (W)"},
    {"id": "490004925C", "name": "Central Middlesex Hospital (C)"},
    {"id": "490004925A", "name": "Central Middlesex Hospital (A)"},
]

# Business rules (docs/04_solution_design.md, "Business rules in detail")
GOOD_STATUSES = ["Good Service"]                                       # rule 1
SEVERE_STATUSES = ["Severe Delays", "Part Closure", "Planned Closure",
                   "Suspended", "Part Suspended", "Service Closed"]    # rule 2
ROAD_RADIUS_KM = 5                                                     # rule 3
ARRIVALS_WINDOW_MINUTES = 30                                           # rule 4
ARRIVALS_PER_DIRECTION = 3                                             # rule 4
PEAK_WINDOWS = {"AM peak": ("07:00", "10:00"), "PM peak": ("16:00", "19:00")}   # rule 5


class TflError(Exception):
    """A TfL call that didn't work, with a plain-English message saying why."""


# Problems that didn't stop the run (a stop or road skipped, incomplete data). Shown at the end;
# from Part 7 they're logged as warnings and mark the run "partial".
warnings = []


def warn(message):
    warnings.append(message)
    print(f"   Warning: {message}")


# =====================================================================================
# Talking to TfL
# =====================================================================================

def get_json(path):
    """Call one TfL address and return its reply as Python data.

    Fixes review findings 2, 3 and 5 from the starting script: it has a timeout, checks the
    status code before using the reply, and turns failures into a sentence a person can act on.
    """
    url = API_ROOT + path
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        retries_left = attempt < RATE_LIMIT_RETRIES
        try:
            response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_SECONDS)
        except requests.exceptions.Timeout:
            # Seen in testing: one station took over 10 s once, then answered in 0.1 s. So retry.
            if retries_left:
                print(f"   TfL was slow ({path}); trying again")
                continue
            raise TflError(f"TfL didn't answer within {TIMEOUT_SECONDS} seconds ({path})") from None
        except requests.exceptions.ConnectionError:
            raise TflError("Couldn't reach TfL. Check the internet connection") from None

        if response.status_code == 429 and retries_left:
            print(f"   TfL is busy (429); waiting {RATE_LIMIT_WAIT_SECONDS} s and trying again")
            time.sleep(RATE_LIMIT_WAIT_SECONDS)
            continue
        if response.status_code == 404:
            raise TflError(f"TfL doesn't recognise {path} (404). Check the ID")
        if response.status_code != 200:
            raise TflError(f"TfL replied with an error ({response.status_code}) for {path}")
        try:
            return response.json()
        except ValueError:
            raise TflError(f"TfL's reply for {path} wasn't valid JSON") from None
    raise TflError(f"TfL was still busy after {RATE_LIMIT_RETRIES} retries ({path})")


# =====================================================================================
# Turning TfL's replies into tidy records (column names from the data dictionary in
# docs/04_solution_design.md)
# =====================================================================================

def local_time(utc_text):
    """'2026-12-17T10:11:37Z' (TfL, UTC) -> '2026-12-17T10:11:37' (UK local time). Blank stays blank."""
    if not utc_text:
        return ""
    moment = datetime.fromisoformat(utc_text.replace("Z", "+00:00"))
    return moment.astimezone(LOCAL_TIME).strftime("%Y-%m-%dT%H:%M:%S")


def distance_km(lat, lon):
    """How far a point is from HQ, as the crow flies (the haversine formula), in kilometres."""
    earth_radius_km = 6371.0
    lat1, lat2 = math.radians(HQ_LAT), math.radians(lat)
    lat_change, lon_change = lat2 - lat1, math.radians(lon - HQ_LON)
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
    """One line, route or operator. Keeps ALL its statuses, not just the first (review finding 4).

    Which status counts as the line's overall status (the most serious) is a business rule,
    so it's decided in Part 4. Here we only collect them.
    """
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
        "statuses": statuses,    # kept for Part 4's rules; not a history column
    }


def road_status_record(road):
    """One road's overall status, e.g. A40: Serious."""
    return {
        "road_id": road.get("id", ""),
        "road_name": road.get("displayName", ""),
        "status": road.get("statusSeverity", ""),
        "status_description": road.get("statusSeverityDescription", ""),
    }


def disruption_record(work):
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
        "distance_km": distance_km(latitude, longitude),
        "latitude": latitude,
        "longitude": longitude,
        "start_local": local_time(work.get("startDateTime")),
        "end_local": local_time(work.get("endDateTime")),
        "last_updated_local": local_time(work.get("lastModifiedTime")),
    }


def arrival_record(arrival, stop, stop_type):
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
        "expected_local": local_time(arrival.get("expectedArrival")),
        "seconds_away": seconds,     # for sorting; not a history column
    }


def skip_broken(records_source, make_record, label):
    """Make a record from each item, skipping (and counting) any with missing fields.

    TfL could change its format: a missing field shouldn't crash the whole run (design: TC-26).
    """
    records, skipped = [], 0
    for item in records_source:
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
# Business rules (workshop Part 4). Each takes "now" or its settings as arguments, so
# tests can give it a known time or value and check the answer.
# =====================================================================================

def apply_line_rules(record):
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
        if status["description"] in SEVERE_STATUSES:
            return 0
        if status["description"] not in GOOD_STATUSES:
            return 1
        return 2

    if current:
        worst = min(current, key=seriousness)     # min() keeps TfL's order when two are equally serious
    else:
        worst = {"severity_code": 10, "description": GOOD_STATUSES[0], "reason": ""}

    record.update({
        "status": worst["description"],
        "all_statuses": "; ".join(status["description"] for status in current) or worst["description"],
        "severity_code": worst["severity_code"],
        "disrupted": worst["description"] not in GOOD_STATUSES,
        "severe": worst["description"] in SEVERE_STATUSES,
        "reason": worst["reason"],
        "planned": bool(planned),
        "planned_statuses": "; ".join(status["description"] for status in planned),
    })
    return record


def nearby_road_works(records, now, radius_km=None):
    """Rule 3: road works within the radius of HQ that are active now (no end date = ongoing).

    `now` is a UK local time; TfL's start and end have already been converted to UK local
    time in the same format, so they compare directly.
    """
    radius_km = ROAD_RADIUS_KM if radius_km is None else radius_km
    now_text = now.strftime("%Y-%m-%dT%H:%M:%S")
    return sorted((record for record in records
                   if record["distance_km"] <= radius_km
                   and (not record["start_local"] or record["start_local"] <= now_text)
                   and (not record["end_local"] or now_text <= record["end_local"])),
                  key=lambda record: record["distance_km"])


def arrivals_to_keep(records, window_minutes=None, per_direction=None):
    """Rule 4: only arrivals due within the window, and only the soonest few per stop, line and direction."""
    window_minutes = ARRIVALS_WINDOW_MINUTES if window_minutes is None else window_minutes
    per_direction = ARRIVALS_PER_DIRECTION if per_direction is None else per_direction
    kept, counts = [], {}
    for record in sorted(records, key=lambda record: record["seconds_away"]):
        group = (record["stop_id"], record["line_name"], record["direction"])
        if record["seconds_away"] <= window_minutes * 60 and counts.get(group, 0) < per_direction:
            counts[group] = counts.get(group, 0) + 1
            kept.append(record)
    return kept


def period_of(moment):
    """Rule 5: 'weekend', a peak name from PEAK_WINDOWS, or 'off-peak'. Start included, end excluded."""
    if moment.weekday() >= 5:                     # Saturday is 5, Sunday is 6
        return "weekend"
    clock = moment.strftime("%H:%M")
    for name, (start, end) in PEAK_WINDOWS.items():
        if start <= clock < end:
            return name
    return "off-peak"


def describe_run(now):
    """The tags every history row carries, so Power BI can slice by day, hour and period."""
    return {
        "run_id": now.strftime("%Y%m%d-%H%M%S"),
        "started_local": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "started_utc": now.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": now.strftime("%Y-%m-%d"),
        "day_of_week": now.strftime("%A"),
        "hour": now.hour,
        "period": period_of(now),
    }


# =====================================================================================
# The six feeds
# =====================================================================================

def fetch_rail_lines():
    records = skip_broken(get_json(f"/Line/{','.join(RAIL_LINES)}/Status"), line_record, "rail lines")
    return check_all_returned(records, RAIL_LINES, "rail line")


def fetch_bus_routes():
    records = skip_broken(get_json(f"/Line/{','.join(BUS_ROUTES)}/Status"), line_record, "bus routes")
    return check_all_returned(records, BUS_ROUTES, "bus route")


def fetch_national_rail():
    """TfL only offers all 25 operators at once, so keep the ones we watch."""
    operators = [line for line in get_json("/Line/Mode/national-rail/Status") if line.get("id") in RAIL_OPERATORS]
    records = skip_broken(operators, line_record, "rail operators")
    return check_all_returned(records, RAIL_OPERATORS, "rail operator")


def fetch_road_status():
    """One call per road: TfL fails the whole call if any road in a list is unknown (decision D-15).

    If one road fails, the others still count (NFR-03).
    """
    records = []
    for road in ROADS:
        try:
            records += skip_broken(get_json(f"/Road/{road}/Status"), road_status_record, "roads")
        except TflError as error:
            warn(f"Road {road} skipped: {error}")
    return records


def fetch_road_disruptions():
    return skip_broken(get_json("/Road/all/Disruption"), disruption_record, "road disruptions")


def fetch_arrivals():
    """One call per station or stop. If one fails, the others still count (NFR-03)."""
    records = []
    for stop_type, stops in (("station", STATIONS), ("bus stop", BUS_STOPS)):
        for stop in stops:
            try:
                arrivals = get_json(f"/StopPoint/{stop['id']}/Arrivals")
            except TflError as error:
                warn(f"{stop['name']} skipped: {error}")
                continue
            records += skip_broken(arrivals, lambda item, s=stop, t=stop_type: arrival_record(item, s, t), "arrivals")
    return records


FEEDS = [
    ("Rail lines", fetch_rail_lines),
    ("Bus routes", fetch_bus_routes),
    ("National Rail", fetch_national_rail),
    ("Road status", fetch_road_status),
    ("Road disruptions", fetch_road_disruptions),
    ("Arrivals", fetch_arrivals),
]


# =====================================================================================
# Showing the results (disruption first). Written to commute_report.txt from Part 7.
# =====================================================================================

def show_results(run, lines, road_status, works, works_in_london, arrivals):
    print(f"\nCOMMUTE TO BIGHAMS HQ (NW10 7AW): {run['day_of_week'][:3]} {run['started_local'][8:10]}"
          f" {datetime.fromisoformat(run['started_local']):%b %Y, %H:%M} ({run['period']})")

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
    print(f"   Roads: {len(works)} works within {ROAD_RADIUS_KM} km of HQ "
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

    print(f"\nNEXT DEPARTURES (next {ARRIVALS_WINDOW_MINUTES} minutes, up to {ARRIVALS_PER_DIRECTION} per line and direction)")
    for stop in STATIONS + BUS_STOPS:
        due = [arrival for arrival in arrivals if arrival["stop_id"] == stop["id"]]
        listed = ", ".join(f"{a['line_name']} to {a['destination']} {a['minutes_away']} min" for a in due[:4])
        more = f" (+{len(due) - 4} more)" if len(due) > 4 else ""
        print(f"   {stop['name']:<32} {listed or 'nothing due'}{more}")


def main():
    started = time.monotonic()
    now = datetime.now(LOCAL_TIME)
    run = describe_run(now)
    print(f"Checking TfL for the journey to Bighams HQ (run {run['run_id']})")

    results, failed = {}, []
    for name, fetch in FEEDS:
        try:
            results[name] = fetch()
        except TflError as error:
            failed.append(name)
            print(f"   {name}: {error}. Carrying on with the other feeds")

    # Apply the business rules (Part 4)
    lines = [apply_line_rules(line)
             for name in ("Rail lines", "Bus routes", "National Rail") for line in results.get(name, [])]
    works_in_london = results.get("Road disruptions", [])
    works = nearby_road_works(works_in_london, now)
    arrivals = arrivals_to_keep(results.get("Arrivals", []))

    show_results(run, lines, results.get("Road status", []), works, len(works_in_london), arrivals)
    print(f"\n{len(FEEDS) - len(failed)} of {len(FEEDS)} feeds fetched, {len(warnings)} warnings, "
          f"{time.monotonic() - started:.1f} s. Powered by TfL Open Data.")


if __name__ == "__main__":
    main()
