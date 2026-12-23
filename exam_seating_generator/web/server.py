"""Open the exam seating planner in a browser on this computer."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from .api import api_request, find_nearby_roster, generate_exam
from .downloads import DownloadStore
from .library import starter_library

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 4 * 1024 * 1024
JSON_TYPE = "application/json; charset=utf-8"
TEXT_TYPE = "text/plain; charset=utf-8"
# Spelled out because the types that Python looks up in the Windows registry can stop
# a browser from running scripts.
ASSET_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
}
SECURITY_POLICY = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


def page_assets() -> dict[str, tuple[Path, str]]:
    """List every page file once, at startup, so that no request can name any other file."""
    files = {
        f"/{path.relative_to(STATIC).as_posix()}": (path, ASSET_TYPES[path.suffix])
        for path in STATIC.rglob("*")
        if path.suffix in ASSET_TYPES
    }
    return {**files, "/": files["/index.html"]}


ASSETS = page_assets()


class EditorHandler(BaseHTTPRequestHandler):
    """Serve local editor actions and downloads without exposing arbitrary paths."""

    def respond(
        self, status: int, content: bytes, content_type: str, disposition: str | None = None
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if content_type.startswith("text/html"):
            self.send_header("Content-Security-Policy", SECURITY_POLICY)
        if disposition is not None:
            self.send_header("Content-Disposition", disposition)
        self.end_headers()
        self.wfile.write(content)

    def respond_json(self, status: int, value: Any) -> None:
        self.respond(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), JSON_TYPE)

    def local_request(self) -> bool:
        """Refuse other sites and rebinding tricks that aim at this local server."""
        origin = self.headers.get("Origin")
        expected = f"127.0.0.1:{cast(ThreadingHTTPServer, self.server).server_port}"
        if self.headers.get("Host", "") != expected or (origin and origin != f"http://{expected}"):
            self.respond_json(403, {"error": "Open the editor using its local URL."})
            return False
        return True

    def send_download(self, route: str, view: bool) -> None:
        """Save the file, or open it in a tab that can print it."""
        parts = route.split("/")
        found = (
            cast(EditorServer, self.server).downloads.get(parts[2], parts[3])
            if len(parts) == 4
            else None
        )
        if found is None:
            message = b"Download expired or not found. Generate the PDFs again."
            self.respond(404, message, TEXT_TYPE)
        else:
            disposition = f'{"inline" if view else "attachment"}; filename="{parts[3]}"'
            self.respond(200, found[0], found[1], disposition)

    def do_GET(self) -> None:  # noqa: N802
        address = urlsplit(self.path)
        route = address.path
        if route in ASSETS:
            path, content_type = ASSETS[route]
            self.respond(200, path.read_bytes(), content_type)
            return
        if not route.startswith(("/api/", "/downloads/")):
            self.respond(404, b"Not found", TEXT_TYPE)
            return
        if not self.local_request():
            return
        if route.startswith("/downloads/"):
            self.send_download(route, "view" in parse_qs(address.query, keep_blank_values=True))
            return
        actions = {"/api/library": starter_library, "/api/nearby-roster": find_nearby_roster}
        if route not in actions:
            self.respond(404, b"Not found", TEXT_TYPE)
            return
        try:
            self.respond_json(200, actions[route]())
        except (OSError, ValueError) as error:
            self.respond_json(400, {"error": str(error)})

    def do_POST(self) -> None:  # noqa: N802
        if not self.local_request():
            return
        route = urlsplit(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                raise ValueError("The combined upload must be smaller than 4 MB.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Request must be an object.")
            if route == "/api/generate":
                result = cast(EditorServer, self.server).downloads.add(generate_exam(body))
            else:
                result = api_request(route, body)
        except (ValueError, OSError) as error:
            self.respond_json(400, {"error": str(error)})
            return
        self.respond_json(200, result)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass  # Do not log roster contents or other uploaded data.


class EditorServer(ThreadingHTTPServer):
    # The page loads many small files at once. Python's default queue of 5 waiting
    # connections makes some of those requests fail.
    request_queue_size = 128

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]) -> None:
        super().__init__(address, handler)
        self.downloads = DownloadStore()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A tab that closes before its answer arrives is normal, not worth a traceback."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="Local port (default: 8765)")
    parser.add_argument(
        "--no-browser", action="store_true", help="Print the URL without opening a browser"
    )
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535.")
    try:
        with EditorServer(("127.0.0.1", args.port), EditorHandler) as server:
            url = f"http://127.0.0.1:{server.server_port}"
            print(f"Exam seating planner: {url}\nPress Ctrl+C to stop.", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            server.serve_forever()
    except OSError as error:
        parser.exit(2, f"Error: {error}. Try another --port.\n")
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
