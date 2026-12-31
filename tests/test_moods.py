"""The saved moods (ADR-0019): the store, and the route."""

from __future__ import annotations

import json
import stat
import tempfile
import threading
import unittest
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from matrix_controller.moods import MAX_MOODS, MoodError, MoodStore
from matrix_controller.pairing import PairingManager
from matrix_controller.web_service import MAX_REQUEST_BYTES, build_handler, validate_mood_colors
from tests.test_song_recognition import Supervisor
from tests.test_web_service import WebServiceTests

CATALOG = Path(__file__).parents[1] / "matrix_controller/static/fft_catalog.json"
COLORS = json.loads(CATALOG.read_text(encoding="utf-8"))["structure"]["colors"]


def mood(name: str = "Slow", **changed) -> dict:
    return {"name": name, "colors": {**COLORS, **changed}}


def store_in(test: unittest.TestCase) -> MoodStore:
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    return MoodStore(Path(directory.name) / "state" / "moods.json", validate_colors=validate_mood_colors)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = store_in(self)

    def refused(self, code: str, payload) -> MoodError:
        with self.assertRaises(MoodError) as caught:
            self.store.replace(payload)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_a_list_is_saved_whole_and_outlives_the_store(self) -> None:
        self.assertEqual(self.store.snapshot(), {"revision": 0, "moods": []})
        self.assertFalse(self.store.path.exists())
        saved = self.store.replace({"expected_revision": 0, "moods": [mood(), mood("Été", source="map")]})
        self.assertEqual((saved["revision"], [one["name"] for one in saved["moods"]]), (1, ["Slow", "Été"]))
        self.assertEqual(MoodStore(self.store.path, validate_colors=validate_mood_colors).snapshot(), saved)
        self.assertEqual(stat.S_IMODE(self.store.path.stat().st_mode), 0o600)
        self.assertEqual(self.store.replace({"expected_revision": 1, "moods": []}), {"revision": 2, "moods": []})

    def test_a_list_from_an_old_page_is_refused(self) -> None:
        self.store.replace({"expected_revision": 0, "moods": [mood()]})
        error = self.refused("revision_conflict", {"expected_revision": 0, "moods": []})
        self.assertEqual((int(error.status), error.as_body()["current_revision"]), (409, 1))
        self.assertEqual(len(self.store.snapshot()["moods"]), 1)

    def test_bad_requests_change_nothing(self) -> None:
        bad_lists = [
            None, {}, [None], [{"name": "a"}], [{**mood(), "more": 1}], [mood(""), ], [mood(" a")], [mood("a\n")],
            [mood("\ud800")], [mood(3)], [mood("a" * 65)], [mood("a"), mood("A")],
            [{"name": "a", "colors": []}], [mood(theme=float("nan"))], [mood(theme="x" * 300)],
            [mood(**{f"f{index}": "x" * 200 for index in range(12)})],
            [mood(str(index)) for index in range(MAX_MOODS + 1)],
        ]
        for moods in bad_lists:
            with self.subTest(moods=str(moods)[:80]):
                self.refused("invalid_mood", {"expected_revision": 0, "moods": moods})
        for payload in ([], {}, {"moods": []}, {"expected_revision": True, "moods": []},
                        {"expected_revision": 0, "moods": [], "more": 1}):
            with self.subTest(payload=payload):
                self.refused("invalid_mood", payload)
        self.assertFalse(self.store.path.exists())

    def test_a_full_list_fits_in_one_request(self) -> None:
        full = [mood("é" * 60 + str(index), source="map", rotation_themes=["my_0123456789abcdef"] * 8)
                for index in range(MAX_MOODS)]
        payload = {"expected_revision": 0, "moods": full}
        self.assertLess(len(json.dumps(payload).encode()), MAX_REQUEST_BYTES)
        self.assertEqual(len(self.store.replace(payload)["moods"]), MAX_MOODS)

    def test_a_file_that_cannot_be_used_is_never_written_over(self) -> None:
        self.store.path.parent.mkdir()
        good = {"version": 1, "revision": 1, "moods": [mood()]}
        for text in (b"", b"{", b"\xff", b"[]", b"[" * 100000, b'{"version":1,"revision":NaN,"moods":[]}',
                     *(json.dumps({**good, **change}).encode() for change in (
                         {"version": 2}, {"version": True}, {"revision": 0}, {"moods": [{}]}, {"more": 1}))):
            with self.subTest(text=text[:60]):
                self.store.path.write_bytes(text)
                with self.assertRaises(MoodError) as caught:
                    self.store.snapshot()
                self.assertEqual(int(caught.exception.status), 503)
                self.refused("mood_store_unavailable", {"expected_revision": 0, "moods": []})
                self.assertEqual(self.store.path.read_bytes(), text)

    def test_a_failed_write_keeps_the_old_list(self) -> None:
        self.store.replace({"expected_revision": 0, "moods": [mood()]})
        with mock.patch("matrix_controller.moods.write_bytes_atomically", side_effect=OSError):
            self.refused("mood_store_unavailable", {"expected_revision": 1, "moods": []})
        self.assertEqual(self.store.snapshot()["revision"], 1)


class RouteTests(unittest.TestCase):
    request = WebServiceTests.request
    PATH = "/api/v1/moods"

    def serve(self, store) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(
            Supervisor(), api_token="secret-token", pairing_manager=PairingManager("123456"), moods=store))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base_url = "http://%s:%d" % server.server_address

    def refused(self, **kwargs) -> int:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(self.PATH, **kwargs)
        caught.exception.close()
        return caught.exception.code

    def test_read_replace_and_refusals(self) -> None:
        store = store_in(self)
        self.serve(store)
        payload = {"expected_revision": 0, "moods": [mood()]}
        self.assertEqual(self.refused(), 401)
        self.assertEqual(self.refused(method="PUT", payload=payload), 401)
        self.assertEqual(self.refused(method="PUT", payload=payload, token="secret-token",
                                      headers={"Origin": "https://evil.example"}), 403)
        self.assertEqual(self.refused(method="PUT", payload={}, token="secret-token"), 400)
        self.assertEqual(store.snapshot()["revision"], 0)
        _, body = self.request(self.PATH, method="PUT", payload=payload, token="secret-token")
        self.assertEqual(body, {"revision": 1, "moods": [mood()]})
        self.assertEqual(self.request(self.PATH, token="secret-token")[1], body)
        self.assertEqual(self.refused(method="PUT", payload=payload, token="secret-token"), 409)
        _, index = self.request("/api/v1")
        for method in ("GET", "PUT"):
            self.assertIn(f"{method} {self.PATH}", index["endpoints"])
        self.serve(None)
        self.assertEqual(self.refused(token="secret-token"), 503)


if __name__ == "__main__":
    unittest.main()
