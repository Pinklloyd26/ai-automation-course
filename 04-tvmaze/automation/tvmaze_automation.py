"""
TVmaze automation: find TV shows that match a search and a minimum rating, and save them to a file.
Optionally, build a personal "TV briefing" and hand it to Power Automate to email.

Every setting a business user might change lives in config.json, not in this code:
what to search for, how to match it, the rating threshold, the watchlist and where the results go.
Change config.json and run again - no code changes needed.

Run it from anywhere:
    python 04-tvmaze/automation/tvmaze_automation.py
    python 04-tvmaze/automation/tvmaze_automation.py --config config.scifi.json
    python 04-tvmaze/automation/tvmaze_automation.py --minimum-rating 9     (one-off override)
    python 04-tvmaze/automation/tvmaze_automation.py --no-flow             (don't send to Power Automate)

The briefing (the optional "briefing" block in config.json) adds:
    - Your shows: when each show on your watchlist is next on
    - Best of UK TV this week: the highest-rated shows in the broadcast schedule
    - Hidden gems: shows in your results rated as highly as the big names but far less popular
    - "Add to calendar" buttons on upcoming watchlist episodes. Nothing is added to anyone's
      calendar automatically: the reader clicks, checks the pre-filled entry, and saves it.

Power Automate: when send_to_flow is true, the results are POSTed to a Power Automate
flow ("When an HTTP request is received"), which emails them.
The flow's URL contains a secret key, so it is NOT in config.json: it comes from
the TVMAZE_FLOW_URL environment variable, or from a .env file next to this script
(git-ignored). See .env.example and power_automate.md.
The email address is deliberately not here either: the flow decides who receives it.
"""

import argparse
import html
import json
import logging
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

# Developer settings: technical details a business user would never need to change,
# so they stay in the code as named constants rather than going in config.json.
SCRIPT_FOLDER = Path(__file__).resolve().parent  # find files next to this script, wherever it's run from
DEFAULT_CONFIG_FILE = "config.json"
USER_AGENT = "ai-automation-course-tvmaze-automation/1.0"
TIMEOUT_SECONDS = 10
RATE_LIMIT_RETRIES = 2               # TVmaze allows ~20 calls per 10 seconds; on "slow down" (429) wait and retry
RATE_LIMIT_WAIT_SECONDS = 2
FLOW_TIMEOUT_SECONDS = 30            # Power Automate can be slower to accept a request than TVmaze
FLOW_URL_SETTING = "TVMAZE_FLOW_URL"  # name of the environment variable / .env entry holding the flow URL
SECRETS_FILE = SCRIPT_FOLDER / ".env"
DEFAULT_EPISODE_MINUTES = 30         # calendar entry length when TVmaze doesn't know the runtime
MAX_CALENDAR_NOTES = 400             # characters of episode summary put in an "Add to calendar" link
# "Add to calendar" links: open a pre-filled new event that the reader saves, or doesn't.
# outlook.office.com is Outlook for work/school (Microsoft 365) accounts.
OUTLOOK_ADD_EVENT_URL = "https://outlook.office.com/calendar/0/deeplink/compose"
GOOGLE_ADD_EVENT_URL = "https://calendar.google.com/calendar/render"
REQUIRED_SETTINGS = ["api_root", "search_term", "match_on", "pages_to_scan",
                     "minimum_rating", "include_unrated", "output_folder", "output_file",
                     "send_to_flow"]
REQUIRED_BRIEFING_SETTINGS = ["watchlist", "days_ahead", "calendar_buttons",
                              "tv_guide_country", "tv_guide_picks", "hidden_gems"]

# The log lives next to the script, not in config.json: logging has to start before the
# config is read, so that "config file missing" can itself be logged.
LOG_FILE = SCRIPT_FOLDER / "automation.log"


class AutomationError(Exception):
    """A problem the person running the script can fix, with a plain-English message."""


def start_logging():
    """Send log messages to automation.log. Each run adds to the end, so the file builds up a history."""
    logging.basicConfig(
        filename=LOG_FILE,
        encoding="utf-8",
        level=logging.INFO,                               # record INFO and above (INFO, WARNING, ERROR)
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",                      # e.g. 2026-12-16 11:05:02
    )


# =====================================================================================
# 1. Configuration
# =====================================================================================

def read_options():
    """Read the optional command-line settings. Anything given here overrides config.json for this run."""
    parser = argparse.ArgumentParser(description="Find TV shows on TVmaze using the settings in config.json.")
    parser.add_argument("--config", default=DEFAULT_CONFIG_FILE, help="which config file to use (default config.json)")
    parser.add_argument("--search-term", help="override search_term for this run")
    parser.add_argument("--minimum-rating", type=float, help="override minimum_rating for this run")
    parser.add_argument("--output-file", help="override output_file for this run")
    parser.add_argument("--no-flow", action="store_true", help="don't send to Power Automate this run")
    parser.add_argument("--summary", action="store_true",
                        help="finish with one machine-readable SUMMARY line (used by the Showfinder web app)")
    return parser.parse_args()


