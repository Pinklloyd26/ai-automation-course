"""
TVmaze lookup: a small command-line script that shows how a call to the TVmaze API works.

It's the "Using AI to generate API code" exercise, kept separate from the Showfinder
app so each step is visible in the output:

  1. THE REQUEST   - the exact URL requests.get() sends
  2. THE RESPONSE  - status code, time taken, size, and the top-level JSON keys
  3. THE DATA      - values read out of the JSON, each labelled with where it came from
  4. --raw         - optionally, the JSON exactly as TVmaze sent it

Run it from the course folder:
    python 04-tvmaze/scripts/tvmaze_lookup.py "the odyssey"
    python 04-tvmaze/scripts/tvmaze_lookup.py "the odyssey" --raw
or with no show name, and it will ask you for one.
"""

import json
import re
import sys

import requests

# TVmaze's "single search" address returns the one best match for a name.
# embed=cast asks it to include the cast in the same reply (one call, not two).
SEARCH_URL = "https://api.tvmaze.com/singlesearch/shows"
TIMEOUT_SECONDS = 10
CAST_TO_SHOW = 8
RAW_CAST_SAMPLE = 2  # --raw shows only a couple of cast entries, or The Simpsons fills the screen


# =====================================================================================
# Calling the API
# =====================================================================================

def call_tvmaze(name):
    """Send the request to TVmaze and return the response object (not yet decoded)."""
    return requests.get(
        SEARCH_URL,
        params={"q": name, "embed": "cast"},  # requests adds ?q=...&embed=cast for us
        timeout=TIMEOUT_SECONDS,               # never wait forever
    )


def print_request_and_response(response):
    """Show what was sent and what came back, before we dig into the data."""
    print()
    print("1. THE REQUEST")
    print(f"   {response.request.method} {response.url}")  # the full URL requests built
    print()
    print("2. THE RESPONSE")
    print(f"   Status:  {response.status_code} {response.reason}")
    print(f"   Type:    {response.headers.get('Content-Type')}")
    print(f"   Took:    {response.elapsed.total_seconds() * 1000:.0f} ms")
    print(f"   Size:    {len(response.content) / 1024:.1f} KB")


def print_json_shape(show):
    """List the top-level keys of the decoded JSON, so you can see what's available."""
    print(f"   Python type after .json(): {type(show).__name__} with {len(show)} keys")
    print(f"   Keys: {', '.join(show.keys())}")


# =====================================================================================
# Reading values out of the JSON
# =====================================================================================

def plain_text(html):
    """TVmaze summaries contain HTML tags like <p> and <b>; strip them out."""
    return re.sub(r"<[^>]+>", "", html or "").strip()


def years_text(show):
    """Turn the premiere and end dates into '1997', '1989-now' or '2011-2019'."""
    start = (show.get("premiered") or "????")[:4]  # dates look like "1997-05-18"
    end = (show.get("ended") or "")[:4]
    if end == start:
        return start
    if end:
        return f"{start}-{end}"
    return f"{start}-now" if show.get("status") == "Running" else start


def print_field(label, value, json_path):
    """Print one value with the JSON path it was read from, e.g. Rating: 6.3  <- rating.average"""
    print(f"   {label + ':':<10}{str(value):<32}<- {json_path}")


def print_show(show):
    """Print the main facts about a show, labelling where each one lives in the JSON."""
    # .get() returns None instead of crashing when TVmaze leaves a field empty
    rating = (show.get("rating") or {}).get("average")
    network = show.get("network") or show.get("webChannel") or {}

    print()
    print("3. THE DATA (value  <-  where it is in the JSON)")
    print_field("Name", show["name"], 'show["name"]')
    print_field("Years", years_text(show), 'show["premiered"], show["ended"]')
    print_field("Channel", network.get("name", "Unknown"), 'show["network"]["name"]')
    print_field("Status", show.get("status", "Unknown"), 'show["status"]')
    print_field("Genres", ", ".join(show.get("genres") or []) or "None listed", 'show["genres"]  (a list)')
    print_field("Rating", rating if rating is not None else "Not rated", 'show["rating"]["average"]')
    print_field("ID", show["id"], 'show["id"]  (Showfinder uses this in /shows/{id})')
    print(f"   {'Link:':<10}{show.get('url')}")
    print(f"   {'':<10}<- show[\"url\"]")
    print()
    print('   Summary  <- show["summary"]  (HTML tags stripped)')
    print("   " + (plain_text(show.get("summary")) or "No summary."))

    # The cast arrives inside "_embedded" because we asked for embed=cast
    cast = show.get("_embedded", {}).get("cast", [])
    if cast:
        print()
        print('   Cast  <- show["_embedded"]["cast"][n]["person"]["name"] / ["character"]["name"]')
        for member in cast[:CAST_TO_SHOW]:
            print(f"     {member['person']['name']} as {member['character']['name']}")
        if len(cast) > CAST_TO_SHOW:
            print(f"     ...and {len(cast) - CAST_TO_SHOW} more")


def print_raw(show):
    """Print the JSON as TVmaze sent it, with the cast trimmed to a sample."""
    sample = dict(show)
    cast = show.get("_embedded", {}).get("cast", [])
    sample["_embedded"] = {"cast": cast[:RAW_CAST_SAMPLE]}
    print()
    print(f"4. THE RAW JSON (cast trimmed to {RAW_CAST_SAMPLE} of {len(cast)})")
    print(json.dumps(sample, indent=2, ensure_ascii=False))


# =====================================================================================
# Main
# =====================================================================================

def main():
    """Get a show name, call TVmaze, and show each step - with a clear message if anything fails."""
    args = sys.argv[1:]
    show_raw = "--raw" in args
    name = " ".join(a for a in args if a != "--raw").strip() or input("Which show? ").strip()
    if not name:
        print("No show name given.")
        return

    try:
        response = call_tvmaze(name)
        print_request_and_response(response)
        if response.status_code == 404:
            print(f'\n   404 is TVmaze\'s way of saying no show matches "{name}".')
            return
        response.raise_for_status()  # any other 4xx/5xx becomes an exception
        show = response.json()       # JSON text -> Python dictionary
    except requests.exceptions.Timeout:
        print("TVmaze took too long to answer. Try again in a moment.")
        return
    except requests.exceptions.ConnectionError:
        print("Couldn't reach TVmaze. Check your internet connection.")
        return
    except requests.exceptions.HTTPError as error:
        if error.response.status_code == 429:
            print("\n   429: TVmaze is rate-limiting us (too many requests). Wait a few seconds.")
        else:
            print(f"\n   TVmaze replied with an error: {error.response.status_code}")
        return
    except ValueError:
        print("TVmaze sent back something that wasn't valid JSON.")
        return

    print_json_shape(show)
    print_show(show)
    if show_raw:
        print_raw(show)


if __name__ == "__main__":
    main()
