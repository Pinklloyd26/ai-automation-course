"""Showfinder: look up any TV show on TVmaze, in your browser.

Run it from the course folder:
    python 04-tvmaze\\scripts\\tvmaze_app.py              (opens your browser for you)
    python 04-tvmaze\\scripts\\tvmaze_app.py --no-browser
    python 04-tvmaze\\scripts\\tvmaze_app.py --port 8001

This is a small web server that only this computer can reach (127.0.0.1). It does two jobs:
  - serves the page in the web/ folder (HTML, CSS and JavaScript)
  - answers the page's questions at /api/search and /api/show, using tvmaze_client.py

Stop it with Ctrl+C.
"""
import argparse
import json
import threading
import traceback
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import tvmaze_client

WEB_FOLDER = Path(__file__).resolve().parent.parent / "web"
HOST = "127.0.0.1"   # this computer only
DEFAULT_PORT = 8000
PORTS_TO_TRY = 10    # if 8000 is taken, try 8001, 8002...

# A Content Security Policy: the page may only run its own scripts, and only load
# images from TVmaze. A safety net in case any text from the API ever contained HTML.
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' https://static.tvmaze.com data:; "
                                "style-src 'self'; script-src 'self'; connect-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class ShowfinderHandler(SimpleHTTPRequestHandler):
    """Serves files from web/, and JSON answers for addresses starting /api/."""

    # Windows can map .js to the wrong file type in the registry, so set them explicitly.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".css": "text/css", ".html": "text/html",
                      ".svg": "image/svg+xml"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_FOLDER), **kwargs)

    def do_GET(self):
        """Send API requests to answer_api(); everything else is a file from web/."""
        address = urlparse(self.path)
        if address.path.startswith("/api/"):
            self.answer_api(address.path, parse_qs(address.query))
        else:
            super().do_GET()

    def answer_api(self, path, params):
        """Work out the reply to one API request and send it as JSON."""
        def first(name):
            return params.get(name, [""])[0]

        try:
            if path == "/api/search":
                reply = {"results": tvmaze_client.search_shows(first("q"))}
            elif path == "/api/show":
                reply = tvmaze_client.get_show(first("id"))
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
        if self.path.startswith("/api/"):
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
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port to use (default 8000)")
    parser.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    args = parser.parse_args()

    server = start_server(args.port)
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"Showfinder is running at {url}\nPress Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