def resolve_path(name):
    """Treat a relative path as relative to this script's folder, so it works from any terminal folder."""
    path = Path(name)
    return path if path.is_absolute() else SCRIPT_FOLDER / path


def load_config(config_path):
    """Read the JSON config file into a Python dictionary, with clear messages if it's missing or broken."""
    try:
        with open(config_path, encoding="utf-8") as file:
            config = json.load(file)  # JSON text -> Python dictionary
    except FileNotFoundError:
        raise AutomationError(f"Config file not found: {config_path}") from None
    except json.JSONDecodeError as error:
        raise AutomationError(f"Config file isn't valid JSON ({error.msg}, line {error.lineno}): {config_path}") from None

    missing = [name for name in REQUIRED_SETTINGS if name not in config]
    if missing:
        raise AutomationError(f"Config file is missing: {', '.join(missing)}")
    return config


def load_briefing_settings(config):
    """Check the optional "briefing" block. Returns None if there isn't one (plain results email only)."""
    briefing = config.get("briefing")
    if briefing is None:
        return None
    if not isinstance(briefing, dict):
        raise AutomationError('"briefing" in the config must be a block of settings { ... }')
    missing = [name for name in REQUIRED_BRIEFING_SETTINGS if name not in briefing]
    if missing:
        raise AutomationError(f"The briefing settings are missing: {', '.join(missing)}")

    watchlist = briefing["watchlist"]
    if not isinstance(watchlist, list) or not all(watchlist_id(entry) or watchlist_name(entry) for entry in watchlist):
        raise AutomationError("briefing.watchlist must be a list of show names, TVmaze show ID numbers, or "
                              '{"id": ..., "name": ...} entries, e.g. ["QI", 2993, {"id": 83, "name": "The Simpsons"}]')
    for name, low, high in [("days_ahead", 1, 14), ("tv_guide_picks", 0, 20), ("hidden_gems", 0, 20)]:
        value = briefing[name]
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise AutomationError(f"briefing.{name} must be a whole number from {low} to {high}")
    if not isinstance(briefing["calendar_buttons"], bool):
        raise AutomationError("briefing.calendar_buttons must be true or false")
    country = briefing["tv_guide_country"]
    if not isinstance(country, str) or not re.fullmatch(r"[A-Za-z]{2}", country):
        raise AutomationError('briefing.tv_guide_country must be a two-letter country code, e.g. "GB"')
    return briefing


def watchlist_id(entry):
    """The TVmaze ID in a watchlist entry, if it has one: 83, or {"id": 83, "name": "The Simpsons"}.

    The {"id", "name"} form is what the Showfinder app writes: the ID matches exactly, and the
    name keeps config.json readable.
    """
    if isinstance(entry, dict):
        entry = entry.get("id")
    return entry if isinstance(entry, int) and not isinstance(entry, bool) and entry > 0 else None


def watchlist_name(entry):
    """The show name in a watchlist entry, if it has one: "QI", or {"id": 83, "name": "The Simpsons"}."""
    if isinstance(entry, dict):
        entry = entry.get("name")
    return entry.strip() if isinstance(entry, str) and entry.strip() else None


def apply_overrides(config, options):
    """Let command-line options replace config values for this run only (config.json isn't changed)."""
    if options.search_term is not None:
        config["search_term"] = options.search_term
    if options.minimum_rating is not None:
        config["minimum_rating"] = options.minimum_rating
    if options.output_file is not None:
        config["output_file"] = options.output_file
    if options.no_flow:
        config["send_to_flow"] = False
    return config


def read_flow_url():
    """Find the Power Automate flow URL: the environment variable first, then the .env file.

    The URL is a secret (anyone holding it can trigger the flow), so it is never
    written to the log, printed, or stored in config.json.
    """
    url = os.environ.get(FLOW_URL_SETTING, "").strip()
    if not url and SECRETS_FILE.exists():
        for line in SECRETS_FILE.read_text(encoding="utf-8").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == FLOW_URL_SETTING:
                url = value.strip().strip('"').strip("'")
                break
    if not url:
        raise AutomationError(f"send_to_flow is true but no flow URL was found. "
                              f"Put {FLOW_URL_SETTING}=<url> in {SECRETS_FILE.name} next to the script "
                              f"(see .env.example), or set send_to_flow to false.")
    if "paste-your-flow-url-here" in url:
        raise AutomationError(f"{SECRETS_FILE.name} still has the example value: paste the real flow URL in.")
    if not url.startswith("https://"):
        raise AutomationError(f"{FLOW_URL_SETTING} doesn't look like a flow URL (it should start with https://).")
    return url


# =====================================================================================
# 2. Getting the data
# =====================================================================================

