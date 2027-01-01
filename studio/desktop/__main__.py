"""``python -m studio.desktop``: start the app and open its window."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import time
from pathlib import Path

from ..engine import compat

compat.install()  # before the controller is imported

from studio.engine.host import ROOT  # noqa: E402

from .lab import Lab  # noqa: E402
from .screen import Screen  # noqa: E402
from .server import build_server  # noqa: E402
from .window import open_window  # noqa: E402

PORT = 8770
GONE_SECONDS = 6.0


def default_state_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Evolvi Studio"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home())) / "Evolvi Studio"
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "evolvi-studio"


def main() -> int:
    parser = argparse.ArgumentParser(prog="studio.desktop", description="Evolvi Studio")
    parser.add_argument("--port", type=int, default=PORT, help=f"local port (default {PORT}, or a free one)")
    parser.add_argument("--state-dir", type=Path, default=default_state_dir(), help="where scenes and settings are kept")
    parser.add_argument("--no-window", action="store_true", help="only print the address, and run until Ctrl-C")
    args = parser.parse_args()

    state = args.state_dir.resolve()
    state.mkdir(parents=True, exist_ok=True)
    screen = Screen(state)
    lab = Lab(ROOT, state)
    try:
        server = build_server(args.port, screen, lab)
    except OSError:
        server = build_server(0, screen, lab)
    url = f"http://127.0.0.1:{server.server_address[1]}/studio/"
    print(f"Evolvi Studio: {url}", flush=True)

    def stop(*_signal: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)

    def stop_when_closed() -> None:
        """End with the window. A reload is back well before the wait is over."""
        while not screen.pages:
            time.sleep(0.5)
        seen = time.monotonic()
        while time.monotonic() - seen < GONE_SECONDS:
            if screen.pages:
                seen = time.monotonic()
            time.sleep(0.5)
        stop()

    if not args.no_window:
        open_window(url, state / "window")
        threading.Thread(target=stop_when_closed, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        lab.close()
        screen.close()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
