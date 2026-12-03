from __future__ import annotations

import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matrix_network.setup_passphrase import (
    ensure_setup_passphrase,
    generate_wordlist_passphrase,
    is_wordlist_passphrase,
    read_setup_passphrase,
    wait_for_setup_passphrase,
)

_WORD_PATTERN_RE = __import__("re").compile(r"^[a-z]+-[a-z]+-[a-z]+$")


class GeneratePassphraseTests(unittest.TestCase):
    def test_format_is_three_words_with_hyphens(self) -> None:
        for _ in range(20):
            phrase = generate_wordlist_passphrase()
            self.assertRegex(phrase, _WORD_PATTERN_RE)
            parts = phrase.split("-")
            self.assertEqual(len(parts), 3)
            for word in parts:
                self.assertEqual(len(word), 4)

    def test_produces_variety(self) -> None:
        phrases = {generate_wordlist_passphrase() for _ in range(20)}
        self.assertGreater(len(phrases), 1)

    def test_wpa_psk_length_constraint(self) -> None:
        for _ in range(20):
            phrase = generate_wordlist_passphrase()
            self.assertGreaterEqual(len(phrase), 8)
            self.assertLessEqual(len(phrase), 63)

    def test_fits_on_64px_line_at_4px_per_glyph(self) -> None:
        for _ in range(20):
            phrase = generate_wordlist_passphrase()
            self.assertLessEqual(len(phrase) * 4, 64)


class IsWordlistPassphraseTests(unittest.TestCase):
    def test_valid_format_is_recognized(self) -> None:
        self.assertTrue(is_wordlist_passphrase("race-lamp-bolt"))
        self.assertTrue(is_wordlist_passphrase("gold-wave-dark"))

    def test_legacy_random_token_is_not_recognized(self) -> None:
        # Old format: 20 URL-safe base64 chars — may have uppercase, digits, underscores.
        self.assertFalse(is_wordlist_passphrase("aB3xZ_qR7mNpKwTvYs2f"))
        self.assertFalse(is_wordlist_passphrase("UPPERCASE-word-word"))
        self.assertFalse(is_wordlist_passphrase("word-word"))
        self.assertFalse(is_wordlist_passphrase("word-word-word-word"))
        self.assertFalse(is_wordlist_passphrase(""))
        self.assertFalse(is_wordlist_passphrase("word-w0rd-word"))


class ReadSetupPassphraseTests(unittest.TestCase):
    def test_reads_passphrase_from_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            path.write_text("race-lamp-bolt\n", encoding="utf-8")
            self.assertEqual(read_setup_passphrase(path), "race-lamp-bolt")

    def test_raises_on_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            with self.assertRaises(RuntimeError):
                read_setup_passphrase(path)

    def test_raises_on_empty_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                read_setup_passphrase(path)


class WaitForSetupPassphraseTests(unittest.TestCase):
    def test_reads_file_created_after_display_start(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"

            def create_during_retry(_seconds: float) -> None:
                path.write_text("race-lamp-bolt\n", encoding="utf-8")

            self.assertFalse(path.exists())
            with patch(
                "matrix_network.setup_passphrase.time.sleep",
                side_effect=create_during_retry,
            ) as sleep:
                phrase = wait_for_setup_passphrase(
                    path,
                    timeout=1.0,
                    retry_interval=0.01,
                )

            self.assertEqual(phrase, "race-lamp-bolt")
            sleep.assert_called_once_with(0.01)

    def test_raises_when_file_stays_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            with self.assertRaises(RuntimeError):
                wait_for_setup_passphrase(path, timeout=0)

    def test_waits_for_network_service_to_migrate_legacy_value(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            path.write_text("aB3xZ_qR7mNpKwTvYs2f\n", encoding="utf-8")

            def migrate_during_retry(_seconds: float) -> None:
                path.write_text("gold-wave-dark\n", encoding="utf-8")

            with patch(
                "matrix_network.setup_passphrase.time.sleep",
                side_effect=migrate_during_retry,
            ):
                phrase = wait_for_setup_passphrase(
                    path,
                    timeout=1.0,
                    retry_interval=0.01,
                )

            self.assertEqual(phrase, "gold-wave-dark")

    def test_rejects_invalid_retry_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            with self.assertRaises(ValueError):
                wait_for_setup_passphrase(path, timeout=-1)
            with self.assertRaises(ValueError):
                wait_for_setup_passphrase(path, retry_interval=0)


class EnsureSetupPassphraseTests(unittest.TestCase):
    def test_creates_wordlist_passphrase_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            phrase = ensure_setup_passphrase(path)
            self.assertTrue(is_wordlist_passphrase(phrase))
            self.assertEqual(path.read_text(encoding="utf-8").strip(), phrase)

    def test_file_permissions_are_0600(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            ensure_setup_passphrase(path)
            mode = stat.S_IMODE(path.stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_keeps_existing_wordlist_passphrase(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            path.write_text("gold-wave-dark\n", encoding="utf-8")
            phrase = ensure_setup_passphrase(path)
            self.assertEqual(phrase, "gold-wave-dark")

    def test_migrates_legacy_random_token(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            path.write_text("aB3xZ_qR7mNpKwTvYs2f\n", encoding="utf-8")
            phrase = ensure_setup_passphrase(path)
            self.assertTrue(is_wordlist_passphrase(phrase))
            self.assertNotEqual(phrase, "aB3xZ_qR7mNpKwTvYs2f")

    def test_creates_parent_directory_if_missing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "subdir" / "setup-passphrase"
            phrase = ensure_setup_passphrase(path)
            self.assertTrue(is_wordlist_passphrase(phrase))
            self.assertTrue(path.exists())

    def test_idempotent_on_repeated_calls(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-passphrase"
            first = ensure_setup_passphrase(path)
            second = ensure_setup_passphrase(path)
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
