# Dashboard specification (Power BI)

Built by Nick in Power BI Desktop from the five history files. File: `dashboard/commute_dashboard.pbix`.

## Data model

| Table | Source | Key |
|---|---|---|
| Runs | `output/history/runs.csv` | `run_id` (one row per run) |
| LineStatus | `line_status.csv` | `run_id` → Runs (many to one) |
| Arrivals | `arrivals.csv` | `run_id` → Runs |
| RoadStatus | `road_status.csv` | `run_id` → Runs |
| RoadDisruptions | `road_disruptions.csv` | `run_id` → Runs |

Load each file with **Get data → Text/CSV**, pointing at the files (or at the folder). Set the types:
- `started_local`, `expected_local`, `start_local`, `end_local`: Date/Time
- `date`: Date
- `hour`, `minutes_away`, counts: Whole number
- `distance_km`, `latitude`, `longitude`, `duration_seconds`: Decimal
- `disrupted`, `severe`, `closes_road`: True/False

Slicers on Runs (date, hour, period, day_of_week) filter every page through the relationships.

## Measures

Described in plain terms. The DAX is written when the dashboard is built.

| Measure | Definition |
|---|---|
| Runs | Count of runs |
| Latest run | Most recent `started_local` |
| Minutes since update | Now minus Latest run |
| % good service | Line rows where `disrupted` is false ÷ all line rows |
| Disrupted line-runs | Count of line rows where `disrupted` is true |
| Severe line-runs | Count where `severe` is true |
| Average wait (minutes) | Average of the soonest `minutes_away` per stop, line and direction per run |
| Road works nearby | Distinct `disruption_id` count |
| Closures nearby | Distinct `disruption_id` where `closes_road` is true |
| Failed runs | Runs where `status` is "failed" |

## Pages

| Page | Visuals | Answers |
|---|---|---|
| **1. Now** | Card: Latest run and Minutes since update (red if over 30). Table: each line's status in the latest run, severe in red. Cards: disrupted lines, severe lines, works nearby, closures. Table: next departures per station and stop | Can I get in right now? |
| **2. Lines** | Bar: % good service by line. Matrix heatmap: line × hour, coloured by % good service. Line chart: disrupted line-runs by hour. Slicers: mode, line, period | Which lines are least reliable, and when? |
| **3. Buses and waits** | Matrix: stop × route, average wait. Line chart: average wait by hour. Slicers: stop, route | How long will I wait, and when is it worst? |
| **4. Roads** | Map (latitude/longitude): works near HQ, sized by severity, closures highlighted. Table: works with dates and distance. Line chart: A40 / A406 status over the day | What's happening on the roads? |
| **5. Data health** | Column chart: runs per hour (expected 4). Table: failed and partial runs with times. Card: Failed runs | Is the automation working? |

Every page has a footer: **"Powered by TfL Open Data. Advisory only: check TfL before you travel."**
(NFR-10, risk R-05.)

## Design rules

- Colour carries meaning: green = good service, amber = disrupted, red = severe/closure. Every status is also
  written in text, so meaning isn't carried by colour alone.
- One question per page; slicers in the same place on every page.
- "Last updated" visible on every page.

## Tested by

TC-30: all files load, the relationships work, slicers filter every page, and a new run appears after a refresh.