def get_json(url, params=None, missing_ok=False):
    """GET one TVmaze address and return the decoded JSON, turning network problems into clear messages.

    missing_ok=True returns None for "not found" (404) instead of stopping, e.g. a watchlist
    show TVmaze doesn't know. A "too many requests" (429) reply is retried after a short wait.
    """
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        try:
            response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS,
                                    headers={"User-Agent": USER_AGENT})
        except requests.exceptions.Timeout:
            raise AutomationError("TVmaze took too long to answer.") from None
        except requests.exceptions.ConnectionError:
            raise AutomationError("Couldn't reach TVmaze. Check the internet connection and api_root.") from None
        if response.status_code == 429 and attempt < RATE_LIMIT_RETRIES:
            time.sleep(RATE_LIMIT_WAIT_SECONDS)
            continue
        if response.status_code == 404 and missing_ok:
            return None
        try:
            response.raise_for_status()
        except requests.exceptions.HTTPError as error:
            raise AutomationError(f"TVmaze replied with an error: {error.response.status_code} "
                                  f"for {error.response.url}") from None
        return response.json()


def fetch_shows(config):
    """Get candidate shows from TVmaze. How depends on match_on:

    "name"  - TVmaze's search, which matches show TITLES (searching "comedy" finds shows called "...Comedy...")
    "genre" - TVmaze's full show index, a page at a time, so we can check each show's genres ourselves
    """
    api_root = config["api_root"].rstrip("/")
    if config["match_on"] == "name":
        results = get_json(f"{api_root}/search/shows", {"q": config["search_term"]})
        return [result["show"] for result in results]  # search wraps each show as {"score": ..., "show": {...}}
    if config["match_on"] == "genre":
        shows = []
        for page in range(config["pages_to_scan"]):
            shows.extend(get_json(f"{api_root}/shows", {"page": page}))
        return shows
    raise AutomationError(f'match_on must be "name" or "genre", not "{config["match_on"]}"')


def fetch_watchlist(briefing, api_root):
    """Look up each watchlist show, with its next and previous episode attached.

    A name uses TVmaze's single best match, which can pick the wrong one (e.g. "The Traitors"
    finds the US version), so a TVmaze show ID number can be used instead for an exact match.
    """
    embeds = {"embed[]": ["nextepisode", "previousepisode"]}
    items = []
    for entry in briefing["watchlist"]:
        show_id, name = watchlist_id(entry), watchlist_name(entry)
        if show_id:
            show = get_json(f"{api_root}/shows/{show_id}", embeds, missing_ok=True)
        else:
            show = get_json(f"{api_root}/singlesearch/shows", {"q": name, **embeds}, missing_ok=True)
        items.append({"query": name or show_id, "show": show})
    return items


def fetch_tv_guide(briefing, api_root, now):
    """The broadcast schedule for the next days_ahead days, from now on.

    Returns (episode, air time) pairs for episodes whose show has a rating. Each schedule entry
    is one episode, with its show attached under "show".
    """
    if briefing["tv_guide_picks"] == 0:
        return []
    first_day = now.astimezone().date()
    entries = []
    for offset in range(briefing["days_ahead"]):
        day = first_day + timedelta(days=offset)
        schedule = get_json(f"{api_root}/schedule",
                            {"country": briefing["tv_guide_country"].upper(), "date": day.isoformat()})
        for episode in schedule:
            aired = air_time(episode)
            if aired and aired >= now and rating_of(episode.get("show") or {}) is not None:
                entries.append((episode, aired))
    return entries


# =====================================================================================
# 3. Business rules
# =====================================================================================

def rating_of(show):
    """A show's average rating, or None if it hasn't been rated (many haven't)."""
    return (show.get("rating") or {}).get("average")


def matches_search(show, config):
    """Does this show match the search term? Genre mode checks its genres; name mode trusts TVmaze's search."""
    if config["match_on"] == "genre":
        wanted = config["search_term"].strip().lower()
        return any(genre.lower() == wanted for genre in show.get("genres") or [])
    return True


def meets_rating(show, config):
    """Is the show rated at or above minimum_rating? Unrated shows follow the include_unrated setting."""
    rating = rating_of(show)
    if rating is None:
        return config["include_unrated"]
    return rating >= config["minimum_rating"]


def filter_shows(shows, config):
    """Keep only the shows that pass both rules, best rated first."""
    kept = [show for show in shows if matches_search(show, config) and meets_rating(show, config)]
    return sorted(kept, key=lambda show: rating_of(show) or 0, reverse=True)


def air_time(episode):
    """When an episode airs, as a timezone-aware datetime, or None if TVmaze doesn't say."""
    stamp = (episode or {}).get("airstamp")
    return datetime.fromisoformat(stamp) if stamp else None


def next_episode(show):
    return ((show or {}).get("_embedded") or {}).get("nextepisode")


def previous_episode(show):
    return ((show or {}).get("_embedded") or {}).get("previousepisode")


