# How it works: Showfinder, the TVmaze automation and Power Automate

A plain explanation of the whole project, using the course's terms. For setup and settings, see
[README.md](README.md) and [automation/power_automate.md](automation/power_automate.md).

## The big picture

There are three parts. Each has one job.

```
   YOU (browser)
       │  click
       ▼
┌──────────────────────┐   API calls (GET)   ┌──────────────┐
│ 1. Showfinder app    │ ──────────────────▶ │  TVmaze API  │
│    tvmaze_app.py     │ ◀────────────────── │  (JSON data) │
│    + web page        │                     └──────────────┘
└──────────┬───────────┘                            ▲
           │ "Send me my briefing" runs ▼           │ API calls (GET)
┌──────────────────────┐                            │
│ 2. Automation        │ ───────────────────────────┘
│ tvmaze_automation.py │
│ reads config.json    │ ──▶ output/results.txt + automation.log
└──────────┬───────────┘
           │ HTTP POST (JSON payload)
           ▼
┌──────────────────────┐
│ 3. Power Automate    │ ──▶ Email in your inbox
│    flow (2 steps)    │
└──────────────────────┘
```

| Part | What it is | Its job |
|---|---|---|
| 1. Showfinder app | A small Python web server plus an HTML/CSS/JavaScript page | Look up any TV show. Manage your favourite shows. Start the briefing at the press of a button |
| 2. The automation | A Python script, driven by `config.json` | Fetch data from TVmaze, filter and transform it, write a results file and a log, and send the results to Power Automate |
| 3. Power Automate flow | A cloud flow with an HTTP trigger | Receive the results and email them |

**Python does the thinking; Power Automate does the delivering.** Python fetches, filters and formats the
data. The flow only receives the data and sends the email. Who receives it is set in the flow, not in Python.

---

## Part 1: The API integration (talking to TVmaze)

**What's an API here?** TVmaze publishes TV data at web addresses (endpoints). Python sends an HTTP
**GET** request to an endpoint, and TVmaze replies with **JSON**. No API key is needed.

Endpoints this project uses:

| Endpoint | Gives back | Used for |
|---|---|---|
| `/search/shows?q=simpsons` | Shows matching a name | The app's search box |
| `/shows/83?embed[]=cast&embed[]=episodes...` | One show, with its cast, episodes and more in the same reply | The app's show page |
| `/shows?page=0` | A page of about 240 shows from TVmaze's full list | The automation's genre search |
| `/singlesearch/shows?q=QI` | The single best match for a name | Favourites saved by name |
| `/schedule?country=GB&date=...` | What's on UK TV that day | "Best of GB TV this week" |

**Reading the JSON.** A reply is nested data, read the same way as a Python dictionary:

```python
show["name"]                   # "The Simpsons"
show["rating"]["average"]      # 8.1, or None if nobody has rated it
show["_embedded"]["nextepisode"]["airstamp"]   # when the next episode airs
```

**Checking the reply.** Every call checks the **status code** before using the data:

| Code | Meaning | What the code does |
|---|---|---|
| 200 | OK | Use the data |
| 404 | Not found | Report "Not found on TVmaze" and carry on |
| 429 | Too many requests (TVmaze allows about 20 calls in 10 seconds) | Wait 2 seconds and try again |
| No reply | TVmaze is down, or there's no internet | Stop with a clear message, and log the error |

Other good practice in the calls: a **timeout** (stop waiting after 10 seconds), and a
**User-Agent** that names the course project but nothing personal.

The app and the automation each have their own TVmaze code. The app uses Python's built-in `urllib` (so the
app needs nothing installed). The automation uses the `requests` library, as in the course.

---

## Part 2: The automation (`automation/tvmaze_automation.py`)

A script that runs from start to finish with no one watching. That's what makes it an automation.
It can be started from the command line, from the app's button, or by a scheduler.

### What happens on each run

