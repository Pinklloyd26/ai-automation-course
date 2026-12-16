"""
TVmaze automation: find TV shows that match a search and a minimum rating, and save them to a file.

Every setting a business user might change lives in config.json, not in this code:
what to search for, how to match it, the rating threshold and where the results go.
Change config.json and run again - no code changes needed.

Run it from anywhere:
    python 04-tvmaze/automation/tvmaze_automation.py
    python 04-tvmaze/automation/tvmaze_automation.py --config config.scifi.json
    python 04-tvmaze/automation/tvmaze_automation.py --minimum-rating 9     (one-off override)

The email address for notifications is deliberately NOT here: Python writes the file,
and the Power Automate flow watching the output folder decides who receives it.
"""

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

import requests

# Developer settings: technical details a business user would never need to change,
# so they stay in the code as named constants rather than going in config.json.
SCRIPT_FOLDER = Path(__file__).resolve().parent  # find files next to this script, wherever it's run from
DEFAULT_CONFIG_FILE = "config.json"
TIMEOUT_SECONDS = 10
REQUIRED_SETTINGS = ["api_root", "search_term", "match_on", "pages_to_scan",
                     "minimum_rating", "include_unrated", "output_folder", "output_file"]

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
    return config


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


def write_results(shows, config):
    """Write the matching shows to output_folder/output_file and return the path written."""
    folder = resolve_path(config["output_folder"])
    path = folder / config["output_file"]
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as file:
            file.write(f"TVmaze results - {datetime.now():%Y-%m-%d %H:%M}\n")
            file.write(f"Search: {config['search_term']} (by {config['match_on']}), "
                       f"minimum rating {config['minimum_rating']}\n\n")
            for show in shows:
                file.write(describe(show) + "\n")
            if not shows:
                file.write("No shows matched.\n")
    except OSError as error:
        raise AutomationError(f"Couldn't write the results file {path}: {error.strerror}") from None
    return path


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
        path = write_results(matches, config)
        logging.info(f"Results written to {path}")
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

    print(f"Checked: {len(shows)} shows from TVmaze")
    print(f"Matched: {len(matches)}")
    for show in matches[:5]:
        print("   " + describe(show))
    if len(matches) > 5:
        print(f"   ...and {len(matches) - 5} more")
    print(f"Saved:   {path}")


if __name__ == "__main__":
    main()
