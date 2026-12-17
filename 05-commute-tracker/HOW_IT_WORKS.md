# How it works: the Park Royal Commute Monitor and its dashboard

A plain explanation of the whole project, using the course's terms. For setup and settings, see
[README.md](README.md). For the full design, see the documents in [docs/](docs/).

## The big picture

The question it answers: **"How's the journey to Bighams HQ (Park Royal) running, right now and over time?"**
It covers the Tube, Overground, Elizabeth line, National Rail, buses and nearby roads.

There are two parts. Each has one job.

```
                         ┌──────────────────┐
                         │  TfL Unified API │   free, public, no key
                         │   (JSON data)    │
                         └───────┬──────────┘
          16 API calls (GET)     │     ▲  line shapes for the map
          every 15 minutes       ▼     │  (about once a month)
┌──────────────────────────────────┐   │
│ 1. The automation                │   │
│    commute_monitor.py            │   │
│    reads config.json             │   │
└───────┬──────────────────────────┘   │
        │ writes                       │
        ▼                              │
  output/commute_report.txt            │
  output/history/*.csv  (5 files)      │
  automation.log                       │
        │ reads                        │
        ▼                              │
┌──────────────────────────────────┐   │
│ 2. The dashboard                 │ ──┘
│    dashboard/dashboard_server.py │
│    + web page (web/)             │
└───────┬──────────────────────────┘
        │ http://127.0.0.1:8765  (this PC only)
        ▼
   YOU (browser): six pages, including a live map
```

| Part | What it is | Its job |
|---|---|---|
| 1. The automation | A Python script, driven by `config.json` | Every 15 minutes: fetch TfL data, apply the business rules, write a report, add to the history, and log what it did |
| 2. The dashboard | A small Python web server plus an HTML/CSS/JavaScript page | Show the history in the browser: what's happening now, a live map, and patterns over time |

**The automation collects; the dashboard shows.** They only meet through the history files. The automation
runs fine with the dashboard switched off, and the dashboard can be closed and opened at any time without
losing anything.

---

## Part 1: The API integration (talking to TfL)

**What's an API here?** Transport for London publishes its live data at web addresses (endpoints). Python
sends an HTTP **GET** request to an endpoint, and TfL replies with **JSON**. No key or account is needed.

The endpoints each run uses:

| Endpoint | Gives back | Calls |
|---|---|---|
| `/Line/bakerloo,central,.../Status` | The status of the rail lines we watch | 1 |
| `/Line/187,224,226,.../Status` | The status of the bus routes we watch | 1 |
| `/Line/Mode/national-rail/Status` | Every National Rail operator (we keep GWR and Chiltern) | 1 |
| `/Road/a40/Status`, `/Road/a406/Status` | How TfL rates each main road as a whole | 2 |
| `/Road/all/Disruption` | Every road work in London (about 80) | 1 |
| `/StopPoint/{id}/Arrivals` | The next departures at a station or bus stop | 10 (one per stop) |
| `/Crowding/{id}/Live` | How busy a station is right now (Underground stations only), added by D-46 | 3 (one per station) |
| | **Total per run** | **19** |

**Reading the JSON.** A reply is nested data, read the same way as a Python dictionary:

```python
line["name"]                                        # "Central"
line["lineStatuses"][0]["statusSeverityDescription"]   # "Minor Delays"
line["lineStatuses"][0]["reason"]                   # TfL's explanation, in words
```

**Checking the reply.** Every call checks the **status code** before using the data:

| Code | Meaning | What the code does |
|---|---|---|
| 200 | OK | Use the data |
| 404 | Not found (e.g. a mistyped stop ID) | Warn, skip that stop, carry on with the rest |
| 429 | Too many requests (TfL limits callers without a key) | Wait 2 seconds and try again, up to 2 times |
| No reply | TfL is down, or there's no internet | Mark the run failed, log the error, try again next run |

Other good practice in the calls: a **timeout** (stop waiting after 10 seconds), a **User-Agent** that names
the course project but nothing personal, and a **budget**: a run never makes more than 20 calls, retries
included (decision D-37). The HQ postcode is in the settings for the report, but it's never sent to anyone.

---

## Part 2: The automation (`commute_monitor.py`)

A script that runs from start to finish with no one watching. That's what makes it an automation.
`python commute_monitor.py --every 15` repeats it every 15 minutes; Windows Task Scheduler can do the same.

### What happens on each run

