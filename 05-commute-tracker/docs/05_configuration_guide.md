# Configuration guide

Workshop Part 5 and course module 6. **Every setting lives in `config.json`**. Change the file, not the
code. The script checks every setting before calling TfL (NFR-01). A bad value stops the run with a message
naming the setting and what's allowed, an ERROR in the log, and exit code 1.

## Configuration or business logic?

From DG_06: settings that might change go in configuration. How they are *used* stays in code.

| In `config.json` (might change) | In code (the logic) |
|---|---|
| Which lines, routes, roads, stations and stops | How to call TfL and read the reply |
| HQ location | How distance is calculated |
| Radius, arrivals window, limits | How the rules are applied |
| Which statuses count as good or severe | How the most serious status is chosen |
| Peak times | How a time is matched to a period |
| File names and folders, retention | How files are written safely |
| API address, timeout | Retry and error handling |

## Why a configuration file (and not `input()` or only command-line options)?

Using DG_06's decision tree: **no user is present** (it runs every 15 minutes) and **the settings are
reused** every run, so a configuration file is the right choice. Command-line options cover one-off overrides
and scheduling (`--every`). `input()` isn't used: it would block an unattended run.

## Settings

| Setting | Type | Value | Valid values | Checked by |
|---|---|---|---|---|
| `api_root` | text | `https://api.tfl.gov.uk` | Starts with `https://` | Format check |
| `timeout_seconds` | number | `10` | 1–60 | Range |
| `hq_name` | text | `Bighams HQ, Park Royal` | Not blank | Not blank |
| `hq_postcode` | text | `NW10 7AW` | UK postcode format. **Reference only: never sent anywhere** | Format check |
| `hq_location` | object | `{"lat": 51.534084, "lon": -0.268441}` | lat 49–61, lon -9 to 2 (within the UK) | Range |
| `rail_lines` | list of text | `["bakerloo", "lioness", "central", "piccadilly", "elizabeth", "mildmay"]` | Lower-case TfL line IDs; at least 1 | Not empty; TfL confirms each ID (FR-14) |
| `bus_routes` | list of text | `["187", "224", "226", "228", "260", "440", "487"]` | TfL route numbers as text; may be empty (feed skipped) | TfL confirms each ID |
| `rail_operators` | list of text | `["great-western-railway", "chiltern-railways"]` | TfL operator IDs; may be empty | TfL confirms each ID |
| `roads` | list of text | `["a40", "a406"]` | TfL road IDs; may be empty | 404 per road → WARNING |
| `stations` | list of objects | See below | `id` and `name` each not blank | Structure; 404 → WARNING |
| `bus_stops` | list of objects | See below | As stations | As stations |
| `crowding_stations` (D-46) | list of text | `["940GZZLUHSN", "940GZZLUNAN", "940GZZLUPKR"]` | IDs from `stations` whose busyness is checked, 1 TfL call each; may be empty (feed skipped). TfL only has data for Underground stations (checked 2026-12-17) | Each must be in `stations` |
| `road_radius_km` | number | `5` | More than 0, up to 50 | Range |
| `arrivals_window_minutes` | number | `30` | 1–120 | Range |
| `arrivals_per_direction` | whole number | `3` | 1–10 | Range |
| `good_statuses` | list of text | `["Good Service"]` | At least 1 | Not empty |
| `severe_statuses` | list of text | `["Severe Delays", "Part Closure", "Planned Closure", "Suspended", "Part Suspended", "Service Closed"]` | May be empty | Must not overlap `good_statuses` |
| `peak_windows` | object | `{"AM peak": ["07:00", "10:00"], "PM peak": ["16:00", "19:00"]}` | `HH:MM`, start before end, no overlaps | Format and order |
| `timezone` | text | `Europe/London` | A valid time zone name | Loads it |
| `output_folder` | text | `output` | A folder that can be created (relative to the script) | Created and write-tested at the start |
| `history_folder` | text | `output/history` | As above | As above |
| `report_file` | text | `commute_report.txt` | A file name (written to `output_folder`) | Not blank |
| `retention_days` | whole number | `90` | 1–3650 | Range |
| `run_every_minutes` | whole number | `15` | 5–1440. Used by `--every` when no number is given | Range |

