"""Get today's weather and the next 6 days for a location you choose.

Run it from the course folder:  python 03-weather-forecast\\scripts\\weather_forecast.py
It asks for a location. (You can also give one straight away:  ... weather_forecast.py "Wells")

Data comes from Open-Meteo (open-meteo.com): free, no account or API key needed.
Usually two requests per run: one to find the place, one to get its 7-day forecast.
A misspelt place name can take a few more while it looks for similar spellings.
"""
import difflib
import re
import sys
from datetime import date

import requests

from weather_summary import write_summary

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = 15  # seconds to wait for the weather service before giving up

# Open-Meteo describes the weather with standard WMO codes; these turn them into words.
WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Light freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Light freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Heavy showers",
    85: "Light snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Thunderstorm, heavy hail",
}


COUNTRY_ALIASES = {"uk": "gb", "britain": "gb", "great britain": "gb", "usa": "us", "america": "us"}
SIMILAR_ENOUGH = 0.75  # how alike a spelling must be (0 to 1) to suggest it as "did you mean"
MAX_RETRIES = 5        # most extra lookups to spend hunting for a misspelt name


def lookup(name):
    """One request to the place-name service. Returns every match (up to 100)."""
    if len(name.strip()) < 2:
        return []
    response = requests.get(GEOCODE_URL, timeout=TIMEOUT,
                            params={"name": name.strip(), "count": 100, "language": "en", "format": "json"})
    response.raise_for_status()
    return response.json().get("results", [])


def matches_hint(place, hint):
    """Does a place fit a hint like 'UK', 'Scotland' or 'Somerset'?"""
    hint = hint.strip().lower()
    code = COUNTRY_ALIASES.get(hint, hint)
    return (place.get("country_code", "").lower() == code
            or any(hint in (place.get(field) or "").lower()
                   for field in ("country", "admin1", "admin2", "admin3")))


def letters(text):
    return re.sub(r"[^a-z]", "", text.lower())  # "Weston-super-Mare" -> "westonsupermare"


def spelling_suggestions(name):
    """No exact match: search on the first few letters, keep names spelled like the one typed.

    'Glasgw' -> searches 'Glasg' -> finds 'Glasgow'. Uses the same online service; no database.
    """
    # Drop the last letter or two first (most typos are near the end), then jump back to
    # 6, 5, 4 letters (catches missing hyphens: 'Westonsupermare' -> 'Weston'). At most 5 lookups.
    cuts = []
    for cut in [len(name) - 1, len(name) - 2, 6, 5, 4]:
        if 4 <= cut < len(name) and cut not in cuts:
            cuts.append(cut)
    for cut in cuts[:MAX_RETRIES]:
        found = [p for p in lookup(name[:cut])
                 if difflib.SequenceMatcher(None, letters(name), letters(p["name"])).ratio() >= SIMILAR_ENOUGH]
        if found:
            return found
    return []


def find_places(search):
    """Find the places someone might mean. Returns (places, was_a_guess).

    Tries, in order, stopping as soon as something is found:
      1. the name as typed, narrowed by any hint after a comma ("Wells, UK")
      2. the last word(s) as a hint, for "Glasgow Scotland" typed without a comma
      3. similar spellings, for typos like "Glasgw"
    """
    name, _, hint = (part.strip() for part in search.partition(","))
    places, was_a_guess = lookup(name), False

    if not places and not hint and " " in name:
        words = name.split()
        for k in range(len(words) - 1, 0, -1):
            first, rest = " ".join(words[:k]), " ".join(words[k:])
            narrowed = [p for p in lookup(first) if matches_hint(p, rest)]
            if narrowed:
                places, name, hint = narrowed, first, ""
                break

    if not places:
        places, was_a_guess = spelling_suggestions(name), True

    if hint:
        places = [p for p in places if matches_hint(p, hint)]

    # Biggest places first (otherwise small US towns often beat the UK place you meant),
    # then drop repeats that would read the same in the list.
    places.sort(key=lambda p: p.get("population") or 0, reverse=True)
    unique = {}
    for p in places:
        unique.setdefault(describe(p), p)
    return list(unique.values())[:5], was_a_guess