| Step | What happens | Course idea |
|---|---|---|
| 1. Read settings | Load `config.json`: search term, minimum rating, watchlist, and so on. Command-line options (e.g. `--minimum-rating 9`) can override them for one run | Config files, separating settings from code; `argparse` |
| 2. Check settings | Refuse bad values with a plain message, e.g. `days_ahead` must be 1–14 | Validation |
| 3. Fetch | Call TVmaze: 3 pages of shows (727 shows), each favourite, and 7 days of the UK TV schedule | API integration |
| 4. Filter | Keep comedy shows rated 8 or above (52 of 727) | Business rules |
| 5. Transform | Work out what's on soon for each favourite. Pick the best-rated UK TV this week. Find "hidden gems" (highly rated but not well known). Build "Add to Outlook" links | Transforming data |
| 6. Save | Write `output/results.txt`. This file is always written, even if the email step fails | Output |
| 7. Send | POST the results to Power Automate (see Part 3) | Integration |
| 8. Log | Every step is recorded in `automation.log` with a time and a level: INFO, WARNING or ERROR | Logging |

### Settings live in `config.json`, not in the code

```json
"search_term": "comedy",
"minimum_rating": 8,
"send_to_flow": true,
"briefing": {
  "watchlist": ["QI", "Taskmaster", {"id": 83, "name": "The Simpsons"}],
  "days_ahead": 7
}
```

To change what the automation does, change this file, not the Python. A second file,
`config.scifi.json`, runs the same code with different settings:
`python 04-tvmaze/automation/tvmaze_automation.py --config config.scifi.json`.

### Secrets are kept separate

The Power Automate URL works like a password: anyone who has it can trigger the flow. So it lives in
`automation/.env`. That file is **git-ignored**: never uploaded to GitHub, never logged, never printed.
`.env.example` shows the format with a dummy value.

### When things go wrong

The script stops with one clear sentence (no Python traceback), writes an ERROR line to the log, and
exits with code **1** so a scheduler can tell it failed. Every test, and its result, is recorded in
[automation/test_log.md](automation/test_log.md).

---

## Part 3: The HTTP request to Power Automate

### The trigger

The flow starts with **"When an HTTP request is received"**. Power Automate gives the flow its own web
address. When anything sends a POST request to that address, the flow runs.

