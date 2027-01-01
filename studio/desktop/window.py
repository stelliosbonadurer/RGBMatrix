"""Opens the app's window: a Chromium browser without its toolbar, or the usual browser."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

_MAC = (
    "Google Chrome.app/Contents/MacOS/Google Chrome",
    "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "Brave Browser.app/Contents/MacOS/Brave Browser",
    "Chromium.app/Contents/MacOS/Chromium",
)
_WINDOWS = (
    r"Google\Chrome\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
    r"BraveSoftware\Brave-Browser\Application\brave.exe",
)
_LINUX = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")


def find_browser() -> str | None:
    if sys.platform == "darwin":
        places = [Path(base) / name for name in _MAC for base in ("/Applications", Path.home() / "Applications")]
    elif os.name == "nt":
        bases = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        places = [Path(base) / name for name in _WINDOWS for base in bases if base]
    else:
        return next(filter(None, map(shutil.which, _LINUX)), None)
    return next((str(place) for place in places if place.is_file()), None)


def open_window(url: str, profile: Path) -> bool:
    """Open ``url``; True for an app window of its own, False for a browser tab.

    The window has its own browser profile, so it asks for the microphone once and
    nothing of the person's browsing is in it.
    """

    browser = find_browser()
    if browser is None:
        webbrowser.open(url)
        return False
    subprocess.Popen(
        [
            browser, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1440,960",
            "--no-first-run", "--no-default-browser-check",
            # The picture must keep moving on a second screen behind another window.
            "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
        ],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return True
