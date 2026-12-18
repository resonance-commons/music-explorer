"""Localhost-only explorer with fixed routes and same-origin feedback writes."""

import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import urlsplit

from .data import (
    FeedbackConflict,
    FeedbackStore,
    catalog_records,
    load_json,
    recommendation_snapshot,
    strict_json,
)

MAX_REQUEST_BYTES = 16 * 1024
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


class ExplorerServer(ThreadingHTTPServer):
    """Explicit local snapshots; no arbitrary file-serving or subprocess endpoints."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, catalog, recommendations, feedback, *, port=8765):
        self.catalog = catalog_records(load_json(catalog))
        self.recording_ids = {record["recording_id"] for record in self.catalog}
        self.recommendations = recommendation_snapshot(
            load_json(recommendations), self.recording_ids
        )
        self.feedback = FeedbackStore(feedback)
        super().__init__(("127.0.0.1", port), ExplorerHandler)
        actual_port = self.server_address[1]
        self.allowed_hosts = {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"}
        if actual_port == 80:
            self.allowed_hosts.update({"127.0.0.1", "localhost"})

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class ExplorerHandler(BaseHTTPRequestHandler):
    server: ExplorerServer

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *_):
        # Private library selections/query strings are not access-log telemetry.
        pass

    def _reply(self, status, payload, content_type="application/json; charset=utf-8"):
        body = (
            payload if isinstance(payload, bytes) else json.dumps(payload, allow_nan=False).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-src https://widget.qobuz.com; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _allowed(self, *, write=False):
        if (
            len(self.headers.get_all("Host", [])) != 1
            or self.headers.get("Host") not in self.server.allowed_hosts
        ):
            self._reply(403, {"error": "Unrecognized local Host"})
            return False
        origin = self.headers.get("Origin")
        if len(self.headers.get_all("Origin", [])) > 1 or (
            (write or origin is not None) and origin != f"http://{self.headers.get('Host')}"
        ):
            self._reply(403, {"error": "Same-origin request required"})
            return False
        return True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._allowed():
            return
        path = urlsplit(self.path).path
        if path in STATIC:
            filename, content_type = STATIC[path]
            self._reply(
                200, files("music_explorer.static").joinpath(filename).read_bytes(), content_type
            )
        elif path == "/health":
            self._reply(200, {"status": "ok", "schema_version": "1.0.0"})
        elif path == "/api/state":
            self._reply(
                200,
                {
                    "schema_version": "1.0.0",
                    "catalog": self.server.catalog,
                    "recommendations": self.server.recommendations,
                },
            )
        else:
            self._reply(404, {"error": "Not found"})

    def do_POST(self):
        if not self._allowed(write=True):
            return
        if urlsplit(self.path).path != "/api/feedback":
            self._reply(404, {"error": "Not found"})
            return
        if self.headers.get("Transfer-Encoding"):
            self._reply(400, {"error": "Chunked requests are not accepted"})
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
            self._reply(415, {"error": "application/json required"})
            return
        length = self.headers.get("Content-Length", "")
        if (
            len(self.headers.get_all("Content-Length", [])) != 1
            or not length.isascii()
            or not length.isdecimal()
            or len(length) > 5
            or not 0 < int(length) <= MAX_REQUEST_BYTES
        ):
            self._reply(413, {"error": "Feedback requires a body of at most 16 KiB"})
            return
        try:
            data = self.rfile.read(int(length))
            if len(data) != int(length):
                raise ValueError("Incomplete request")
            event, created = self.server.feedback.append(
                strict_json(data), self.server.recording_ids
            )
            self._reply(201 if created else 200, {"event": event, "created": created})
        except FeedbackConflict as error:
            self._reply(409, {"error": str(error)})
        except (ValueError, UnicodeError, socket.timeout):
            self._reply(400, {"error": "Invalid feedback payload"})
        except OSError:
            self._reply(503, {"error": "Feedback could not be saved locally"})