def is_upcoming(episode, now, days_ahead):
    """Does this episode air between now and days_ahead days from now?"""
    aired = air_time(episode)
    return aired is not None and now <= aired <= now + timedelta(days=days_ahead)


def pick_tv_guide(entries, count):
    """The best-rated shows in the schedule: one entry per show (its next airing), highest rated first."""
    first_airing = {}
    for episode, aired in sorted(entries, key=lambda pair: pair[1]):
        first_airing.setdefault(episode["show"]["id"], (episode, aired))
    ranked = sorted(first_airing.values(), key=lambda pair: (-rating_of(pair[0]["show"]), pair[1]))
    return ranked[:count]


def pick_hidden_gems(matches, count):
    """Shows in the results that are rated as highly as the rest but far less popular on TVmaze.

    TVmaze's "weight" (0-100) measures popularity. A gem is in the least popular part of the
    results (below the median weight); the least popular are shown first.
    """
    if count == 0:
        return []
    weighted = [show for show in matches if show.get("weight") is not None]
    if len(weighted) < 3:  # too few shows to say what "less popular than the rest" means
        return []
    median_weight = statistics.median(show["weight"] for show in weighted)
    gems = [show for show in weighted if show["weight"] < median_weight]
    return sorted(gems, key=lambda show: (show["weight"], -(rating_of(show) or 0)))[:count]


def calendar_details(show, episode):
    """What a calendar entry for this episode should say: title, UTC start and end, location, notes."""
    start = air_time(episode).astimezone(timezone.utc)
    minutes = episode.get("runtime") or show.get("averageRuntime") or DEFAULT_EPISODE_MINUTES
    summary = plain_text(episode.get("summary")) or plain_text(show.get("summary"))
    if len(summary) > MAX_CALENDAR_NOTES:   # keep the link a sensible length
        summary = summary[:MAX_CALENDAR_NOTES].rsplit(" ", 1)[0] + "…"
    link = episode.get("url") or show.get("url") or ""
    return {
        "title": f"\U0001F4FA {show['name']} - {episode_label(episode)}",   # TV emoji in front
        "start": start,
        "end": start + timedelta(minutes=minutes),
        "location": channel_of(show),
        "notes": "\n\n".join(part for part in [summary, f"More: {link}" if link else ""] if part),
    }


def calendar_links(show, episode):
    """Links that open a ready-filled calendar entry for the reader to check and save (or ignore).

    Nothing is added to anyone's calendar unless they click and choose Save, and it goes into
    the calendar of whoever clicks. Times are sent in UTC (the trailing Z), so each calendar
    shows them in the reader's own time zone.
    """
    event = calendar_details(show, episode)
    outlook = OUTLOOK_ADD_EVENT_URL + "?" + urlencode({
        "path": "/calendar/action/compose", "rru": "addevent",
        "subject": event["title"], "location": event["location"], "body": event["notes"],
        "startdt": f"{event['start']:%Y-%m-%dT%H:%M:%SZ}", "enddt": f"{event['end']:%Y-%m-%dT%H:%M:%SZ}",
    })
    google = GOOGLE_ADD_EVENT_URL + "?" + urlencode({
        "action": "TEMPLATE", "text": event["title"], "location": event["location"], "details": event["notes"],
        "dates": f"{event['start']:%Y%m%dT%H%M%SZ}/{event['end']:%Y%m%dT%H%M%SZ}",
    })
    return {"outlook": outlook, "google": google}


def build_briefing(briefing, config, matches, now):
    """Gather everything the briefing needs into one dictionary."""
    api_root = config["api_root"].rstrip("/")
    watchlist = fetch_watchlist(briefing, api_root)
    guide = pick_tv_guide(fetch_tv_guide(briefing, api_root, now), briefing["tv_guide_picks"])
    gems = pick_hidden_gems(matches, briefing["hidden_gems"])
    upcoming = [item for item in watchlist
                if item["show"] and is_upcoming(next_episode(item["show"]), now, briefing["days_ahead"])]
    return {"settings": briefing, "watchlist": watchlist, "upcoming": upcoming, "guide": guide, "gems": gems}


# =====================================================================================
# 5. Output
# =====================================================================================

def plain_text(fragment):
    """TVmaze summaries are small bits of HTML ("<p>...</p>"): strip the tags for plain text."""
    text = re.sub(r"</p>|<br\s*/?>", "\n", fragment or "")   # keep paragraph breaks
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{2,}", "\n", html.unescape(text)).strip()


def channel_of(show):
    """Where the show aired, e.g. 'Channel 4 (GB)' or 'Netflix'. Tells apart same-named shows."""
    channel = (show or {}).get("network") or (show or {}).get("webChannel") or {}
    name = channel.get("name")
    country = (channel.get("country") or {}).get("code")
    if not name:
        return ""
    return f"{name} ({country})" if country else name


def episode_label(episode):
    """e.g. 'S35E10: Judi Love, Ivo Graham', or 'S22 special' when TVmaze gives no episode number."""
    number = episode.get("number")
    code = f"S{episode.get('season')}E{number}" if number else f"S{episode.get('season')} special"
    name = episode.get("name")
    return f"{code}: {name}" if name and name != "TBA" else code