def describe(place):
    """e.g. 'Wells, Somerset, England, United Kingdom'"""
    parts = []
    for part in [place.get("name"), place.get("admin2"), place.get("admin1"), place.get("country")]:
        if part and part not in parts:  # skip repeats, e.g. "Madrid, Madrid, Madrid"
            parts.append(part)
    return ", ".join(parts)


def choose(places, was_a_guess):
    """Let the user pick from the matches. Returns a place, or None to search again.

    A single exact match is used straight away; a spelling guess is always confirmed.
    """
    if len(places) == 1 and not was_a_guess:
        return places[0]
    print("\nNo exact match. Did you mean:" if was_a_guess else "\nFound more than one match:")
    for number, place in enumerate(places, start=1):
        print(f"  {number}. {describe(place)}")
    print("  0. None of these, search again")
    while True:
        try:
            choices = "1" if len(places) == 1 else f"1-{len(places)}"
            answer = input(f"Which one? ({choices}, 0 to search again, Enter for 1): ").strip()
        except EOFError:  # nobody there to answer (e.g. run from another program): take the top match
            print()
            return places[0]
        if answer == "":
            return places[0]
        if answer == "0":
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(places):
            return places[int(answer) - 1]
        print("Please type one of the numbers shown.")


def ask_for_place(first_try):
    """Keep asking until we have a place. Returns None if there's nobody to ask."""
    search = first_try
    while True:
        while not search:
            try:
                search = input("Which location? (e.g. Wells, or Wells, Somerset) ").strip()
            except EOFError:
                return None
        places, was_a_guess = find_places(search)
        if not places:
            print(f"Couldn't find '{search}'. Check the spelling (especially the first few letters), "
                  "try a nearby town, or loosen the part after the comma.\n")
        else:
            place = choose(places, was_a_guess)
            if place:
                return place
        search = ""  # ask again


def get_forecast(place):
    """Get 7 days (today + 6) of daily weather for a place."""
    response = requests.get(FORECAST_URL, timeout=TIMEOUT, params={
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "daily": ",".join([
            "weather_code", "temperature_2m_max", "temperature_2m_min",
            "precipitation_probability_max", "precipitation_sum", "wind_speed_10m_max",
        ]),
        "forecast_days": 7,
        "timezone": "auto",        # days follow the location's own local time
        "wind_speed_unit": "mph",
    })
    response.raise_for_status()
    return response.json()["daily"]


def show(value, unit="", decimals=0):
    """Format a number, or show a dash if the service had no figure."""
    if value is None:
        return "-"
    value = round(value, decimals) + 0.0  # + 0.0 turns -0 into 0, so -0.3°C shows as 0°C
    return f"{value:.{decimals}f}{unit}"


def print_forecast(place, daily):
    print(f"\n7-day forecast for {describe(place)}\n")
    print(f"{'Day':<11}{'Weather':<22}{'High':>6}{'Low':>6}{'Rain chance':>13}{'Rain':>8}{'Wind':>9}")
    print("-" * 75)
    for i, day in enumerate(daily["time"]):
        when = date.fromisoformat(day)
        label = "Today" if i == 0 else when.strftime("%a %d %b")
        weather = WEATHER_CODES.get(daily["weather_code"][i], "Unknown")
        print(f"{label:<11}{weather:<22}"
              f"{show(daily['temperature_2m_max'][i], '°C'):>6}"
              f"{show(daily['temperature_2m_min'][i], '°C'):>6}"
              f"{show(daily['precipitation_probability_max'][i], '%'):>13}"
              f"{show(daily['precipitation_sum'][i], 'mm', 1):>8}"
              f"{show(daily['wind_speed_10m_max'][i], 'mph'):>9}")
    print("\nHigh/Low = max/min temperature. Wind = strongest sustained wind. Source: Open-Meteo")


def main():
    # Use a location given on the command line, otherwise ask for one.
    try:
        place = ask_for_place(" ".join(sys.argv[1:]).strip())
        if place is None:
            print("\nNo location found.")
            sys.exit(1)
        daily = get_forecast(place)
    except requests.RequestException as error:
        print(f"Couldn't get the weather right now: {error}")
        sys.exit(1)

    print_forecast(place, daily)
    print("\nTHE WEEK AHEAD\n" + write_summary(place["name"], daily, WEATHER_CODES))


if __name__ == "__main__":
    main()
