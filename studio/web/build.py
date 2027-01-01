"""Build the website into ``studio/web/dist``: static files for any host with HTTPS.

    .venv/bin/python studio/web/build.py                       # this folder's code
    .venv/bin/python studio/web/build.py --version main        # and one more to compare

Python (Pyodide) and NumPy load from the jsDelivr CDN. Every path is relative, so the
folder works at any address. Each ``--version`` is a branch or commit that visitors can
choose in the Lab.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "browser_demo")]

import build_bundle as demo  # noqa: E402

from studio.desktop.checkouts import write_commit  # noqa: E402

HERE = Path(__file__).resolve().parent
UI = ROOT / "studio" / "ui"
DIST = HERE / "dist"
EXTRA = (
    "tests/fft_music_track.py",
    "studio/__init__.py",
)
PROGRAM_ID = "location.pathname.split('/')[2]"
SKIP = {"__pycache__", "docs", "static"}


def _zip(target: Path, files: list[tuple[Path, str]]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, name in files:
            archive.write(path, name)


def _git(*arguments: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *arguments], check=True, capture_output=True, text=True).stdout.strip()


def build(versions: list[str]) -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    # The phone's pages, as the browser demo's service worker expects them.
    demo.DIST, demo.PHONE_STATIC = DIST / "dist", DIST / "dist" / "phone" / "static"
    demo.build_phone_pages()
    # On the panel the address is /programs/<id>; here it has the site's own folders first.
    page = demo.PHONE_STATIC / "js" / "program.js"
    text = page.read_text(encoding="utf-8")
    if text.count(PROGRAM_ID) != 1:
        raise SystemExit("program.js reads its program from the address in a new way; update build.py")
    page.write_text(text.replace(PROGRAM_ID, "location.pathname.split('/programs/')[1]"), encoding="utf-8")

    for path in UI.iterdir():
        if path.suffix in {".html", ".js", ".css"} and not path.name.startswith("backend_"):
            shutil.copyfile(path, DIST / path.name)
    shutil.copyfile(UI / "backend_web.js", DIST / "backend.js")
    for name in ("sw.js", "synth.js", "capture.worklet.js"):
        shutil.copyfile(ROOT / "tools" / "browser_demo" / name, DIST / name)
    for name in ("python.js", "screen.worker.js", "lab.worker.js"):
        shutil.copyfile(HERE / name, DIST / name)

    files = demo.bundle_files()
    files += sorted((ROOT / "studio" / "engine").glob("*.py")) + [ROOT / name for name in EXTRA]
    # The controller imports this program, and the browser demo's list of files lacks it.
    files += sorted((ROOT / "my_programs" / "network_watcher").glob("*.py"))
    _zip(DIST / "panel.zip", [(path, path.relative_to(ROOT).as_posix()) for path in dict.fromkeys(files)])

    listed = [{"id": "here", "label": "The newest version"}]
    with tempfile.TemporaryDirectory() as folder:
        for version in versions:
            commit = _git("rev-parse", "--verify", f"{version}^{{commit}}")
            target = Path(folder) / commit
            if target.exists():
                continue
            write_commit(ROOT, commit, target)
            _zip(DIST / "versions" / f"{commit}.zip", [
                (path, path.relative_to(target).as_posix())
                for path in sorted(target.rglob("*"))
                if path.is_file() and not SKIP & set(path.relative_to(target).parts)
            ])
            listed.append({"id": commit, "label": f"{version} ({commit[:7]}, {_git('show', '-s', '--format=%cs', commit)})"})
    (DIST / "versions.json").write_text(json.dumps({"versions": listed}))


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the Evolvi Studio website")
    parser.add_argument("--version", action="append", default=[], metavar="REF", help="another branch or commit for the Lab")
    args = parser.parse_args()
    build(args.version)
    size = sum(path.stat().st_size for path in DIST.rglob("*") if path.is_file())
    print(f"{DIST.relative_to(ROOT)}: {size / 1e6:.1f} MB. Try it:")
    print(f"  python3 -m http.server 8811 --bind 127.0.0.1 --directory {DIST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