def when_text(moment, now):
    """A friendly local time, e.g. 'Fri 18 Dec, 22:00 (in 2 days)'."""
    local = moment.astimezone()   # this PC's time zone
    days = (local.date() - now.astimezone().date()).days
    relative = {0: "today", 1: "tomorrow"}.get(days, f"in {days} days" if days > 1 else f"{-days} days ago")
    return f"{local:%a %d %b, %H:%M} ({relative})"


def describe(show):
    """One line of the results file, e.g. ' 8.8  Person of Interest  (Action, Crime, Science-Fiction)'."""
    rating = rating_of(show)
    rating_text = f"{rating:4.1f}" if rating is not None else " n/a"
    return f"{rating_text}  {show['name']}  ({', '.join(show.get('genres') or []) or 'no genres listed'})"


def watchlist_status(item, now, days_ahead):
    """What to say about one watchlist show: (next on, when, upcoming?)."""
    show = item["show"]
    if not show:
        return f'Not found on TVmaze: "{item["query"]}"', "", False
    upcoming = next_episode(show)
    if upcoming and air_time(upcoming):
        return episode_label(upcoming), when_text(air_time(upcoming), now), is_upcoming(upcoming, now, days_ahead)
    if show.get("status") == "Ended":
        return "Series has ended", "", False
    last = previous_episode(show)
    last_text = f"last on {air_time(last).astimezone():%d %b %Y}" if last and air_time(last) else ""
    return "No new episodes announced yet", last_text, False


def build_report(shows, config, run_time, briefing_data=None):
    """The results as plain text: used for the file, and sent to the flow as report_text."""
    lines = [f"TVmaze results - {run_time:%Y-%m-%d %H:%M}"]
    if briefing_data:
        lines += ["", "YOUR SHOWS"]
        for item in briefing_data["watchlist"]:
            what, when, _ = watchlist_status(item, run_time, briefing_data["settings"]["days_ahead"])
            name = item["show"]["name"] if item["show"] else str(item["query"])
            lines.append(f"  {name}: {what}{' - ' + when if when else ''}")
        lines += ["", f"BEST OF {briefing_data['settings']['tv_guide_country'].upper()} TV, "
                      f"NEXT {briefing_data['settings']['days_ahead']} DAYS"]
        for episode, aired in briefing_data["guide"]:
            lines.append(f"  {rating_of(episode['show']):.1f}  {episode['show']['name']} - "
                         f"{when_text(aired, run_time)} - {channel_of(episode['show'])}")
        if briefing_data["gems"]:
            lines += ["", "HIDDEN GEMS"]
            lines += ["  " + describe(show) for show in briefing_data["gems"]]
        lines += [""]
    lines += [f"Search: {config['search_term']} (by {config['match_on']}), minimum rating {config['minimum_rating']}",
              ""]
    lines += [describe(show) for show in shows] or ["No shows matched."]
    return "\n".join(lines) + "\n"


def write_results(report, config):
    """Write the report to output_folder/output_file and return the path written."""
    folder = resolve_path(config["output_folder"])
    path = folder / config["output_file"]
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(report)
    except OSError as error:
        raise AutomationError(f"Couldn't write the results file {path}: {error.strerror}") from None
    return path


def build_subject(matches, config, briefing_data):
    """The email subject, so the flow doesn't need to work it out."""
    results = f"{len(matches)} {config['search_term']} shows rated {config['minimum_rating']}+"
    if not briefing_data:
        return f"TVmaze: {results}"
    on_soon = len(briefing_data["upcoming"])
    shows_text = "1 of your shows is on" if on_soon == 1 else f"{on_soon} of your shows are on"
    return f"Your TV briefing: {shows_text} this week · {results}"


# --- Email HTML. Inline styles only, because Outlook ignores most <style> blocks. --------

EMAIL_FONT = "font-family:'Segoe UI',Arial,sans-serif;"
CELL = "padding:8px 12px;border-bottom:1px solid #e5e7eb;font-size:14px;color:#1f2937;"
HEADER_CELL = ("padding:8px 12px;border-bottom:2px solid #d1d5db;font-size:12px;color:#6b7280;"
               "text-transform:uppercase;letter-spacing:0.5px;text-align:left;")
MUTED = "color:#6b7280;"
LINK = "color:#1d4ed8;text-decoration:none;"
SOON = "background:#ecfdf5;color:#065f46;font-weight:600;padding:2px 8px;border-radius:10px;white-space:nowrap;"
NO_WRAP = "white-space:nowrap;"   # keeps dates like "Sat 19 Dec, 18:30 (in 3 days)" on one line
BUTTON = ("display:inline-block;background:#1d4ed8;color:#ffffff;text-decoration:none;font-size:12px;"
          "font-weight:600;padding:5px 10px;border-radius:4px;white-space:nowrap;")


