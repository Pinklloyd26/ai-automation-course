# Power Automate flow: TVmaze results email

How the TVmaze automation hands its results to Power Automate, for whoever supports it next.

## How it fits together

```
tvmaze_automation.py  --(HTTPS POST, JSON)-->  Power Automate flow  -->  Email with results table
        |
        +--> output/results.txt (always written first, whether or not the flow is called)
```

Python finds and filters the shows. Power Automate decides who gets told and how. The email address lives only in the flow, never in the Python code or config.

Why an HTTP trigger rather than a watched folder: the PC running the script has no OneDrive sync, so a cloud flow can't see its output folder. The script sends the results to the flow directly instead.

## The flow

| | |
|---|---|
| **Name** | TVmaze automation - results email |
| **Environment** | Bighams Limited (default) |
| **Trigger** | When an HTTP request is received. Who can trigger: **Anyone** (the URL's signed key is the protection) |
| **Step 1** | Send an email (V2) to the flow owner. Subject: the trigger's `subject` (built by Python). Body: the trigger's `report_html` only (code view: `@triggerBody()?['report_html']`) |
| **Calendar** | None, by design. The flow never writes to anyone's calendar. Readers add episodes themselves with the "Add to Outlook" buttons in the email |
| **Response** | None. The flow replies `202 Accepted` immediately |
| **Licence** | The HTTP trigger is a premium connector |

## What the script sends

```json
{
  "search_term": "comedy",
  "match_on": "genre",
  "minimum_rating": 8,
  "match_count": 52,
  "generated_at": "2026-12-16 14:30:00",
  "shows": [{"name": "Rick and Morty", "rating": 8.7, "genres": "Comedy, Adventure, Science-Fiction"}],
  "subject": "Your TV briefing: 3 of your shows are on this week · 52 comedy shows rated 8+",
  "calendar_events": [],
  "report_text": "the same text as results.txt",
  "report_html": "<div ...>the finished, styled email body</div>"
}
```

### Calendar: the reader chooses

An early version had the flow create calendar events automatically. That was dropped: putting events in someone's calendar without asking is a poor experience, and risky while testing. Instead, each upcoming watchlist episode in the email has an **Add to Outlook** button (and an "or Google Calendar" link). Clicking it opens a new, pre-filled event (title, time, channel, episode summary) in the reader's own calendar. They check it and click Save, or close it. Nothing is added otherwise.

- The button opens **Outlook on the web** (`outlook.office.com`, for work accounts), even for desktop Outlook users. The event still lands in the same calendar.
- Times are in UTC inside the link, so each reader's calendar shows them in their own time zone.
- `calendar_events` is still in the payload (always empty) only because the flow's schema lists it. It can be removed from both together.

With no `briefing` block in the config (e.g. `config.scifi.json`), the subject is the plain results one.

The email's look is built in Python (`build_report_html()`), not in the flow, so it is version-controlled and can be previewed before anything is sent. Inline styles only, because Outlook ignores most `<style>` blocks. Each row shows the year and channel because some shows share a name (e.g. Shameless, US 2011 and UK 2004). All TVmaze text is HTML-escaped. `shows` and `report_text` are still sent for any future flow step that wants the raw data.

If you change these field names in `build_flow_payload()`, update the flow's trigger schema to match, or the email's dynamic content will come out blank.

`rating` is `null` for unrated shows. That only happens with `include_unrated: true`. If the trigger's schema validation is ever switched on, allow null for `rating`.

## Settings

| Where | Setting | Purpose |
|---|---|---|
| `config.json` | `send_to_flow` | `true` to send the results to the flow, `false` to only write the file |
| `config.json` → `briefing` | `watchlist` | Your shows: names, TVmaze ID numbers for an exact match (a name uses TVmaze's best guess, e.g. "The Traitors" finds the US version), or `{"id": 83, "name": "The Simpsons"}`. The Showfinder app's ☆/★ button writes that last form for you. The email shows which show was matched |
| | `days_ahead` | How far ahead counts as "on soon" for highlights, and how many days of TV guide to scan (1–14) |
| | `calendar_buttons` | `true` to show "Add to Outlook / Google Calendar" buttons on upcoming episodes |
| | `tv_guide_country`, `tv_guide_picks` | Country for "Best of TV this week" (e.g. `GB`) and how many picks (0 turns it off) |
| | `hidden_gems` | How many hidden gems to show (0 turns it off) |
| `.env` (next to the script, git-ignored) | `TVMAZE_FLOW_URL` | The flow's HTTP URL. Copy `.env.example` to create it |
| Command line | `--no-flow` | Skip sending for one run |
| Command line | `--summary` | Finish with one `SUMMARY {...}` line of JSON (sent, subject, upcoming episodes, counts, error). The Showfinder app reads this |

## Running it

- **From the command line:** `python 04-tvmaze/automation/tvmaze_automation.py`.
- **From the Showfinder app:** start `scripts/tvmaze_app.py`, and press **Send me my briefing** on the home page. The app runs this script (with `--summary`) and shows what was sent. It allows only one run at a time, and at most one send a minute. Only the Showfinder page itself can trigger it: another website open in the same browser can't.
- **Favourites:** each show page in the app has a **☆ Add to favourites** / **★ Remove from favourites** button. It edits `briefing.watchlist` in `config.json` (all other settings are kept). The home page lists the current favourites.

## The flow URL is a secret

Anyone with the URL can trigger the flow. So:

- it lives in `.env` only: never in config files, the repo, chat, screenshots or tickets
- the script never prints or logs it, and its error messages leave out the underlying error text because that can contain the URL
- if it leaks, open the trigger and regenerate the URL, then update `.env`. Turning the flow off also stops it straight away

## Troubleshooting

| Script says | Likely cause | Fix |
|---|---|---|
| `no flow URL was found` | No `.env`, or no `TVMAZE_FLOW_URL` line in it | Create `.env` from `.env.example` |
| `still has the example value` | `.env` copied but not edited | Paste the real URL |
| `rejected the results: HTTP 4xx` | Flow turned off, deleted, or the URL was regenerated | Check the flow in Power Automate. The message includes Power Automate's reason |
| `Couldn't reach Power Automate` | No internet, or a mistyped URL | Check the connection and the URL |
| `Sent ... HTTP 202` but no email | The flow accepted the request, then failed | Open the flow's run history to see which step failed (often the Outlook connection) |

A 202 only means the flow *accepted* the request. Whether the email went is in the flow's run history, not in `automation.log`.
