# Dashboard specification (local web dashboard)

A small web page on the owner's PC that reads the five history files and shows them as six pages. It
replaced the planned Power BI dashboard (D-38); the live map was added at the owner's request (D-39), with a
street map underneath (D-40). The owner's review led to the pages being redesigned around plain questions (D-41).

- **Server:** `dashboard/dashboard_server.py`: Python standard library plus `requests` (for the map shapes only).
- **Page:** `dashboard/web/index.html`, `style.css`, `app.js`: plain HTML, CSS and JavaScript, no frameworks.
- **Run it:** from `05-commute-tracker`, `python dashboard/dashboard_server.py`. It opens
  `http://127.0.0.1:8765/` in the browser. Leave the monitor running (`--every 15`) in another window; the
  page fetches fresh figures every minute.

## Data

| Source | Used for |
|---|---|
| `output/history/*.csv` (the five history files) | Every page. Read on each request; never changed |
| The latest run in `runs.csv` and its rows | Your commute page and the live map's colours, warnings and departures |
| `output/map_geometry.json` | The map's line shapes and stop positions. Fetched from TfL the first time (about 40 calls, spaced over about a minute), then reused for 30 days. `--refresh-map` fetches it again |

The figures are worked out in Python (`build_dashboard()`), so they can be tested without a browser.

## Measures

| Measure | Definition |
|---|---|
| Latest check | Most recent `started_local`, and minutes since it |
| % good service | Line rows where `disrupted` is false ÷ all line rows |
| Disrupted / severe | Count of line rows where `disrupted` / `severe` is true |
| Usual problem | The most common status when a line was disrupted |
| Average wait (minutes) | Average of the soonest `minutes_away` per stop, line and direction per run |
| Road works nearby | Distinct `disruption_id`; first seen, last seen, times seen |
| Closures nearby | Distinct `disruption_id` where `closes_road` is true |
| Runs per hour | Count of runs per clock hour (4 expected) |
| Problem runs | Runs whose `status` is `partial` or `failed` |

## Filters

Pages 3 to 6 share one row of filters at the top: **date range** (today, last 7 days, last 30 days, all
90 days) and **period** (all day, AM peak, PM peak, off-peak, weekend). The choice is remembered in the
browser. The Your commute page and the live map always show the latest run.

## Pages

