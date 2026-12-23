"""tools/hooks/commit-msg refuses Claude attribution (CLAUDE.md, Commits)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HOOK = Path(__file__).resolve().parents[1] / "tools" / "hooks" / "commit-msg"


def run_hook(message: str) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "COMMIT_EDITMSG"
        path.write_text(message, encoding="utf-8")
        return subprocess.run([sys.executable, str(HOOK), str(path)], capture_output=True, text=True)


class CommitMsgHookTests(unittest.TestCase):
    def test_plain_message_passes(self):
        self.assertEqual(run_hook("Fix the floor curve\n\nBody text.\n").returncode, 0)

    def test_any_co_authored_by_trailer_is_refused(self):
        for line in ("Co-Authored-By: Claude <noreply@anthropic.com>", "co-authored-by: Someone <a@b.c>"):
            with self.subTest(line=line):
                result = run_hook(f"Subject\n\n{line}\n")
                self.assertEqual(result.returncode, 1)
                self.assertIn(line, result.stderr)

    def test_generated_with_claude_code_is_refused(self):
        result = run_hook("Subject\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n")
        self.assertEqual(result.returncode, 1)

    def test_diff_below_the_scissors_line_is_ignored(self):
        message = ("Subject\n# ------------------------ >8 ------------------------\n"
                   "+Co-Authored-By: in the diff\n")
        self.assertEqual(run_hook(message).returncode, 0)


if __name__ == "__main__":
    unittest.main()