def show_link(show):
    """The show's name, linked to its TVmaze page when it has one."""
    name = html.escape(show["name"])
    return f'<a href="{html.escape(show["url"])}" style="{LINK}">{name}</a>' if show.get("url") else name


def html_table(headers, rows):
    """A simple styled table. headers: [(label, extra style)]. rows: lists of cell HTML (already escaped)."""
    head = "".join(f'<th style="{HEADER_CELL}{style}">{label}</th>' for label, style in headers)
    body = ""
    for number, cells in enumerate(rows, start=1):
        background = "#ffffff" if number % 2 else "#f9fafb"
        body += f'<tr style="background:{background};">' + "".join(
            f'<td style="{CELL}{headers[i][1]}">{cell}</td>' for i, cell in enumerate(cells)) + "</tr>"
    return ('<table cellpadding="0" cellspacing="0" style="border-collapse:collapse;width:100%;">'
            f"<tr>{head}</tr>{body}</table>")


def html_section(title, subtitle, inner):
    return (f'<div style="padding:20px 0 4px 0;">'
            f'<div style="font-size:17px;font-weight:600;color:#111827;">{title}</div>'
            f'<div style="font-size:13px;{MUTED}margin:2px 0 8px 0;">{subtitle}</div>{inner}</div>')


def html_stat_tiles(tiles):
    """A row of big-number tiles: [(number, label)]."""
    cells = [f'<td style="padding:12px 16px;background:#f3f4f6;width:{100 // len(tiles)}%;">'
             f'<div style="font-size:26px;font-weight:700;color:#111827;">{number}</div>'
             f'<div style="font-size:12px;{MUTED}">{html.escape(label)}</div></td>'
             for number, label in tiles]
    spacer = '<td style="width:8px;"></td>'   # a gap between tiles that Outlook respects
    return ('<table cellpadding="0" cellspacing="0" style="width:100%;margin-top:12px;"><tr>'
            + spacer.join(cells) + "</tr></table>")


def html_calendar_buttons(show, episode, now):
    """An 'Add to Outlook' button (plus a small Google link) for an episode that hasn't aired yet."""
    aired = air_time(episode)
    if not show or not aired or aired < now:
        return "–"
    links = calendar_links(show, episode)
    return (f'<a href="{html.escape(links["outlook"])}" style="{BUTTON}">Add to Outlook</a>'
            f'<br><a href="{html.escape(links["google"])}" style="{LINK}font-size:11px;">or Google Calendar</a>')


def html_briefing_sections(data, now):
    """The personal parts of the email: watchlist, TV guide and hidden gems."""
    settings = data["settings"]
    parts = []

    rows = []
    buttons = settings["calendar_buttons"]
    for item in data["watchlist"]:
        what, when, soon = watchlist_status(item, now, settings["days_ahead"])
        show = item["show"]
        name = show_link(show) if show else html.escape(str(item["query"]))
        when_html = f'<span style="{SOON}">{html.escape(when)}</span>' if soon else html.escape(when)
        row = [name, html.escape(what), when_html or "–", html.escape(channel_of(show)) or "–"]
        if buttons:
            row.append(html_calendar_buttons(show, next_episode(show), now))
        rows.append(row)
    if rows:
        columns = [("Show", "font-weight:600;"), ("Next episode", ""), ("When", NO_WRAP), ("Channel", MUTED)]
        subtitle = f"When your watchlist is next on. Highlighted: on in the next {settings['days_ahead']} days."
        if buttons:
            columns.append(("Calendar", "white-space:nowrap;"))
            subtitle += " Want a reminder? Click Add, check the details, and save. Nothing is added unless you do."
        parts.append(html_section("Your shows", subtitle, html_table(columns, rows)))

    if data["guide"]:
        rows = [[f'{rating_of(episode["show"]):.1f}', show_link(episode["show"]),
                 html.escape(episode_label(episode)), html.escape(when_text(aired, now)),
                 html.escape(channel_of(episode["show"])) or "–"]
                for episode, aired in data["guide"]]
        parts.append(html_section(
            f"Best of {html.escape(settings['tv_guide_country'].upper())} TV this week",
            f"The highest-rated shows in the broadcast schedule over the next {settings['days_ahead']} days.",
            html_table([("Rating", "text-align:center;font-weight:600;"), ("Show", "font-weight:600;"),
                        ("Episode", ""), ("When", NO_WRAP), ("Channel", MUTED)], rows)))

    if data["gems"]:
        rows = [[f"{rating_of(show):.1f}", show_link(show), html.escape(", ".join(show.get("genres") or [])) or "–",
                 html.escape((show.get("premiered") or "")[:4]) or "–", f'{show["weight"]}/100']
                for show in data["gems"]]
        parts.append(html_section(
            "Hidden gems",
            "Rated as highly as the big names in your results, but far less popular on TVmaze.",
            html_table([("Rating", "text-align:center;font-weight:600;"), ("Show", "font-weight:600;"),
                        ("Genres", ""), ("Year", MUTED), ("Popularity", MUTED)], rows)))
    return "".join(parts)


