"""The app's local web server: the Studio page, its sockets, and the phone's pages.

It extends the controller's own request handler, so its checks of ``Host`` and of the
requesting site apply to the Studio's routes too. It listens on this computer only.
"""

from __future__ import annotations

import json
import sys
import threading
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from studio.engine.host import ROOT

from .lab import Lab
from .screen import Screen
from .websocket import WebSocket

UI = Path(__file__).resolve().parents[1] / "ui"
_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
POLICY = (
    "default-src 'self'; connect-src 'self' ws:; img-src 'self' data: blob:; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)


def build_server(port: int, screen: Screen, lab: Lab) -> ThreadingHTTPServer:
    files = {f"/studio/{path.name}": path for path in UI.iterdir() if path.suffix in _TYPES}
    files["/studio/"] = UI / "index.html"
    files["/studio/backend.js"] = UI / "backend_desktop.js"
    for name in ("synth.js", "capture.worklet.js"):  # shared with the browser demo
        files[f"/studio/{name}"] = ROOT / "tools" / "browser_demo" / name

    class StudioHandler(screen.host._handler_class):  # type: ignore[name-defined, misc]
        def send_header(self, keyword: str, value: str) -> None:
            if keyword == "Content-Security-Policy" and not self.path.startswith("/studio"):
                # The phone's pages are shown inside the Studio's.
                value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
            super().send_header(keyword, value)

        def do_GET(self) -> None:  # noqa: N802
            target = urlsplit(self.path)
            if target.path == "/studio":
                self._redirect("/studio/")
            elif target.path in files:
                self._send_studio_file(files[target.path])
            elif target.path in {"/studio/screen", "/studio/lab"}:
                origin = self.headers.get("Origin")
                if (
                    self.headers.get("Upgrade", "").lower() != "websocket"
                    or origin is None
                    or not self._origin_matches_host(origin)
                ):
                    self._send_error_json(HTTPStatus.FORBIDDEN, "only the Studio page may connect")
                elif target.path == "/studio/screen":
                    self._serve_screen()
                else:
                    version = parse_qs(target.query).get("version", ["here"])[0]
                    lab.serve(WebSocket(self), version)
            elif target.path == "/studio/versions":
                self._send_json(HTTPStatus.OK, {"versions": lab.checkouts.list()})
            else:
                super().do_GET()

        def do_POST(self) -> None:  # noqa: N802
            if not self.path.startswith("/studio/"):
                super().do_POST()
                return
            if self._refuse_cross_site_mutation():
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if self.path == "/studio/clip":
                    lab.save_clip(self.rfile, length)
                elif self.path == "/studio/size" and length <= 1000:
                    size = json.loads(self.rfile.read(length))
                    screen.resize(size["columns"], size["rows"])
                else:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "not found")
                    return
            except (KeyError, TypeError, ValueError, RuntimeError) as exc:
                self.close_connection = True
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(exc))
                return
            self._send_json(HTTPStatus.OK, {"ok": True})

        def _send_studio_file(self, path: Path) -> None:
            data = path.read_bytes()
            self.send_response(HTTPStatus.OK.value)
            self.send_header("Content-Type", _TYPES[path.suffix])
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", POLICY)
            self.end_headers()
            self.wfile.write(data)

        def _serve_screen(self) -> None:
            socket = WebSocket(self)
            feed = screen.add_page()

            def send() -> None:
                try:
                    while (messages := feed.next()) is not None:
                        for message in messages:
                            (socket.send_text if isinstance(message, str) else socket.send_bytes)(message)
                except OSError:
                    pass

            sender = threading.Thread(target=send, daemon=True)
            sender.start()
            try:
                while (message := socket.receive()) is not None:
                    if isinstance(message, bytes):
                        screen.sound(message)
                    elif message in {"pause", "resume"}:
                        feed.paused = message == "pause"
            finally:
                screen.remove_page(feed)

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request: object, client_address: object) -> None:
            if not isinstance(sys.exc_info()[1], ConnectionError):  # a closed page is normal
                super().handle_error(request, client_address)  # type: ignore[arg-type]

    return Server(("127.0.0.1", port), StudioHandler)
