"""
Business rule tests (workshop Part 4): each rule is given data where the right answer is known.

No TfL calls: the rules are plain functions, so this runs offline in under a second.
Run from the 05-commute-tracker folder:
    python tests/test_rules.py

Test IDs match docs/07_test_plan.md. Exit code 0 means every check passed.
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import commute_monitor as cm  # noqa: E402

LONDON = cm.ZoneInfo("Europe/London")
GOOD = ["Good Service"]
SEVERE = ["Severe Delays", "Part Closure", "Planned Closure", "Suspended", "Part Suspended", "Service Closed"]
PEAKS = {"AM peak": ("07:00", "10:00"), "PM peak": ("16:00", "19:00")}
results = []


def check(test_id, description, passed):
    results.append(passed)
    print(f"{'PASS' if passed else 'FAIL'}  {test_id}  {description}")


def rules(record):
    return cm.apply_line_rules(record, GOOD, SEVERE)


def line(*statuses):
    """A line record as line_record() makes it, with the given (description, is_now) statuses."""
    return {"mode": "tube", "line_id": "central", "line_name": "Central",
            "statuses": [{"severity_code": 0, "description": text, "reason": f"{text} reason", "is_now": now}
                         for text, now in statuses]}


def work(distance, start="2026-12-01T00:00:00", end="2026-12-31T00:00:00", closes=False, ident="w"):
    return {"disruption_id": ident, "distance_km": distance, "start_local": start, "end_local": end,
            "closes_road": closes}


def arrival(stop, line_name, direction, seconds):
    return {"stop_id": stop, "line_name": line_name, "direction": direction, "seconds_away": seconds}


# ----- Rules 1 and 2: disrupted and severe (TC-03, TC-04, TC-05) -----------------------------

r = rules(line(("Good Service", True)))
check("TC-03", "Good Service: not disrupted, not severe", not r["disrupted"] and not r["severe"])

r = rules(line(("Minor Delays", True)))
check("TC-03", "Minor Delays: disrupted, not severe", r["disrupted"] and not r["severe"] and r["status"] == "Minor Delays")

r = rules(line(("Severe Delays", True)))
check("TC-04", "Severe Delays: disrupted and severe", r["disrupted"] and r["severe"])

r = rules(line(("Minor Delays", True), ("Part Closure", True)))
check("TC-05", "Part Closure + Minor Delays: overall status is Part Closure (most serious)",
      r["status"] == "Part Closure" and r["severe"])
check("TC-05", "...and all_statuses lists both", r["all_statuses"] == "Minor Delays; Part Closure")
check("TC-05", "...and the reason is the Part Closure's", r["reason"] == "Part Closure reason")

# ----- D-26: planned (not-now) statuses ------------------------------------------------------

r = rules(line(("Special Service", False)))
check("D-26", "Only a planned status: Good Service now, marked planned",
      r["status"] == "Good Service" and not r["disrupted"] and r["planned"] and r["planned_statuses"] == "Special Service")

r = rules(line(("Minor Delays", True), ("Planned Closure", False)))
check("D-26", "Current Minor Delays + planned closure: disrupted, not severe, closure kept as planned",
      r["status"] == "Minor Delays" and not r["severe"] and r["planned_statuses"] == "Planned Closure")

r = rules(line())
check("D-26", "No statuses at all: Good Service, nothing planned", r["status"] == "Good Service" and not r["planned"])

# ----- Rule 3: nearby, active road works (TC-06, TC-07, TC-08) -------------------------------

now = datetime(2026, 12, 17, 9, 0, tzinfo=LONDON)
works = [work(2.9, ident="near"), work(4.9, ident="edge"), work(5.0, ident="on the line"), work(5.1, ident="far")]
kept = [w["disruption_id"] for w in cm.nearby_road_works(works, now, 5)]
check("TC-06", "Radius 5 km keeps 2.9, 4.9 and 5.0 km; drops 5.1 km", kept == ["near", "edge", "on the line"])
kept = [w["disruption_id"] for w in cm.nearby_road_works(works, now, 3)]
check("TC-06", "Radius 3 km keeps only 2.9 km", kept == ["near"])

works = [work(1, start="2026-12-18T00:00:00", ident="starts tomorrow"),
         work(1, end="2026-12-16T23:59:00", ident="ended yesterday"),
         work(1, end="", ident="no end date"),
         work(1, start="2026-12-17T09:00:00", ident="starts exactly now")]
kept = [w["disruption_id"] for w in cm.nearby_road_works(works, now, 5)]
check("TC-07", "Active now: keeps 'no end date' and 'starts exactly now'; drops future and finished",
      kept == ["no end date", "starts exactly now"])

works = [work(1, closes=True, ident="closure")]
check("TC-08", "Closure flag passes through", cm.nearby_road_works(works, now, 5)[0]["closes_road"] is True)

# ----- Rule 4: arrivals window and per-direction limit (TC-09) --------------------------------

arrivals = [arrival("S", "Bakerloo", "North", seconds) for seconds in (60, 120, 180, 240, 1799, 1800, 1801)]
kept = cm.arrivals_to_keep(arrivals, 30, 10)
check("TC-09", "30-minute window keeps up to 1800 s exactly, drops 1801 s", [a["seconds_away"] for a in kept][-1] == 1800
      and len(kept) == 6)
kept = cm.arrivals_to_keep(arrivals, 30, 3)
check("TC-09", "Limit 3 keeps the soonest 3", [a["seconds_away"] for a in kept] == [60, 120, 180])
arrivals = [arrival("S", "Bakerloo", "North", 60), arrival("S", "Bakerloo", "South", 90),
            arrival("S", "Central", "North", 30), arrival("T", "Bakerloo", "North", 45)]
kept = cm.arrivals_to_keep(arrivals, 30, 1)
check("TC-09", "Limit applies per stop, line and direction separately (4 groups, 1 each)", len(kept) == 4)

# ----- Rule 5: period tags at the boundaries (TC-10) -----------------------------------------

cases = [((2026, 12, 17, 6, 59), "off-peak"), ((2026, 12, 17, 7, 0), "AM peak"),
         ((2026, 12, 17, 9, 59), "AM peak"), ((2026, 12, 17, 10, 0), "off-peak"),
         ((2026, 12, 17, 16, 0), "PM peak"), ((2026, 12, 17, 18, 59), "PM peak"),
         ((2026, 12, 17, 19, 0), "off-peak"), ((2026, 12, 19, 8, 0), "weekend"),
         ((2026, 12, 20, 17, 0), "weekend")]
for parts, expected in cases:
    moment = datetime(*parts, tzinfo=LONDON)
    got = cm.period_of(moment, PEAKS)
    check("TC-10", f"{moment:%a %H:%M} is {expected}", got == expected)

run = cm.describe_run(datetime(2026, 7, 1, 8, 15, tzinfo=LONDON), PEAKS)
check("TC-10", "Run tags in summer: UTC is an hour behind UK time (BST)",
      run["started_utc"] == "2026-07-01T07:15:00Z" and run["period"] == "AM peak" and run["day_of_week"] == "Wednesday")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