def build_report_html(shows, config, run_time, checked_count, briefing_data=None):
    """The whole email body as HTML, sent to the flow as report_html.

    Every value from TVmaze is escaped, so a show name containing < or & can't break the email.
    """
    e = html.escape
    rows = [[str(number), show_link(show),
             f"{rating_of(show):.1f}" if rating_of(show) is not None else "–",
             e(", ".join(show.get("genres") or [])) or "–",
             e((show.get("premiered") or "")[:4]) or "–",
             e(channel_of(show)) or "–"]
            for number, show in enumerate(shows, start=1)]
    if rows:
        results_table = html_table([("#", "color:#9ca3af;"), ("Show", "font-weight:600;"),
                                    ("Rating", "text-align:center;font-weight:600;"), ("Genres", ""),
                                    ("Year", "color:#4b5563;"), ("Channel", "color:#4b5563;")], rows)
    else:
        results_table = (f'<p style="{CELL}border:none;">No shows matched this time. '
                         "Try a lower minimum_rating or check the search_term in config.json.</p>")

    results_title = f"{len(shows)} {e(str(config['search_term']))} shows rated {e(str(config['minimum_rating']))}+"
    if briefing_data:
        title = "Your TV briefing"
        tiles = html_stat_tiles([(len(briefing_data["upcoming"]), "of your shows on this week"),
                                 (len(briefing_data["guide"]),
                                  f"top picks on {briefing_data['settings']['tv_guide_country'].upper()} TV"),
                                 (len(shows), f"{config['search_term']} shows rated {config['minimum_rating']}+")])
        body = (tiles + html_briefing_sections(briefing_data, run_time)
                + html_section(f"All {results_title}", "Best rated first.", results_table))
    else:
        title, body = results_title, f'<div style="padding:8px 0;">{results_table}</div>'

    return (
        f'<div style="{EMAIL_FONT}max-width:900px;">'
        '<div style="background:#1f2937;color:#ffffff;padding:16px 20px;">'
        f'<div style="font-size:20px;font-weight:600;">{title}</div>'
        f'<div style="font-size:13px;color:#d1d5db;margin-top:4px;">'
        f'TVmaze &middot; {run_time.astimezone():%d %b %Y, %H:%M} &middot; '
        f'checked {checked_count} shows by {e(config["match_on"])}</div>'
        "</div>"
        f"{body}"
        '<div style="font-size:12px;color:#9ca3af;padding:16px 0;">'
        "Sent by the TVmaze automation (tvmaze_automation.py). Show data from TVmaze.com. "
        "Settings, including your watchlist, are in config.json.</div>"
        "</div>")


def build_flow_payload(shows, config, run_time, report, report_html, subject=""):
    """The JSON body the flow expects. Its shape must match the flow trigger's schema.

    calendar_events is always empty: the flow no longer creates calendar entries itself.
    Readers add episodes with the "Add to calendar" buttons in the email instead. The field
    stays because the flow's schema still lists it.
    """
    return {
        "search_term": config["search_term"],
        "match_on": config["match_on"],
        "minimum_rating": config["minimum_rating"],
        "match_count": len(shows),
        "generated_at": f"{run_time.astimezone():%Y-%m-%d %H:%M:%S}",
        "subject": subject,
        "shows": [{"name": show["name"],
                   "rating": rating_of(show),
                   "genres": ", ".join(show.get("genres") or [])}
                  for show in shows],
        "calendar_events": [],
        "report_text": report,
        "report_html": report_html,
    }


def send_to_flow(payload, flow_url):
    """POST the results to the Power Automate flow and return the HTTP status code.

    Error messages deliberately never include the URL or the underlying exception text,
    because both can contain the flow's secret key and they end up in the log.
    """
    try:
        response = requests.post(flow_url, json=payload, timeout=FLOW_TIMEOUT_SECONDS)
    except requests.exceptions.Timeout:
        raise AutomationError("Power Automate took too long to accept the results.") from None
    except requests.exceptions.RequestException:
        raise AutomationError("Couldn't reach Power Automate. Check the internet connection "
                              f"and the {FLOW_URL_SETTING} value.") from None
    if not response.ok:
        # Power Automate's error body explains the problem (e.g. flow turned off) and holds no secrets
        detail = response.text[:300].replace("\n", " ")
        raise AutomationError(f"Power Automate rejected the results: HTTP {response.status_code}. {detail}")
    return response.status_code


# =====================================================================================
# Main
# =====================================================================================