### Stations

```json
"stations": [
  {"id": "940GZZLUHSN", "name": "Harlesden (Underground)"},
  {"id": "910GHARLSDN", "name": "Harlesden (Overground)"},
  {"id": "940GZZLUNAN", "name": "North Acton"},
  {"id": "940GZZLUPKR", "name": "Park Royal"},
  {"id": "910GWLSDJHL", "name": "Willesden Junction (Overground)"},
  {"id": "910GACTONML", "name": "Acton Main Line"}
]
```

### Bus stops

```json
"bus_stops": [
  {"id": "490003652E", "name": "Barretts Green Road (U), towards Harlesden"},
  {"id": "490003652S", "name": "Barretts Green Road (W), towards Alperton / Park Royal"},
  {"id": "490004925C", "name": "Central Middlesex Hospital (C), towards Acton"},
  {"id": "490004925A", "name": "Central Middlesex Hospital (A), towards Harlesden"}
]
```

Why these were chosen is in [03_automation_definition.md](03_automation_definition.md) and the decision log.

## Validation messages (examples)

Every problem is reported at once (not one per run), naming the file actually used. These are the real
messages, taken from the tests in `tests/test_config.py` and `evidence/part5_config_errors.txt`:

| Problem | Message |
|---|---|
| File missing | `Stopped: config file not found: no_such_config.json` |
| Not valid JSON | `Stopped: config.json isn't valid JSON (line 3, column 3). Check for a missing comma or quote` |
| Setting missing | `Stopped: config.json is missing these settings: road_radius_km` |
| Out of range | `Stopped: config.json has a problem:` / `- road_radius_km must be more than 0 and up to 50 (it's -1)` |
| Wrong type | `- arrivals_per_direction must be a whole number (it's "three")` |
| Peak window | `- peak_windows "AM peak" must be two HH:MM times, start before end` |
| Several at once | `Stopped: config.json has 3 problems:` followed by one line each |
| Busyness station not watched | `- crowding_stations must be IDs from stations (940GZZLUVIC isn't)` |
| Output folder | `Stopped: couldn't create or write to the output_folder ...\Z:\nowhere. Check the path in the config` |

Every one ends the run with exit code 1, before any TfL call. Empty `bus_routes`, `rail_operators`, `roads`,
`stations`, `bus_stops` or `crowding_stations` are allowed: that feed is skipped with a note.

**Calls per run:** each station in `crowding_stations` adds one TfL call. With the standard config a run plans 19 of 20 (NFR-06), leaving room for one retry. Adding stations, stops, roads or busyness stations eats into that
(the log warns if a config plans more than 20).

## Changing a setting safely

1. Copy `config.json` to `config.backup.json`.
2. Make the change.
3. Run once by hand: `python commute_monitor.py`. Check the report and the last lines of `automation.log`.
4. If it fails, the message names the setting. Fix it, or restore the backup.

To try a setting without changing the file, use a command-line override (e.g. `--road-radius-km 3`), or a
copy with `--config`.

## Finding TfL IDs

| What | How |
|---|---|
| Line IDs | `https://api.tfl.gov.uk/Line/Mode/tube` (or `overground`, `elizabeth-line`, `bus`, `national-rail`) |
| Station or stop IDs | `https://api.tfl.gov.uk/StopPoint/Search/{name}` |
| Bus stops near a place | `https://api.tfl.gov.uk/StopPoint?lat=..&lon=..&stopTypes=NaptanPublicBusCoachTram&radius=500` |
| Road IDs | `https://api.tfl.gov.uk/Road` |
