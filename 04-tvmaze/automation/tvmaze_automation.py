"""
TVmaze automation: find TV shows that match a search and a minimum rating, and save them to a file.

Every setting a business user might change lives in config.json, not in this code:
what to search for, how to match it, the rating threshold and where the results go.
Change config.json and run again - no code changes needed.

Run it from anywhere:
    python 04-tvmaze/automation/tvmaze_automation.py
    python 04-tvmaze/automation/tvmaze_automation.py --config config.scifi.json
    python 04-tvmaze/automation/tvmaze_automation.py --minimum-rating 9     (one-off override)

Power Automate: when send_to_flow is true, the results are also POSTed to a Power Automate
flow ("When an HTTP request is received"), which emails them. The flow's URL contains a
secret key, so it is NOT in config.json: it comes from the TVMAZE_FLOW_URL environment
variable, or from a .env file next to this script (git-ignored). See .env.example.
The email address is deliberately not here either: the flow decides who receives it.
"""

import argparse
import html
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import requests

# Developer settings: technical details a business user would never need to change,
# so they stay in the code as named constants rather than going in config.json.
SCRIPT_FOLDER = Path(__file__).resolve().parent  # find files next to this script, wherever it's run from
DEFAULT_CONFIG_FILE = "config.json"
TIMEOUT_SECONDS = 10
FLOW_TIMEOUT_SECONDS = 30            # Power Automate can be slower to accept a request than TVmaze
FLOW_URL_SETTING = "TVMAZE_FLOW_URL"  # name of the environment variable / .env entry holding the flow URL
SECRETS_FILE = SCRIPT_FOLDER / ".env"
REQUIRED_SETTINGS = ["api_root", "search_term", "match_on", "pages_to_scan",
                     "minimum_rating", "include_unrated", "output_folder", "output_file",
                     "send_to_flow"]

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

def get_json(url, params=None):
    """GET one TVmaze address and return the decoded JSON, turning network problems into clear messages."""
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.Timeout:
        raise AutomationError("TVmaze took too long to answer.") from None
    except requests.exceptions.ConnectionError:
        raise AutomationError("Couldn't reach TVmaze. Check the internet connection and api_root.") from None
    except requests.exceptions.HTTPError as error:
        raise AutomationError(f"TVmaze replied with an error: {error.response.status_code} for {error.response.url}") from None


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


# =====================================================================================
# 4. Output
# =====================================================================================

def describe(show):
    """One line of the results file, e.g. ' 8.8  Person of Interest  (Action, Crime, Science-Fiction)'."""
    rating = rating_of(show)
    rating_text = f"{rating:4.1f}" if rating is not None else " n/a"
    return f"{rating_text}  {show['name']}  ({', '.join(show.get('genres') or []) or 'no genres listed'})"


