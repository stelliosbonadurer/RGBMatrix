"""History ownership migration never rewrites or follows user data."""

import os
from pathlib import Path
import tempfile
import unittest

from tools.prepare_network_watch_history import prepare


class MigrationTests(unittest.TestCase):
    def test_preserves_history_and_unrelated_files_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            history = root / "network-watcher"
            history.mkdir()
            data = history / "devices.json"
            data.write_bytes(b'{"version":1,"devices":{}}')
            unrelated = history / "personal-backup"
            unrelated.write_bytes(b"keep")
            unrelated.chmod(0o640)
            for _ in range(2):
                prepare(root, os.getuid(), os.getgid())
            self.assertEqual(data.read_bytes(), b'{"version":1,"devices":{}}')
            self.assertEqual(data.stat().st_mode & 0o777, 0o600)
            self.assertEqual(history.stat().st_mode & 0o777, 0o700)
            self.assertEqual(unrelated.read_bytes(), b"keep")
            self.assertEqual(unrelated.stat().st_mode & 0o777, 0o640)

    def test_new_install_creates_only_history_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prepare(root, os.getuid(), os.getgid())
            self.assertEqual(list((root / "network-watcher").iterdir()), [])

    def test_refuses_symlink_directory_and_symlink_or_hardlink_files(self):
        for kind in ("directory", "symlink", "hardlink"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                outside = root / "outside"
                outside.mkdir()
                target = outside / "valuable"
                target.write_bytes(b"preserve")
                target.chmod(0o640)
                history = root / "network-watcher"
                if kind == "directory":
                    history.symlink_to(outside, target_is_directory=True)
                else:
                    history.mkdir()
                    if kind == "symlink":
                        (history / "devices.json").symlink_to(target)
                    else:
                        os.link(target, history / "devices.json")
                with self.assertRaises((OSError, ValueError)):
                    prepare(root, os.getuid(), os.getgid())
                self.assertEqual(target.read_bytes(), b"preserve")
                self.assertEqual(target.stat().st_mode & 0o777, 0o640)