def main():
    """Load the settings, fetch, filter, build the briefing, save, send, and print a short summary.

    print() is for the person watching the terminal; logging is the permanent record
    a support team can read the next morning.
    """
    start_logging()
    logging.info("Script started")
    options = read_options()
    config_path = resolve_path(options.config)
    # What happened, for --summary. Filled in as the run goes, so a failure still reports what it got to.
    summary = {"ok": False, "sent": False, "checked": None, "matched": None, "subject": None,
               "upcoming": [], "tv_picks": None, "hidden_gems": None, "error": None}
    try:
        config = apply_overrides(load_config(config_path), options)
        briefing = load_briefing_settings(config)
        logging.info(f"Configuration loaded from {config_path.name}")
        overrides = {name: value for name, value in vars(options).items()
                     if name != "config" and value not in (None, False)}
        if overrides:
            logging.info(f"Command-line overrides: {overrides}")
        logging.info(f"Search term: {config['search_term']} (by {config['match_on']}), "
                     f"minimum rating {config['minimum_rating']}")
        print(f"Config:  {config_path.name}")
        print(f"Search:  {config['search_term']} (by {config['match_on']}), minimum rating {config['minimum_rating']}")

        now = datetime.now(timezone.utc)
        shows = fetch_shows(config)
        logging.info(f"Shows returned: {len(shows)}")
        matches = filter_shows(shows, config)
        logging.info(f"Shows matched: {len(matches)}")
        if not matches:
            logging.warning("No shows matched - check search_term and minimum_rating")
        summary.update(checked=len(shows), matched=len(matches))
        print(f"Checked: {len(shows)} shows from TVmaze")
        print(f"Matched: {len(matches)}")
        for show in matches[:5]:
            print("   " + describe(show))
        if len(matches) > 5:
            print(f"   ...and {len(matches) - 5} more")

        briefing_data = None
        if briefing:
            briefing_data = build_briefing(briefing, config, matches, now)
            found = sum(1 for item in briefing_data["watchlist"] if item["show"])
            for item in briefing_data["watchlist"]:
                if not item["show"]:
                    logging.warning(f'Watchlist show not found on TVmaze: "{item["query"]}"')
            logging.info(f"Briefing: watchlist {found}/{len(briefing['watchlist'])} found, "
                         f"{len(briefing_data['upcoming'])} on in the next {briefing['days_ahead']} days, "
                         f"{len(briefing_data['guide'])} TV guide picks, {len(briefing_data['gems'])} hidden gems, "
                         f"calendar buttons {'on' if briefing['calendar_buttons'] else 'off'}")
            print(f"Briefing: {len(briefing_data['upcoming'])} of your shows on this week, "
                  f"{len(briefing_data['guide'])} TV picks, {len(briefing_data['gems'])} hidden gems")
            for item in briefing_data["upcoming"]:
                episode = next_episode(item["show"])
                print(f"   {item['show']['name']}: {when_text(air_time(episode), now)}")
            summary.update(tv_picks=len(briefing_data["guide"]), hidden_gems=len(briefing_data["gems"]),
                           upcoming=[{"show": item["show"]["name"],
                                      "episode": episode_label(next_episode(item["show"])),
                                      "when": when_text(air_time(next_episode(item["show"])), now),
                                      "channel": channel_of(item["show"])}
                                     for item in briefing_data["upcoming"]])

        report = build_report(matches, config, now, briefing_data)
        path = write_results(report, config)
        logging.info(f"Results written to {path}")
        print(f"Saved:   {path}")

        subject = build_subject(matches, config, briefing_data)
        summary["subject"] = subject
        if config["send_to_flow"]:
            flow_url = read_flow_url()
            payload = build_flow_payload(matches, config, now, report,
                                         build_report_html(matches, config, now, len(shows), briefing_data),
                                         subject)
            status = send_to_flow(payload, flow_url)
            summary["sent"] = True
            logging.info(f"Results sent to Power Automate (HTTP {status})")
            print(f"Sent:    to Power Automate (HTTP {status}) - check your inbox")
        else:
            logging.info("send_to_flow is off - results not sent to Power Automate")
    except AutomationError as error:
        logging.error(f"Error: {error}")
        logging.info("Script stopped with an error")
        print(f"Stopped: {error}")
        summary["error"] = str(error)
        print_summary(options, summary)
        sys.exit(1)  # a non-zero exit code tells a scheduler or flow that the run failed
    except Exception:
        # Something we didn't plan for: keep the full technical detail in the log for whoever fixes it
        logging.exception("Unexpected error")
        print(f"Stopped: something unexpected went wrong. Details are in {LOG_FILE}")
        summary["error"] = f"Something unexpected went wrong. Details are in {LOG_FILE.name}."
        print_summary(options, summary)
        sys.exit(1)

    logging.info("Script completed successfully")
    summary["ok"] = True
    print_summary(options, summary)


def print_summary(options, summary):
    """With --summary, end with one line other programs can read: SUMMARY {json}.

    Holds counts, the subject and any error message, never the flow URL.
    """
    if options.summary:
        print("SUMMARY " + json.dumps(summary, ensure_ascii=True))


if __name__ == "__main__":
    main()