def build_report(shows, config, run_time):
    """The results as plain text: used for the file, and sent to the flow as report_text."""
    lines = [f"TVmaze results - {run_time:%Y-%m-%d %H:%M}",
             f"Search: {config['search_term']} (by {config['match_on']}), minimum rating {config['minimum_rating']}",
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


def channel_of(show):
    """Where the show aired, e.g. 'Channel 4 (GB)' or 'Netflix'. Tells apart same-named shows."""
    channel = show.get("network") or show.get("webChannel") or {}
    name = channel.get("name")
    country = (channel.get("country") or {}).get("code")
    if not name:
        return ""
    return f"{name} ({country})" if country else name


# Email styling. Inline styles only, because Outlook ignores most <style> blocks.
EMAIL_FONT = "font-family:'Segoe UI',Arial,sans-serif;"
CELL = "padding:8px 12px;border-bottom:1px solid #e5e7eb;font-size:14px;color:#1f2937;"
HEADER_CELL = ("padding:8px 12px;border-bottom:2px solid #d1d5db;font-size:12px;color:#6b7280;"
               "text-transform:uppercase;letter-spacing:0.5px;text-align:left;")


def build_report_html(shows, config, run_time, checked_count):
    """The results as a styled HTML email body, sent to the flow as report_html.

    Every value from TVmaze is escaped, so a show name containing < or & can't break the email.
    """
    e = html.escape
    rows = []
    for number, show in enumerate(shows, start=1):
        rating = rating_of(show)
        background = "#ffffff" if number % 2 else "#f9fafb"
        name = e(show["name"])
        if show.get("url"):
            name = f'<a href="{e(show["url"])}" style="color:#1d4ed8;text-decoration:none;">{name}</a>'
        rows.append(
            f'<tr style="background:{background};">'
            f'<td style="{CELL}color:#9ca3af;">{number}</td>'
            f'<td style="{CELL}font-weight:600;">{name}</td>'
            f'<td style="{CELL}text-align:center;font-weight:600;">{f"{rating:.1f}" if rating is not None else "–"}</td>'
            f'<td style="{CELL}">{e(", ".join(show.get("genres") or [])) or "–"}</td>'
            f'<td style="{CELL}color:#4b5563;">{e((show.get("premiered") or "")[:4]) or "–"}</td>'
            f'<td style="{CELL}color:#4b5563;">{e(channel_of(show)) or "–"}</td>'
            "</tr>")

    if rows:
        table = (
            '<table cellpadding="0" cellspacing="0" style="border-collapse:collapse;width:100%;">'
            "<tr>"
            f'<th style="{HEADER_CELL}">#</th><th style="{HEADER_CELL}">Show</th>'
            f'<th style="{HEADER_CELL}text-align:center;">Rating</th><th style="{HEADER_CELL}">Genres</th>'
            f'<th style="{HEADER_CELL}">Year</th><th style="{HEADER_CELL}">Channel</th>'
            "</tr>" + "".join(rows) + "</table>")
    else:
        table = (f'<p style="{CELL}border:none;">No shows matched this time. '
                 "Try a lower minimum_rating or check the search_term in config.json.</p>")

    unit = "show" if len(shows) == 1 else "shows"
    return (
        f'<div style="{EMAIL_FONT}max-width:900px;">'
        '<div style="background:#1f2937;color:#ffffff;padding:16px 20px;">'
        f'<div style="font-size:20px;font-weight:600;">{len(shows)} {e(str(config["search_term"]))} {unit} '
        f'rated {e(str(config["minimum_rating"]))}+</div>'
        f'<div style="font-size:13px;color:#d1d5db;margin-top:4px;">'
        f'TVmaze results &middot; {run_time:%d %b %Y, %H:%M} &middot; '
        f'checked {checked_count} shows by {e(config["match_on"])}, best rated first</div>'
        "</div>"
        f'<div style="padding:8px 0;">{table}</div>'
        '<div style="font-size:12px;color:#9ca3af;padding:12px 0;">'
        "Sent by the TVmaze automation (tvmaze_automation.py). Show data from TVmaze.com. "
        "Settings are in config.json.</div>"
        "</div>")


def build_flow_payload(shows, config, run_time, report, report_html):
    """The JSON body the flow expects. Its shape must match the flow trigger's schema."""
    return {
        "search_term": config["search_term"],
        "match_on": config["match_on"],
        "minimum_rating": config["minimum_rating"],
        "match_count": len(shows),
        "generated_at": f"{run_time:%Y-%m-%d %H:%M:%S}",
        "shows": [{"name": show["name"],
                   "rating": rating_of(show),
                   "genres": ", ".join(show.get("genres") or [])}
                  for show in shows],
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
    """Load the settings, fetch, filter, save, and print a short summary.

    print() is for the person watching the terminal; logging is the permanent record
    a support team can read the next morning.
    """
    start_logging()
    logging.info("Script started")
    options = read_options()
    config_path = resolve_path(options.config)
    try:
        config = apply_overrides(load_config(config_path), options)
        logging.info(f"Configuration loaded from {config_path.name}")
        overrides = {name: value for name, value in vars(options).items() if name != "config" and value is not None}
        if overrides:
            logging.info(f"Command-line overrides: {overrides}")
        logging.info(f"Search term: {config['search_term']} (by {config['match_on']}), "
                     f"minimum rating {config['minimum_rating']}")
        print(f"Config:  {config_path.name}")
        print(f"Search:  {config['search_term']} (by {config['match_on']}), minimum rating {config['minimum_rating']}")

        shows = fetch_shows(config)
        logging.info(f"Shows returned: {len(shows)}")
        matches = filter_shows(shows, config)
        logging.info(f"Shows matched: {len(matches)}")
        if not matches:
            logging.warning("No shows matched - check search_term and minimum_rating")
        print(f"Checked: {len(shows)} shows from TVmaze")
        print(f"Matched: {len(matches)}")
        for show in matches[:5]:
            print("   " + describe(show))
        if len(matches) > 5:
            print(f"   ...and {len(matches) - 5} more")
        run_time = datetime.now()
        report = build_report(matches, config, run_time)
        path = write_results(report, config)
        logging.info(f"Results written to {path}")
        print(f"Saved:   {path}")

        if config["send_to_flow"]:
            flow_url = read_flow_url()
            report_html = build_report_html(matches, config, run_time, len(shows))
            status = send_to_flow(build_flow_payload(matches, config, run_time, report, report_html), flow_url)
            logging.info(f"Results sent to Power Automate (HTTP {status})")
            print(f"Sent:    to Power Automate (HTTP {status}) - check your inbox")
        else:
            logging.info("send_to_flow is off - results not sent to Power Automate")
    except AutomationError as error:
        logging.error(f"Error: {error}")
        logging.info("Script stopped with an error")
        print(f"Stopped: {error}")
        sys.exit(1)  # a non-zero exit code tells a scheduler or flow that the run failed
    except Exception:
        # Something we didn't plan for: keep the full technical detail in the log for whoever fixes it
        logging.exception("Unexpected error")
        print(f"Stopped: something unexpected went wrong. Details are in {LOG_FILE}")
        sys.exit(1)

    logging.info("Script completed successfully")


if __name__ == "__main__":
    main()
