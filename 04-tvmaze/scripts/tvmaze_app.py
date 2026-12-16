"""Showfinder: look up any TV show on TVmaze, in your browser.

Run it from the course folder:
    python 04-tvmaze\\scripts\\tvmaze_app.py              (opens your browser for you)
    python 04-tvmaze\\scripts\\tvmaze_app.py --no-browser
    python 04-tvmaze\\scripts\\tvmaze_app.py --port 8001

This is a small web server that only this computer can reach (127.0.0.1). It does four jobs:
  - serves the page in the web/ folder (HTML, CSS and JavaScript)
  - answers the page's questions at /api/search and /api/show, using tvmaze_client.py
  - runs the TV briefing automation when the page's "Send me my briefing" button is
    pressed (POST /api/briefing), and reports what happened
  - keeps the briefing's favourite shows (the watchlist in automation/config.json):
    GET /api/watchlist lists them, POST /api/watchlist adds or removes one

Stop it with Ctrl+C.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import tvmaze_client

# All settings live in tvmaze_config.py
from tvmaze_config import (
    AUTOMATION_SCRIPT, BRIEFING_COOLDOWN_SECONDS, BRIEFING_HEADER, BRIEFING_TIMEOUT_SECONDS,
    BROWSER_OPEN_DELAY_SECONDS, DEFAULT_PORT, HOST, MAX_FAVOURITES, MAX_REQUEST_BYTES, MIME_TYPES,
    PORTS_TO_TRY, SECURITY_HEADERS, WATCHLIST_CONFIG, WEB_FOLDER,
)

# Only one briefing at a time, and not too often (see BRIEFING_COOLDOWN_SECONDS).
briefing_lock = threading.Lock()
last_briefing_sent = 0.0

# Only one change to config.json at a time, so two quick clicks can't lose an edit.
watchlist_lock = threading.Lock()


def read_watchlist_config():
    """Load automation/config.json, and the briefing watchlist inside it."""
    try:
        config = json.loads(WATCHLIST_CONFIG.read_text(encoding="utf-8"))
        watchlist = config["briefing"]["watchlist"]
    except (OSError, ValueError, KeyError, TypeError):
        raise tvmaze_client.TVMazeError("Couldn't read the briefing settings in automation/config.json.", 500) from None
    if not isinstance(watchlist, list):
        raise tvmaze_client.TVMazeError("The watchlist in automation/config.json isn't a list.", 500)
    return config, watchlist


def favourite_view(entry):
    """One watchlist entry as the page sees it: {"id": 83 or None, "name": "..."}.

    The watchlist can hold a name ("QI"), a TVmaze ID (2993), or both ({"id", "name"}).
    """
    if isinstance(entry, dict):
        show_id, name = entry.get("id"), entry.get("name")
    elif isinstance(entry, int) and not isinstance(entry, bool):
        show_id, name = entry, None
    else:
        show_id, name = None, entry
    show_id = show_id if isinstance(show_id, int) and not isinstance(show_id, bool) else None
    name = name.strip() if isinstance(name, str) and name.strip() else None
    return {"id": show_id, "name": name or (f"Show {show_id}" if show_id else "?")}


def is_same_show(entry, show_id, name):
    """Does a watchlist entry mean this show? Matched by ID, or by name for name-only entries."""
    view = favourite_view(entry)
    if view["id"] is not None:
        return view["id"] == show_id
    return view["name"].casefold() == name.casefold()


def list_favourites():
    """The watchlist, for the page."""
    _, watchlist = read_watchlist_config()
    return {"favourites": [favourite_view(entry) for entry in watchlist]}


def change_favourites(request):
    """Add a show to the watchlist, or remove it, and save config.json. Returns the new list.

    The file is written to a temporary copy first and then swapped in, so a crash halfway
    can never leave a half-written config.json behind. Every other setting is kept as it was.
    """
    action, show_id, name = request.get("action"), request.get("id"), request.get("name")
    if action not in ("add", "remove"):
        raise tvmaze_client.TVMazeError('action must be "add" or "remove".', 400)
    if not isinstance(show_id, int) or isinstance(show_id, bool) or show_id <= 0:
        raise tvmaze_client.TVMazeError("id must be a TVmaze show number.", 400)
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise tvmaze_client.TVMazeError("name must be the show's name.", 400)
    name = name.strip()

    with watchlist_lock:
        config, watchlist = read_watchlist_config()
        kept = [entry for entry in watchlist if not is_same_show(entry, show_id, name)]
        if action == "add":
            if len(kept) >= MAX_FAVOURITES:
                raise tvmaze_client.TVMazeError(f"You already have {MAX_FAVOURITES} favourites. "
                                                "Remove one first.", 400)
            if len(kept) == len(watchlist):
                kept.append({"id": show_id, "name": name})
            else:
                kept = watchlist   # already a favourite: leave it exactly as it was
        config["briefing"]["watchlist"] = kept
        temporary = WATCHLIST_CONFIG.with_name(WATCHLIST_CONFIG.name + ".tmp")
        temporary.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, WATCHLIST_CONFIG)
    print(f'Favourites: {action} "{name}" ({show_id})')
    return {"favourites": [favourite_view(entry) for entry in kept]}


def run_briefing():
    """Run the automation as its own process, the same way a scheduler would, and return its summary.

    Running it separately (rather than importing it) means the web app and a scheduled
    run behave identically, and a crash in one can't take down the other.
    """
    global last_briefing_sent
    if not briefing_lock.acquire(blocking=False):
        raise tvmaze_client.TVMazeError("A briefing is already being sent. Give it a moment.", 409)
    try:
        wait = BRIEFING_COOLDOWN_SECONDS - (time.monotonic() - last_briefing_sent)
        if last_briefing_sent and wait > 0:
            raise tvmaze_client.TVMazeError(
                f"A briefing was sent less than a minute ago. Try again in {int(wait) + 1} seconds.", 429)
        try:
            finished = subprocess.run(
                [sys.executable, str(AUTOMATION_SCRIPT), "--summary"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=BRIEFING_TIMEOUT_SECONDS, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except subprocess.TimeoutExpired:
            raise tvmaze_client.TVMazeError("The briefing took too long and was stopped. "
                                            "Check automation.log for where it got to.", 504) from None
        lines = [line for line in finished.stdout.splitlines() if line.startswith("SUMMARY ")]
        if not lines:
            print(finished.stdout, finished.stderr, sep="\n")   # full detail for whoever is watching the terminal
            raise tvmaze_client.TVMazeError("The automation stopped without reporting back. "
                                            "Check automation.log.", 500)
        summary = json.loads(lines[-1][len("SUMMARY "):])
        if summary.get("sent"):
            last_briefing_sent = time.monotonic()
        return summary
    finally:
        briefing_lock.release()


class ShowfinderHandler(SimpleHTTPRequestHandler):
    """Serves files from web/, and JSON answers for addresses starting /api/."""

    # Python's usual file types, with our fixes for Windows (see MIME_TYPES in the config).
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, **MIME_TYPES}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_FOLDER), **kwargs)

    def do_GET(self):
        """Send API requests to answer_api(); everything else is a file from web/."""
        address = urlparse(self.path)
        if address.path.startswith("/api/"):
            self.answer_api(address.path, parse_qs(address.query))
        else:
            super().do_GET()

    def do_POST(self):
        """The two buttons that change things: send the briefing (an email) and favourites (config.json).

        Both are guarded, so only the Showfinder page itself can use them.
        """
        path = urlparse(self.path).path
        actions = {"/api/briefing": "briefing", "/api/watchlist": "watchlist"}
        if path not in actions:
            self.send_json({"error": "Unknown address."}, 404)
            return
        if not self.from_our_page(actions[path]):
            self.send_json({"ok": False, "error": "This can only be done from the Showfinder page."}, 403)
            return
        try:
            if path == "/api/briefing":
                summary = run_briefing()
                self.send_json(summary, 200 if summary.get("ok") else 502)
            else:
                self.send_json(change_favourites(self.read_json_body()))
        except tvmaze_client.TVMazeError as error:
            self.send_json({"ok": False, "error": str(error)}, error.status)
        except Exception:
            traceback.print_exc()
            self.send_json({"ok": False, "error": "Something went wrong on our side. Try again."}, 500)

    def read_json_body(self):
        """The small JSON object the page sent with a POST."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_REQUEST_BYTES:
            raise tvmaze_client.TVMazeError("That request was empty or too big.", 400)
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise tvmaze_client.TVMazeError("That request wasn't valid JSON.", 400) from None
        if not isinstance(data, dict):
            raise tvmaze_client.TVMazeError("That request wasn't a JSON object.", 400)
        return data

    def from_our_page(self, action):
        """Is this request really from the Showfinder page, not another website open in the browser?

        Any web page can try to send requests to 127.0.0.1. Two checks stop that:
          - the browser always says which site a POST comes from (Origin); it must be this one
          - our page adds a custom header. A browser won't let another site add one without
            first asking this server's permission (a "preflight"), which this server never gives.
        """
        origin = self.headers.get("Origin")
        return origin == f"http://{self.headers.get('Host')}" and self.headers.get(BRIEFING_HEADER) == action

    def answer_api(self, path, params):
        """Work out the reply to one API request and send it as JSON."""
        def first(name):
            return params.get(name, [""])[0]

        try:
            if path == "/api/search":
                reply = {"results": tvmaze_client.search_shows(first("q"))}
            elif path == "/api/show":
                reply = tvmaze_client.get_show(first("id"))
            elif path == "/api/watchlist":
                reply = list_favourites()
            else:
                raise tvmaze_client.TVMazeError("Unknown address.", 404)
            self.send_json(reply)
        except tvmaze_client.TVMazeError as error:
            self.send_json({"error": str(error)}, error.status)
        except Exception:
            traceback.print_exc()  # full detail in the terminal; a plain message for the page
            self.send_json({"error": "Something went wrong on our side. Try again."}, 500)

    def send_json(self, data, status=200):
        """Reply with some data as JSON."""
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        """Add the security headers, and stop the browser caching while we develop."""
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, format, *args):
        """Only log API requests, to keep the terminal readable."""
        if isinstance(self.path, str) and self.path.startswith("/api/"):
            super().log_message(format, *args)


def start_server(port):
    """Start on the first free port from `port` upwards. Returns the server."""
    for candidate in range(port, port + PORTS_TO_TRY):
        try:
            return ThreadingHTTPServer((HOST, candidate), ShowfinderHandler)
        except OSError:
            print(f"Port {candidate} is in use, trying the next one...")
    raise SystemExit(f"No free port between {port} and {port + PORTS_TO_TRY - 1}. Try --port.")


def main():
    """Read the options, start the server and open the browser."""
    parser = argparse.ArgumentParser(description="Look up TV shows on TVmaze, in your browser.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"port to use (default {DEFAULT_PORT})")
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    args = parser.parse_args()

    server = start_server(args.port)
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"Showfinder is running at {url}\nPress Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(BROWSER_OPEN_DELAY_SECONDS, webbrowser.open, args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
