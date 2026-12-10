"""Talk to the TVmaze API and turn its replies into tidy, display-ready data.

This file is the "data and logic" part of the app: no web server and no HTML here.
tvmaze_app.py serves what these functions return to the web page.

TVmaze API: https://www.tvmaze.com/api (free, no key needed, about 20 calls per 10 seconds).
Its data is licensed CC BY-SA, so the page credits TVmaze.
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from statistics import mean

API_ROOT = "https://api.tvmaze.com"
USER_AGENT = "ai-automation-course-showfinder/1.0"
TIMEOUT_SECONDS = 10
CACHE_SECONDS = 3600          # TVmaze says its replies can be cached for an hour
MAX_QUERY_LENGTH = 100

# Everything the show page needs, fetched in a single call.
SHOW_EMBEDS = ["cast", "crew", "episodes", "seasons", "images", "nextepisode", "previousepisode"]

# The crew roles worth showing, in this order. A big show can list hundreds of crew.
KEY_CREW_ROLES = ["Creator", "Developer", "Showrunner", "Executive Producer"]
MAX_PEOPLE_PER_ROLE = 6
MAX_GALLERY_IMAGES = 24
MAX_CHARACTERS_PER_ACTOR = 3
MIN_RATED_FOR_HIGHLIGHTS = 3   # don't crown a "best episode" out of one or two ratings

_cache = {}  # url -> (time fetched, reply)


class TVMazeError(Exception):
    """A problem getting data, with a message that's safe to show the user."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status  # the HTTP status our own server should reply with


# =====================================================================================
# Fetching
# =====================================================================================

def fetch_json(path, params=None):
    """GET one TVmaze address and return the decoded JSON, using the cache when fresh."""
    url = API_ROOT + path
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)

    cached = _cache.get(url)
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1]

    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                reply = json.load(response)
            break
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise TVMazeError("That show isn't on TVmaze.", 404) from None
            if error.code == 429 and attempt == 1:
                time.sleep(2)  # TVmaze's rate limit: wait briefly, then try once more
                continue
            if error.code == 429:
                raise TVMazeError("TVmaze is busy right now. Try again in a few seconds.", 503) from None
            raise TVMazeError(f"TVmaze replied with an error ({error.code}). Try again shortly.") from None
        except (urllib.error.URLError, TimeoutError):
            raise TVMazeError("Couldn't reach TVmaze. Check your internet connection.", 504) from None

    _cache[url] = (time.time(), reply)
    return reply


# =====================================================================================
# Small helpers for messy API values
# =====================================================================================