| Page | Shows | Answers |
|---|---|---|
| **1. Your commute** (D-44, D-45; was "Now") | A street map centred on HQ, 1.4 km all round, with the watched lines in their own colours, the watched stations and HQ labelled (a ring spreads from a station on a disrupted line), road works marked and a "Nearby services" row (point at one to pick out its line; click to open it on the live map). Line disruptions, separated by fine lines with a coloured bar per line: a badge (SEVERE, MINOR, DIVERSION when TfL's reason mentions one), TfL's reason and "View map →"; the rest as "N services running normally". Next departures in two sections, Trains and Buses: each stop a dark departure board with large amber countdowns (they flip when they change and pulse when due). Roads and works: the A40 and A406 ratings and a table of the nearest works (road, distance, severity). Pointing at a disruption, a station's board or a works row picks it out on the map | Can I get in right now? |
| **2. Live map** | A street map (OpenStreetMap, D-40) of the wider area around HQ, with TfL's own line shapes on top: every rail line in grey for context; watched lines and bus routes coloured by their latest status, with moving dots (fast = good, slow = problems; a severe line flashes instead). Flashing pins at road works (red if the road is closed). Watched stations and stops with a warning badge if a line through them has problems; hover for the next departures. A box on the map gives the A40 and A406 ratings (TfL has no shape for them). Side panel: lines (click to zoom to one), what to show (bus routes, other lines, works, every station), National Rail, departures counting down live, and a key. Drag to move, scroll, double-click or +/− to zoom | What's happening around HQ, at a glance? |
| **3. Lines** | A sentence: how many lines had problems, and which, "in 4 of 9 checks, usually Severe Delays". One strip per line: coloured blocks over time (good, problems, severe, no check), with the same summary in words beside it. A table: for each line with problems, how many checks found one in the AM peak, off-peak, PM peak and at weekends | Which lines let me down, and when? |
| **4. Buses and waits** | A sentence: the typical wait across your stops. A card per stop: each service ("226 to Golders Green") with its typical wait, and a bar from the shortest to the longest wait seen. Column chart: typical wait by time of day | If I go to the stop now, how long will I wait? |
| **5. Roads** | A sentence: how many works near HQ, and whether any close a road; the A40 and A406 ratings. A street map with the works numbered and the radius drawn, beside a numbered list: road and place, "2.9 km south of HQ", type, impact, end date (point at one to find it on the map, click to zoom). Strips for the A40 and A406 over time, explaining that TfL rates the whole road | Is anything on the roads near HQ going to slow me down? |
| **6. Data health** | Tiles: runs, % fully ok, average run time, most calls in one run (of 20). Column chart: runs per hour against the expected 4. Table: every partial or failed run | Is the automation working? |

Every page has the footer **"Powered by TfL Open Data. Advisory only: check TfL before you travel."**
(NFR-10, risk R-05). The header on every page (D-44) shows the page title, "Park Royal, London", three
figures (lines affected out of those watched, severe disruptions, road works within the radius; each a link to
the detail) and the latest check's time with a LIVE marker. The marker turns amber and says LATE when the next
check is more than 5 minutes overdue (D-45: `run_every_minutes` + 5, so after 20 minutes), and red, STALE, when
the check is over 30 minutes old: the monitor has probably stopped. A sidebar on the left lists the six pages;
it folds down to icons and the browser remembers the choice.

## Design rules

- **Status is never colour alone.** Green, amber, orange and red always come with an icon (✓ ! ✕) and
  TfL's own wording, e.g. "Minor Delays".
- **One question per page.** Every chart has a hover tooltip and a "Show table" button with the same figures.
- **Words first.** Each page opens with a sentence that answers its question, then the picture.
- **Dark green by default, light on request (D-44).** The Theme button in the sidebar switches to a light
  version and the browser remembers the choice. In dark mode the street map is inverted and tinted green.
  Headings use an upright serif (Windows' Palatino Linotype, or Georgia), with only the page title in italic
  (D-45); body text is 15 px. Departure times use Cascadia Mono or Consolas. No fonts or pictures come from
  other websites. The map's overlays are frosted glass; the blur pauses while the map moves.
- **Line colours (D-44).** On the Your commute page each line has a colour close to TfL's (Central red,
  Bakerloo brown and so on), approximate rather than official, and a plain coloured ring rather than TfL's
  roundel, which is a trade mark. Status still comes from the badge and its words, not the line colour.
- **The map's moving dots are decoration, not vehicles.** The key says so. Positions of real trains and
  buses aren't part of this design.
- **Street map (D-40).** OpenStreetMap's standard tiles, loaded by the browser from `tile.openstreetmap.org` (only
  those on screen plus a narrow edge, so a short drag doesn't show gaps; the browser caches them), toned down so
  the status colours stand out. The credit
  "© OpenStreetMap contributors" is always shown on the map. Without internet the map pictures are missing but
  everything drawn on top still works.
- **Light on the computer (D-42).** While the map is dragged or zoomed, the picture already drawn is slid and
  stretched as one piece, and the map is redrawn properly only when you stop. Each redraw draws only the parts
  of lines near the window. The animations tick a few times a second, in a layer of their own, and pause while
  the map moves. A "Moving dots and pulses" switch turns them off; the browser remembers the choice. The page
  is rebuilt only when the figures change, not every minute.

## Security (the same rules as the Showfinder app in 04-tvmaze)

- Listens on `127.0.0.1` only, so other computers on the network can't open it.
- Read-only: it answers GET only (other methods get 405) and serves only its three page files and two
  data addresses (anything else gets 404, so `config.json` and other files can't be read).
- Answers only requests addressed to itself (Host header check, 403 otherwise). This stops other websites
  from using it through "DNS rebinding".
- Strict Content Security Policy: only the page's own script and style, no inline code, and images only from
  itself and OpenStreetMap's tile server. Everything from TfL is shown as text, never as HTML.
- The server's only internet calls are the map-shape fetch: TfL IDs only, with the monitor's generic
  User-Agent. The browser's only outside requests are the map pictures (D-40), which show OpenStreetMap the area
  on screen; no names, emails or the postcode are sent.

## Tested by

- **TC-30** (dashboard figures, `tests/test_dashboard.py`): every page's figures from known history.
  Checked in a browser: every page draws, with no script errors.
- **TC-38** (server safety): local only, strict policy (outside images from OpenStreetMap only), Host check, no
  other files, read-only, no inline code.
- **TC-39** (map shapes): fetched once and saved, reused, refreshed after 30 days, and a plain message when
  TfL can't be reached.
- **NC-05:** the attribution footer is on every page.
