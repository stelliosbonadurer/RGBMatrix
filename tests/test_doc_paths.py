"""Backticked source paths in the agent and developer docs must name real files.

Ported from the retired ``devgit check`` (ADR-0008). A backticked token counts as a
source path when it ends in a source extension; tokens that start with ``/``, ``~``,
``$``, or ``<`` (Pi paths, placeholders) and globs are skipped. Docs often name files
relative to their section (``core/audio.py``), so a token passes when it is a whole
repository path or the tail of one. Untracked files count, so a new file can be
documented before it is committed. Known limit: a bare name such as ``registry.py``
passes if any file has that name.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ("AGENTS.md", "CLAUDE.md", "ARCHITECTURE.md", "README.md", "docs", "my_programs/fft_program/docs")
CODE_PATH = re.compile(r"^[A-Za-z0-9_.][\w.\-/]*\.(?:py|js|mjs|html|css|sh|cc)$")
TOKEN = re.compile(r"`([^`\s]+)`")
EXEMPT = {
    "samplebase.py": "upstream rpi-rgb-led-matrix library, not in this repository",
    "fft_themes_editor.js": "removed 2026-12-30; older plans still name it",
}


def repository_tails(root: Path = ROOT) -> set[str]:
    """Every tracked or untracked-unignored path, and every tail of one."""
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        check=True, capture_output=True, text=True,
    ).stdout
    tails = set()
    for path in filter(None, out.split("\0")):
        parts = path.split("/")
        tails.update("/".join(parts[i:]) for i in range(len(parts)))
    return tails


def doc_files(root: Path = ROOT) -> list[Path]:
    files = []
    for name in DOCS:
        path = root / name
        if path.is_dir():
            files.extend(sorted(path.rglob("*.md")))
        elif path.is_file():
            files.append(path)
    return files


def path_problems(text: str, tails: set[str]) -> list[tuple[int, str]]:
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        for token in TOKEN.findall(line):
            if CODE_PATH.match(token) and token not in EXEMPT and token.removeprefix("./") not in tails:
                problems.append((number, token))
    return problems


class DocPathTests(unittest.TestCase):
    def test_backticked_source_paths_exist(self):
        tails = repository_tails()
        found = []
        for doc in doc_files():
            for number, token in path_problems(doc.read_text(encoding="utf-8"), tails):
                found.append(f"{doc.relative_to(ROOT)}:{number}: `{token}` names no file in the repository")
        self.assertEqual(found, [], "fix or remove these paths:\n" + "\n".join(found))

    def test_rule_catches_a_planted_path(self):
        tails = {"core/audio.py", "audio.py", "my_programs/fft_program/core/audio.py"}
        text = "See `core/audio.py`, `core/missing.py`, `/etc/x.py`, `<dir>/y.py`, and `samplebase.py`."
        self.assertEqual(path_problems(text, tails), [(1, "core/missing.py")])


if __name__ == "__main__":
    unittest.main()