(The course exercise used a flow that watches a OneDrive folder. This PC has no OneDrive, so Python
sends the results to the flow directly instead. The result is the same: Python's output starts a flow.)

### The request Python sends

An HTTP **POST** whose body is JSON, called the **payload**:

```python
response = requests.post(flow_url, json=payload, timeout=30)
```

```json
{
  "subject": "Your TV briefing: 1 of your shows is on this week · 52 comedy shows rated 8+",
  "search_term": "comedy",
  "minimum_rating": 8,
  "match_count": 52,
  "shows": [ { "name": "...", "rating": 8.4, "genres": "Comedy, Family" } ],
  "report_text": "the same results as plain text",
  "report_html": "<table>... the whole email, already styled ...</table>"
}
```

The flow's trigger has a **JSON schema**. It tells Power Automate which fields to expect, so that
`subject` and `report_html` can be picked as dynamic content in later steps.

### The flow: two steps

1. **When an HTTP request is received.** Receives the payload.
2. **Send an email (V2).** Subject = `subject`, Body = `report_html`.

That's all. The email looks rich because Python builds the HTML. The flow just passes it on. This keeps the
logic in one place (Python), where it can be tested.

### The reply

The flow answers **202 Accepted**: "received, and working on it". Python checks for this:

| Reply | Python reports |
|---|---|
| 202 (or 200) | `Sent: to Power Automate (HTTP 202)` |
| 400, 401, 404... | The code plus the start of the flow's message, e.g. "the flow is turned off" |
| No reply | "Couldn't reach the flow" |

The flow URL never appears in these messages or in the log.

### Calendar: the reader decides

The email has **Add to Outlook** buttons, but the flow never creates calendar events. Each button is a
link that opens a new, pre-filled event in the reader's own calendar. They choose to save it or not.

---

## Part 4: The Showfinder app (`scripts/tvmaze_app.py` + `web/`)

### How it runs

`python 04-tvmaze\scripts\tvmaze_app.py` starts a small **web server** on this computer only
(`http://127.0.0.1:8000`) and opens the browser. Leave it running while you use the app. Stop it with
Ctrl+C.

The browser and the server talk through small API addresses of the app's own, the same way Python talks to TVmaze:

| Browser asks | Server does |
|---|---|
| `GET /` | Sends the page (HTML, CSS, JavaScript from `web/`) |
| `GET /api/search?q=...` | Searches TVmaze, replies with JSON |
| `GET /api/show?id=83` | Fetches one show from TVmaze, tidies it up, replies with JSON |
| `GET /api/watchlist` | Reads your favourites from the automation's `config.json` |
| `POST /api/watchlist` | Adds or removes a favourite (the ☆ / ★ button) and saves `config.json` |
| `POST /api/briefing` | Runs the automation, and replies with what was sent |

### Why have a Python server at all?

It keeps Python doing the real work: one TVmaze call per show (with **caching**, so repeat visits don't call
TVmaze again), working out stats, and running the automation. The web page only displays the results.

### Pressing "Send me my briefing", step by step

1. The page sends `POST /api/briefing` to the server.
2. The server runs the automation as a separate program, exactly as if you'd typed the command.
3. The automation does its eight steps (Part 2), including the POST to Power Automate (Part 3).
4. Its last line is a one-line JSON summary: whether it sent, the subject, and what's on.
5. The server passes that summary back to the page, which shows "Sent! Check your inbox".
6. The flow emails you.

The app and the automation are **connected but separate**. The automation still runs on its own from
the command line or a scheduler. The app is just one more way to start it.

### Favourites

The ☆ button on a show page adds that show to the watchlist in the automation's `config.json`, as
`{"id": 83, "name": "The Simpsons"}`. The ID makes it an exact match. The name keeps the file readable.
The next briefing includes it. This is the app and the automation **sharing one config file**.

### Safety

- The server only accepts connections from this computer.
- The briefing and favourites buttons only work from the Showfinder page itself: another website open in
  the browser can't press them.
- One briefing at a time, and at most one a minute, so a double-click can't send a pile of emails.
- Text from TVmaze is always shown as text, never run as code. Images only come from TVmaze.

---

## Questions you might be asked

**What does the API give you?**
JSON data about shows, episodes, cast and TV schedules. Python requests it with HTTP GET and reads it like a dictionary.

**How does Python trigger Power Automate?**
An HTTP POST to the flow's trigger URL, with the results as a JSON payload. The flow replies 202 and emails them.

**Where's the logic: Python or the flow?**
Python. The flow has two steps: receive, then email. Keeping the logic in Python makes it testable and keeps the flow simple.

**How do you change what it searches for?**
Edit `config.json`. No code changes. Or use the command-line options for one run.

**How do you keep the flow URL safe?**
It's in a git-ignored `.env` file. It's never in the code, the config, the log or GitHub.

**What happens if TVmaze or the flow is down?**
A clear message, an ERROR line in `automation.log`, exit code 1. The results file is still written.

**How was it tested?**
Against a fake local flow first, so no real emails were sent while testing. Then against the real flow. Every
scenario and result is in `automation/test_log.md`.

**How would it run on a schedule?**
Windows Task Scheduler (or any scheduler) runs the same command. The exit code tells it whether the run worked.

## Where everything is

```
04-tvmaze/
├── HOW_IT_WORKS.md          ← this file
├── README.md                ← setup and features
├── scripts/
│   ├── tvmaze_app.py        ← the web server (Part 4)
│   ├── tvmaze_client.py     ← the app's TVmaze calls (Part 1)
│   └── tvmaze_config.py     ← the app's settings
├── web/                     ← the page: index.html, styles.css, app.js
└── automation/
    ├── tvmaze_automation.py ← the automation (Part 2)
    ├── config.json          ← its settings, including your favourites
    ├── .env                 ← the flow URL (secret, git-ignored)
    ├── power_automate.md    ← the flow in detail (Part 3)
    ├── test_log.md          ← every test and its result
    ├── automation.log       ← what happened on each run (git-ignored)
    └── output/results.txt   ← the latest results (git-ignored)
```
