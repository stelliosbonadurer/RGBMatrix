"""Build the browser demo's ``dist/``: the Python bundle and the phone pages.

Spike (browser-demo-spike branch). Run from the repository root with the Mac venv:

    .venv/bin/python tools/browser_demo/build_bundle.py

``dist/rgb_runtime.zip`` holds, at their repository paths, the source the Pi runs:
``my_programs/fft_program/``, the network watcher (which the controller imports),
``matrix_controller/``, ``matrix_network/``, the tracked ``config/matrix-controller.json``,
this demo's ``browser_controller.py``, and the Studio's stand-ins for Unix modules. Before
zipping, the build runs one controller session under CPython, so a bundle that
can't launch the FFT is never written.

``dist/phone/static/`` is a copy of ``matrix_controller/static/``. The pages use
absolute paths (``/static/...``, ``/programs/fft``); the demo serves them under a
prefix, so each known form is rewritten to ``__PHONE__/`` and the service worker
puts its own path in. Any absolute path the rules don't know fails the build.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = Path(__file__).resolve().parent
DIST = DEMO / "dist"
BUNDLE = DIST / "rgb_runtime.zip"
PHONE_STATIC = DIST / "phone" / "static"
SOURCE_STATIC = ROOT / "matrix_controller" / "static"
TOKEN = "__PHONE__/"

BUNDLE_TREES = ("my_programs/fft_program", "my_programs/network_watcher", "matrix_controller", "matrix_network")
BUNDLE_FILES = (
    "config/matrix-controller.json", "tools/browser_demo/browser_controller.py",
    "studio/__init__.py", "studio/engine/__init__.py", "studio/engine/compat.py",
)
SKIP_PARTS = {"__pycache__", "docs"}

# Every absolute path the pages contain, as of this branch. HTML: attributes.
# JS: the string literals that start a path.
HTML_RULES = (('href="/', f'href="{TOKEN}'), ('src="/', f'src="{TOKEN}'))
JS_RULES = (
    ("'/programs/'", f"'{TOKEN}programs/'"),
    ("`/programs/", f"`{TOKEN}programs/"),
    ("'/library'", f"'{TOKEN}library'"),
    ("'/color-driver'", f"'{TOKEN}color-driver'"),
    ("'/static/", f"'{TOKEN}static/"),
)
# Left absolute on purpose: the service worker answers /api/v1 from the controller.
ALLOWED_JS_ABSOLUTE = re.compile(r"""['"`]/api/v1""")
ANY_JS_ABSOLUTE = re.compile(r"""['"`]/[A-Za-z_#-]""")
ANY_HTML_ABSOLUTE = re.compile(r"""(?:href|src|action)="/""")
ANY_CSS_ABSOLUTE = re.compile(r"""url\(\s*['"]?/""")


def rewrite_page_text(name: str, text: str) -> tuple[str, list[str]]:
    """Return the rewritten text and any absolute path no rule covers."""

    problems: list[str] = []
    if name.endswith(".html"):
        for old, new in HTML_RULES:
            text = text.replace(old, new)
        problems += [f"{name}: {m.group(0)}" for m in ANY_HTML_ABSOLUTE.finditer(text)]
    elif name.endswith(".js"):
        for old, new in JS_RULES:
            text = text.replace(old, new)
        for line_number, line in enumerate(text.splitlines(), 1):
            for match in ANY_JS_ABSOLUTE.finditer(line):
                if not ALLOWED_JS_ABSOLUTE.match(line, match.start()):
                    problems.append(f"{name}:{line_number}: {line.strip()[:100]}")
    elif name.endswith(".css"):
        problems += [f"{name}: {m.group(0)}" for m in ANY_CSS_ABSOLUTE.finditer(text)]
    return text, problems


def build_phone_pages() -> int:
    if PHONE_STATIC.exists():
        shutil.rmtree(PHONE_STATIC)
    problems: list[str] = []
    count = 0
    for source in sorted(SOURCE_STATIC.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(SOURCE_STATIC).as_posix()
        target = PHONE_STATIC / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix in {".html", ".js", ".css"}:
            text, found = rewrite_page_text(relative, source.read_text(encoding="utf-8"))
            problems += found
            target.write_text(text, encoding="utf-8")
        else:
            shutil.copyfile(source, target)
        count += 1
    shutil.copyfile(DEMO / "setup_demo.html", PHONE_STATIC / "setup_demo.html")
    if problems:
        raise SystemExit(
            "absolute paths the demo can't serve; add a rule in build_bundle.py:\n  "
            + "\n  ".join(problems)
        )
    return count


def bundle_files() -> list[Path]:
    files: set[Path] = set()
    for tree in BUNDLE_TREES:
        for path in (ROOT / tree).rglob("*"):
            relative = path.relative_to(ROOT)
            if not path.is_file() or SKIP_PARTS & set(relative.parts) or path.suffix == ".pyc":
                continue
            # The service worker serves the pages; the handler never reads them here.
            if relative.parts[:2] == ("matrix_controller", "static"):
                continue
            files.add(path)
    files.update(ROOT / name for name in BUNDLE_FILES)
    return sorted(files)


def check_session() -> None:
    """Launch, feed, render, set a structure and stop through the real handler."""

    sys.path.insert(0, str(DEMO))
    import numpy as np  # type: ignore

    import browser_controller

    with tempfile.TemporaryDirectory() as state:
        host = browser_controller.create(state, 48000)

        def request(method: str, target: str, body: object = None) -> tuple[int, dict]:
            raw = None if body is None else json.dumps(body).encode()
            reply = json.loads(host.http(method, target, raw, method != "GET"))
            return reply["status"], json.loads(reply["body"])

        status, _ = request("POST", "/api/v1/run", {"visualization_id": "fft", "parameters": {}})
        assert status == 200, status
        tone = np.sin(np.arange(4096) * 0.06).astype(np.float32)
        for start in range(0, tone.size, 512):
            host.feed(tone[start:start + 512].tobytes())
            host.tick()
        status, snapshot = request("GET", "/api/v1/runtime")
        assert status == 200, snapshot
        structure = snapshot["structure"]
        status, reply = request(
            "POST",
            "/api/v1/runtime/actions",
            {
                "run_id": snapshot["run_id"],
                "expected_revision": snapshot["revision"],
                "action": "structure.set",
                "args": {"output_backend": structure["output_backend"], "layers": structure["layers"]},
            },
        )
        assert status == 200, reply
        status, reply = request("POST", "/api/v1/stop", {})
        assert status == 200 and reply["state"] == "idle", reply


def main() -> int:
    DIST.mkdir(exist_ok=True)
    pages = build_phone_pages()
    check_session()
    files = bundle_files()
    with zipfile.ZipFile(BUNDLE, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    print(f"{PHONE_STATIC.relative_to(ROOT)}: {pages} page files")
    print(f"{BUNDLE.relative_to(ROOT)}: {len(files)} files, {BUNDLE.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