def plain_text(html_text):
    """Turn TVmaze's HTML summaries ('<p><b>Homer</b> ...</p>') into plain paragraphs."""
    if not html_text:
        return ""
    text = re.sub(r"</p>\s*|<br\s*/?>", "\n\n", html_text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def image_url(image, size="original"):
    """Pick one size from a TVmaze image object, which may be missing."""
    if not image:
        return None
    return image.get(size) or image.get("original") or image.get("medium")


def safe_link(url):
    """Only pass on ordinary web links (never javascript: or similar)."""
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        return url
    return None


def year_range(premiered, ended, status):
    """'2011–2019', '1997', or '2019–' for a show that's still running."""
    start = (premiered or "")[:4]
    end = (ended or "")[:4]
    if not start:
        return ""
    if status == "Running" or not end:
        return f"{start}–" if status == "Running" else start
    return start if start == end else f"{start}–{end}"


def channel_name(show):
    """The TV network or streaming service, with its country if it has one."""
    channel = show.get("network") or show.get("webChannel")
    if not channel:
        return None
    country = (channel.get("country") or {}).get("name")
    return {"name": channel["name"], "country": country}


def schedule_text(schedule):
    """'Sundays at 21:00' from TVmaze's {'days': ['Sunday'], 'time': '21:00'}."""
    days = (schedule or {}).get("days") or []
    if not days:
        return None
    day_text = "Weekdays" if len(days) == 5 and "Saturday" not in days and "Sunday" not in days \
        else ", ".join(f"{d}s" for d in days)
    time_text = (schedule or {}).get("time")
    return f"{day_text} at {time_text}" if time_text else day_text


# =====================================================================================
# Searching
# =====================================================================================

def show_card(show):
    """The few facts needed to list a show in search results."""
    channel = channel_name(show)
    return {
        "id": show["id"],
        "name": show["name"],
        "years": year_range(show.get("premiered"), show.get("ended"), show.get("status")),
        "poster": image_url(show.get("image"), "medium"),
        "rating": (show.get("rating") or {}).get("average"),
        "genres": show.get("genres") or [],
        "channel": channel["name"] if channel else None,
        "status": show.get("status"),
        "type": show.get("type"),
    }


def search_shows(query):
    """Find shows matching some text. Returns a list of show cards, best match first."""
    query = (query or "").strip()
    if not query:
        raise TVMazeError("Type a show name to search.", 400)
    matches = fetch_json("/search/shows", {"q": query[:MAX_QUERY_LENGTH]})
    return [show_card(match["show"]) for match in matches]


# =====================================================================================
# One show, in full
# =====================================================================================

def tidy_episode(episode, today):
    """The parts of an episode the page shows."""
    airdate = episode.get("airdate") or None
    return {
        "id": episode["id"],
        "season": episode.get("season"),
        "number": episode.get("number"),
        "name": episode.get("name") or "Untitled",
        "airdate": airdate,
        "airstamp": episode.get("airstamp"),
        "runtime": episode.get("runtime"),
        "rating": (episode.get("rating") or {}).get("average"),
        "image": image_url(episode.get("image"), "medium"),
        "summary": plain_text(episode.get("summary")),
        "url": safe_link(episode.get("url")),
        "aired": bool(airdate) and airdate <= today,
    }


def tidy_cast(cast):
    """One entry per actor, listing every character they play (voice actors often play several)."""
    people = {}
    for member in cast:
        person, character = member["person"], member["character"]
        entry = people.setdefault(person["id"], {
            "name": person["name"],
            "photo": image_url(person.get("image"), "medium"),
            "url": safe_link(person.get("url")),
            "characters": [],
            "characterPhoto": None,
            "voice": member.get("voice", False),
            "self": member.get("self", False),
        })
        entry["characters"].append(character["name"])
        entry["characterPhoto"] = entry["characterPhoto"] or image_url(character.get("image"), "medium")

    # Voice actors can be credited with hundreds of parts, so keep the first few and a count.
    for entry in people.values():
        entry["moreCharacters"] = max(0, len(entry["characters"]) - MAX_CHARACTERS_PER_ACTOR)
        entry["characters"] = entry["characters"][:MAX_CHARACTERS_PER_ACTOR]
    return list(people.values())


def key_crew(crew):
    """Creators and senior producers, grouped by role. Skips the hundreds of other credits."""
    groups = {role: [] for role in KEY_CREW_ROLES}
    for credit in crew:
        names = groups.get(credit["type"])
        name = credit["person"]["name"]
        if names is not None and name not in names and len(names) < MAX_PEOPLE_PER_ROLE:
            names.append(name)
    return [{"role": role, "people": names} for role, names in groups.items() if names]


def pick_backdrop(images):
    """The best wide background image: TVmaze's 'main' one first, then the widest."""
    backgrounds = [image for image in images if image.get("type") == "background"]
    if not backgrounds:
        return None
    best = max(backgrounds, key=lambda image: (image.get("main", False),
                                               image["resolutions"]["original"].get("width") or 0))
    return best["resolutions"]["original"]["url"]


def gallery(images):
    """Posters, backgrounds and banners, each with a thumbnail and full-size link."""
    order = {"background": 0, "poster": 1, "banner": 2}
    pictures = []
    for image in sorted(images, key=lambda image: order.get(image.get("type"), 3)):
        sizes = image.get("resolutions", {})
        full = (sizes.get("original") or {}).get("url")
        if full:
            thumb = (sizes.get("medium") or {}).get("url") or full
            pictures.append({"type": image.get("type") or "image", "thumb": thumb, "full": full})
    return pictures[:MAX_GALLERY_IMAGES]


def tidy_seasons(seasons, episodes):
    """Each season with its episode count and average episode rating."""
    tidy = []
    for season in seasons:
        number = season.get("number")
        season_episodes = [e for e in episodes if e["season"] == number]
        if not season_episodes:
            continue
        ratings = [e["rating"] for e in season_episodes if e["rating"] is not None]
        tidy.append({
            "number": number,
            "name": season.get("name") or "",
            "episodeCount": len(season_episodes),
            "premiere": season.get("premiereDate"),
            "end": season.get("endDate"),
            "poster": image_url(season.get("image"), "medium"),
            "averageRating": round(mean(ratings), 1) if ratings else None,
        })
    return tidy


def episode_stats(episodes, seasons, show_runtime):
    """Headline numbers: how much there is to watch, and how it rates."""
    aired = [e for e in episodes if e["aired"]]
    # Some episodes don't list a runtime; assume the show's usual length for those.
    minutes = sum(e["runtime"] or show_runtime or 0 for e in aired)
    rated = [e for e in episodes if e["rating"] is not None]
    rated_seasons = [s for s in seasons if s["averageRating"] is not None]

    stats = {
        "seasons": len(seasons),
        "episodes": len(episodes),
        "airedEpisodes": len(aired),
        "upcomingEpisodes": len(episodes) - len(aired),
        "watchMinutes": minutes,
        "ratedEpisodes": len(rated),
        "averageRating": round(mean(e["rating"] for e in rated), 1) if rated else None,
        "lowestRating": min((e["rating"] for e in rated), default=None),
        "highestRating": max((e["rating"] for e in rated), default=None),
        "bestEpisodeId": None,
        "worstEpisodeId": None,
        "bestSeason": None,
    }
    if len(rated) >= MIN_RATED_FOR_HIGHLIGHTS and stats["highestRating"] != stats["lowestRating"]:
        # On a tie, the earlier episode wins (max/min keep the first one they see).
        stats["bestEpisodeId"] = max(rated, key=lambda e: e["rating"])["id"]
        stats["worstEpisodeId"] = min(rated, key=lambda e: e["rating"])["id"]
    if len(rated_seasons) >= 2:
        stats["bestSeason"] = max(rated_seasons, key=lambda s: s["averageRating"])["number"]
    return stats


def get_show(show_id):
    """Everything about one show, ready for the page to display."""
    try:
        show_id = int(show_id)
    except (TypeError, ValueError):
        raise TVMazeError("That isn't a valid show ID.", 400) from None

    show = fetch_json(f"/shows/{show_id}", {"embed[]": SHOW_EMBEDS})
    embedded = show.get("_embedded", {})
    today = date.today().isoformat()

    episodes = [tidy_episode(e, today) for e in embedded.get("episodes", [])]
    seasons = tidy_seasons(embedded.get("seasons", []), episodes)
    runtime = show.get("averageRuntime") or show.get("runtime")
    imdb_id = (show.get("externals") or {}).get("imdb")
    next_episode = embedded.get("nextepisode")
    previous_episode = embedded.get("previousepisode")

    return {
        **show_card(show),
        "poster": image_url(show.get("image"), "original"),
        "posterSmall": image_url(show.get("image"), "medium"),
        "summary": plain_text(show.get("summary")),
        "language": show.get("language"),
        "premiered": show.get("premiered"),
        "ended": show.get("ended"),
        "runtime": runtime,
        "schedule": schedule_text(show.get("schedule")),
        "channelInfo": channel_name(show),
        "links": {
            "tvmaze": safe_link(show.get("url")),
            "imdb": f"https://www.imdb.com/title/{imdb_id}/" if imdb_id and re.fullmatch(r"tt\d+", imdb_id) else None,
            "official": safe_link(show.get("officialSite")),
        },
        "backdrop": pick_backdrop(embedded.get("images", [])),
        "gallery": gallery(embedded.get("images", [])),
        "cast": tidy_cast(embedded.get("cast", [])),
        "crew": key_crew(embedded.get("crew", [])),
        "seasons": seasons,
        "episodes": episodes,
        "stats": episode_stats(episodes, seasons, runtime),
        "nextEpisode": tidy_episode(next_episode, today) if next_episode else None,
        "previousEpisode": tidy_episode(previous_episode, today) if previous_episode else None,
    }