| Step | What happens | Course idea |
|---|---|---|
| 1. Read settings | Load `config.json`: the lines, routes, stations, stops and roads to watch, the radius, the peak times, and so on. Command-line options (e.g. `--road-radius-km 3`) can change one run | Config files, separating settings from code; `argparse` |
| 2. Check settings | Every problem is listed at once, in plain English, before TfL is called. A typo should never produce a half-right report | Validation |
| 3. Fetch | The 19 calls in Part 1. If one stop fails, the rest still count, and the run is marked *partial* | API integration |
| 4. Apply the rules | The five business rules below | Business rules |
| 5. Save | Write the report, and add to the six history files (all six or none, so they always match) | Output |
| 6. Log | Every step goes in `automation.log` with a time and a level: INFO, WARNING or ERROR | Logging |
| 7. Exit code | `0` ok, `2` partial, `1` failed, so a scheduler can tell how it went | Monitoring |

### The five business rules

1. **Disrupted:** a line's status isn't "Good Service".
2. **Severe:** the status is one of the serious ones (Severe Delays, Part Closure, Suspended and so on).
3. **Nearby road works:** within 5 km of HQ (as the crow flies, worked out from latitude and longitude) and
   happening now. Of about 80 across London, usually 6 or 7 pass.
4. **Departures:** due within 30 minutes, at most 3 per stop, line and direction.
5. **Period:** each run is labelled AM peak (07:00–10:00), PM peak (16:00–19:00), off-peak or weekend, so the
   history can be compared by time of day.

Every number above lives in `config.json`, not in the code.

### Settings live in `config.json`, not in the code

```json
"rail_lines": ["bakerloo", "lioness", "central", "piccadilly", "elizabeth", "mildmay"],
"bus_routes": ["187", "224", "226", "228", "260", "440", "487"],
"road_radius_km": 5,
"arrivals_window_minutes": 30,
"peak_windows": {"AM peak": ["07:00", "10:00"], "PM peak": ["16:00", "19:00"]}
```

To watch a different site, copy the file, change the IDs and location, and run with `--config other_site.json`.
Same code, different settings.

### What it writes

| File | What it holds |
|---|---|
| `output/commute_report.txt` | The position right now, in plain English: disruption first, then good service, then the next departures |
| `output/history/*.csv` (5 files) | One row per run, per line, per departure, per road and per road work. They're linked by a `run_id` and kept for 90 days |
| `automation.log` | What each run did, with times |

A real report (shortened):

```
COMMUTE TO BIGHAMS HQ, PARK ROYAL (NW10 7AW): Thu 17 Dec 2026, 10:28 (off-peak)

DISRUPTION
   Central (tube): Minor Delays
   226 (bus): Special Service
   Roads: 7 works within 5 km of HQ (of 82 across London), 0 closing a road

GOOD SERVICE
   Rail: Bakerloo, Elizabeth line, Lioness, Mildmay, Piccadilly
   ...
Run: ok, 16 calls, 0 failed, 0 warnings, 4.4 s. Powered by TfL Open Data.
```

### When things go wrong

The script stops with one clear sentence (no Python traceback), writes an ERROR line to the log, and exits with
code **1**. If TfL can't be reached, the report says **NO DATA** rather than showing old news as if it were
current. If a history file is open in Excel, the run stops and changes nothing, so the files can't be
half-written.

---

## Part 3: The dashboard (`dashboard/`)

### How it runs

`python dashboard/dashboard_server.py` starts a small **web server** on this computer only
(`http://127.0.0.1:8765`) and opens the browser. Leave it running in its own window alongside the monitor.
Stop it with Ctrl+C.

The browser and the server talk through two small API addresses of the dashboard's own, the same way Python
talks to TfL:

| Browser asks | Server does |
|---|---|
| `GET /` | Sends the page (HTML, CSS and JavaScript from `web/`) |
| `GET /api/dashboard?range=7d&period=all` | Reads the six history files, works out every figure, replies with JSON |
| `GET /api/map` | Replies with the shapes of the lines for the map |

The page asks again every minute, so new runs appear by themselves. Nothing needs refreshing by hand.

### The six pages

Each page answers one question, in words first and then a picture.

| Page | The question it answers |
|---|---|
| **Your commute** | Can I get in right now? A map of your lines, the disruptions, next departures and road works on one page. Plus "Getting busier or quieter?": how busy the stations are against the last check and a usual day, and which lines are running better or worse than an hour ago (D-46) |
| **Live map** | What's happening around HQ, at a glance? |
| **Lines** | Which lines let me down, and when? |
| **Buses and waits** | If I go to the stop now, how long will I wait? |
| **Roads** | Is anything on the roads near HQ going to slow me down? |
| **Data health** | Is the automation itself working? |

### The live map

- **Street map underneath:** OpenStreetMap, free with a credit on the map. The browser loads only the
  pictures for the area on screen.
