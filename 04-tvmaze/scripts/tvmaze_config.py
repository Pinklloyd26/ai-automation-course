"""Settings for Showfinder, in one place.

Change a value here and both tvmaze_app.py (the server) and tvmaze_client.py
(the TVmaze calls) pick it up. Nothing in this file runs anything: it only
defines values.
"""
from pathlib import Path

# =====================================================================================
# TVmaze API (used by tvmaze_client.py)
# =====================================================================================

API_ROOT = "https://api.tvmaze.com"
USER_AGENT = "ai-automation-course-showfinder/1.0"  # says what's calling; no personal details
TIMEOUT_SECONDS = 10           # give up on a TVmaze call after this long
CACHE_SECONDS = 3600           # TVmaze says its replies can be cached for an hour
RATE_LIMIT_WAIT_SECONDS = 2    # if TVmaze says "too many requests", wait this long and retry once
MAX_QUERY_LENGTH = 100         # longer searches are cut to this many characters

# Everything the show page needs, fetched in a single call.
SHOW_EMBEDS = ["cast", "crew", "episodes", "seasons", "images", "nextepisode", "previousepisode"]

# =====================================================================================
# What the show page displays (used by tvmaze_client.py)
# =====================================================================================

# The crew roles worth showing, in this order. A big show can list hundreds of crew.
KEY_CREW_ROLES = ["Creator", "Developer", "Showrunner", "Executive Producer"]
MAX_PEOPLE_PER_ROLE = 6
MAX_GALLERY_IMAGES = 24
MAX_CHARACTERS_PER_ACTOR = 3   # Dan Castellaneta voices hundreds of Simpsons characters
MIN_RATED_FOR_HIGHLIGHTS = 3   # don't crown a "best episode" out of one or two ratings

# =====================================================================================
# Web server (used by tvmaze_app.py)
# =====================================================================================

WEB_FOLDER = Path(__file__).resolve().parent.parent / "web"
HOST = "127.0.0.1"   # this computer only
DEFAULT_PORT = 8000
PORTS_TO_TRY = 10    # if 8000 is taken, try 8001, 8002...
BROWSER_OPEN_DELAY_SECONDS = 0.5  # give the server a moment to start before opening the browser

# =====================================================================================
# "Send me my TV briefing" button (used by tvmaze_app.py)
# =====================================================================================

# The button runs the course automation exactly as a scheduled run would, then reports back.
# Its own settings (watchlist, search, flow URL) stay in automation/config.json and .env.
AUTOMATION_SCRIPT = Path(__file__).resolve().parent.parent / "automation" / "tvmaze_automation.py"
BRIEFING_TIMEOUT_SECONDS = 180   # a normal run takes ~20 seconds; give up well after that
BRIEFING_COOLDOWN_SECONDS = 60   # stops a double-click (or anything else) sending a pile of emails
BRIEFING_HEADER = "X-Showfinder-Action"   # only our own page sends this, see tvmaze_app.py

# The favourites (☆/★) button on each show page edits the briefing's watchlist in this file.
# Shows added from the page are saved as {"id": 83, "name": "The Simpsons"}.
WATCHLIST_CONFIG = AUTOMATION_SCRIPT.parent / "config.json"
MAX_FAVOURITES = 50              # the briefing makes one TVmaze call per favourite
MAX_REQUEST_BYTES = 2000         # a favourites change is tiny; refuse anything bigger

# Windows can map .js to the wrong file type in the registry, so set these explicitly.
MIME_TYPES = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".svg": "image/svg+xml",
}

# A Content Security Policy: the page may only run its own scripts, and only load
# images from TVmaze. A safety net in case any text from the API ever contained HTML.
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' https://static.tvmaze.com data:; "
                                "style-src 'self'; script-src 'self'; connect-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