- **Lines on top:** TfL's own route shapes. The dashboard fetches them once (about 40 calls, spaced out),
  saves them and reuses them for 30 days.
- **Colours:** every line and bus route we watch is coloured by its latest status, always with an icon and a
  label as well as a colour. The moving dots flow quickly when service is good and crawl when there are
  problems, and a line with severe problems pulses. Other lines are shown in grey for context.
- **Markers:** road works pins (red if the road is closed), and our stations and stops with a warning badge.
  Point at a stop to see its next departures.

### Making it light on the computer

The first version used a lot of CPU when you zoomed and moved the mouse around. It was redrawing everything
on every tiny movement. So it was measured, changed and measured again (decision D-42):

- While you drag or zoom, the picture is slid as one piece and redrawn only when you stop.
- Only the parts of lines near the window are drawn.
- The animations update a few times a second rather than 60, and there's a switch to turn them off.

Result in the same test: CPU at rest went from about 50% to 9%, and while zooming and hovering from 58% to 19%.

### Why the dashboard is a web page, not Power BI

The first plan was Power BI (decision D-03). It changed mid-build (D-38) because a local web page:

- updates itself, with nothing to build or refresh by hand;
- can have its figures checked by automated tests;
- could show a live, animated map.

The history files are plain CSV, so Power BI or Excel can still read them later.

### Safety

- The server only accepts connections from this computer, and only answers requests that read data.
- The page has a strict security policy: it only runs its own code, and only loads map pictures from
  OpenStreetMap.
- Text from TfL is always shown as text, never run as code.

---

## How AI was used (the course's focus)

- Part 2's first version of the script was **generated by AI on purpose**, as the workshop asks. It was then
  reviewed line by line before being built on.
- Every prompt, what came back and what was changed is recorded in
  [docs/06_ai_development_plan.md](docs/06_ai_development_plan.md).
- AI also suggested test cases. Two of them found real bugs: a line with a missing status would have shown
  as "Good Service" (B7), and settings files saved with a hidden marker at the start were refused (B6).
- Nothing was taken on trust. TfL's replies, the map shapes and the OpenStreetMap usage policy were checked
  against the real sources before being relied on.

---

## Questions you might be asked

**What does the API give you?**
JSON about line status, road status, road works and live departures. Python asks for it with HTTP GET and
reads it like a dictionary.

**Why every 15 minutes?**
That's often enough to build a useful history, and only 19 calls a time: well inside TfL's limit for callers
without a key.

**Where's the logic?**
In the Python script, as five business rules. The dashboard only reads the results, so the rules are tested
in one place.

**How do you change what it watches?**
Edit `config.json`. No code changes. The settings are checked before every run, so a mistake gives a clear
message instead of a wrong report.

**What happens if TfL is down?**
The run is marked failed (exit code 1), the log says why, the report says NO DATA, and the next run tries
again. The dashboard's Data health page shows the gap.

**How was it tested?**
There are 39 test cases, each with its expected result written before it was run, all in
[test_results.txt](test_results.txt). Then `python tests/run_all.py` runs 173 automatic checks in a few
seconds, using known data and a fake TfL. That means no real calls, and the real settings are never touched.

**Is any personal data involved?**
No. It's public transport data. Nothing personal goes to TfL or OpenStreetMap, and the dashboard can only be
opened on this PC.

**Why no Power Automate this time?**
There are no alerts in this project's scope. Alerts (for example, a Teams message when the Central line is
severely delayed) are the obvious next step, in the [improvement plan](docs/13_improvement_plan.md).

**Is it ready for the business?**
It's a demo, written up the way the Change Advisory Board (CAB) would want to see it: change request, risks,
tests, rollback and support notes are all in [docs/](docs/). The improvement plan says what would make it
production-grade, such as running on a server and sharing the dashboard with sign-in.

## Where everything is

```
05-commute-tracker/
├── HOW_IT_WORKS.md          ← this file
├── README.md                ← setup, settings, errors, limitations
├── commute_monitor.py       ← the automation (Parts 1 and 2)
├── config.json              ← every setting
├── dashboard/
│   ├── dashboard_server.py  ← the dashboard's web server (Part 3)
│   └── web/                 ← the page: index.html, style.css, app.js
├── tests/                   ← repeatable tests; run_all.py runs them all
├── test_results.txt         ← every test, expected against actual
├── evidence/                ← saved reports, logs, test runs and screenshots
├── docs/                    ← the design and CAB documents (01 to 15)
├── automation.log           ← what happened on each run (not in git)
└── output/                  ← the report and the history files (not in git)
```

Powered by TfL Open Data.
