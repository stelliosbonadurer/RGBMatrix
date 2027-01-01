"""The library of saved scenes, layers, and moods: the store, the panel's links, and the routes."""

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

from matrix_controller.library import KINDS, MAX_ITEMS, LibraryError, LibraryStore, PanelLinks
from matrix_controller.pairing import PairingManager
from matrix_controller.web_service import (
    MAX_REQUEST_BYTES, build_handler, validate_launch_structure, validate_library_value,
)
from tests import test_web_service
from tests.test_song_recognition import Supervisor

CATALOG = json.loads(
    (Path(__file__).parents[1] / "matrix_controller/static/fft_catalog.json").read_text(encoding="utf-8"))["structure"]
COLORS = CATALOG["colors"]
SETTINGS = {kind["layer_type"]: {field["name"]: field["default"] for field in kind["settings"]["fields"]}
            for kind in CATALOG["capabilities"]["layer_types"]}
MISSING = "f" * 16


def layer(**settings) -> dict:
    return {"layer_type": "current-bars", "settings": {**SETTINGS["current-bars"], **settings}}


def mood(*moods: str, **colors) -> dict:
    return {"colors": {**COLORS, **colors}, "moods": list(moods)}


def link(source: str | None = None, own: dict | None = None) -> dict:
    return {"from": source, "own": own}


def scene(*links: dict, mood: dict | None = None) -> dict:
    return {"output_backend": "direct", "mood": mood,
            "layers": [{"name": f"layer {index}", "visible": True, **one} for index, one in enumerate(links)]}


def store_in(test: unittest.TestCase) -> LibraryStore:
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    return LibraryStore(Path(directory.name) / "state" / "library.json", bounded=validate_library_value)


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = store_in(self)

    def revision(self) -> int:
        return self.store.snapshot()["revision"]

    def add(self, kind: str, name: str, content: dict, **more) -> str:
        return self.store.create(
            kind, {"expected_revision": self.revision(), "name": name, **content, **more})["item"]["id"]

    def change(self, kind: str, item_id: str, **changes) -> dict:
        return self.store.change(kind, item_id, {"expected_revision": self.revision(), **changes})["item"]

    def delete(self, kind: str, item_id: str) -> dict:
        return self.store.delete(kind, item_id, {"expected_revision": self.revision()})

    def item(self, kind: str, item_id: str) -> dict:
        return next(item for item in self.store.snapshot()[kind] if item["id"] == item_id)

    def refused(self, code: str, call, *arguments) -> LibraryError:
        before = self.store.path.read_bytes() if self.store.path.exists() else None
        with self.assertRaises(LibraryError) as caught:
            call(*arguments)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        self.assertEqual(self.store.path.read_bytes() if self.store.path.exists() else None, before)
        return caught.exception

    def test_what_is_saved_outlives_the_store(self) -> None:
        self.assertEqual(self.store.snapshot(), {"revision": 0, "scenes": [], "layers": [], "moods": []})
        self.assertFalse(self.store.path.exists())
        bass = self.add("layers", " Bass ", layer(), folder="Bars")
        night = self.add("moods", "Night", mood())
        desert = self.add("moods", "Desert", mood(night))
        party = self.add("scenes", "Party", scene(link(bass), link(own=layer(gain=2.0)), mood=link(desert)),
                         description="Two\nlines")
        library = self.store.snapshot()
        self.assertEqual(library["revision"], 4)
        self.assertEqual(library["layers"], [{"id": bass, "name": "Bass", "folder": "Bars", **layer()}])
        self.assertEqual([one["moods"] for one in library["moods"]], [[], [night]])
        saved = self.item("scenes", party)
        self.assertEqual((saved["description"], saved["folder"]), ("Two\nlines", ""))
        self.assertEqual([one["from"] for one in saved["layers"]], [bass, None])
        self.assertEqual(LibraryStore(self.store.path, bounded=validate_library_value).snapshot(), library)
        self.assertEqual(stat.S_IMODE(self.store.path.stat().st_mode), 0o600)

    def test_a_change_touches_only_what_it_names(self) -> None:
        bass = self.add("layers", "Bass", layer(), folder="Bars")
        party = self.add("scenes", "Party", scene(link(bass)))
        before = self.item("scenes", party)
        self.assertEqual(self.change("layers", bass, name="Low end")["folder"], "Bars")
        self.assertEqual(self.change("layers", bass, settings=layer(gain=3.0)["settings"])["name"], "Low end")
        self.assertEqual(self.change("layers", bass, folder="")["settings"]["gain"], 3.0)
        # The scene follows it by its ID, so it needs no change of its own.
        self.assertEqual(self.item("scenes", party), before)

    def test_deleting_leaves_every_scene_as_it_looks(self) -> None:
        bass = self.add("layers", "Bass", layer(gain=2.0))
        night = self.add("moods", "Night", mood())
        desert = self.add("moods", "Desert", mood(night))
        edited = layer(gain=5.0)
        follows = self.add("scenes", "Follows", scene(link(bass), link(bass), mood=link(desert)))
        changed = self.add("scenes", "Edited", scene(link(bass, edited), mood=link(night, mood(night))))
        self.assertEqual(self.delete("layers", bass)["deleted"], bass)
        self.assertEqual([(one["from"], one["own"]) for one in self.item("scenes", follows)["layers"]],
                         [(None, layer(gain=2.0))] * 2)
        self.assertEqual(self.item("scenes", changed)["layers"][0]["own"], edited)
        self.assertIsNone(self.item("scenes", changed)["layers"][0]["from"])
        self.delete("moods", desert)
        self.assertEqual(self.item("scenes", follows)["mood"], link(own=mood(night)))
        # The big moments of no mood go to one that is gone, in a scene's own either.
        self.delete("moods", night)
        self.assertEqual(self.item("scenes", follows)["mood"], link(own=mood()))
        self.assertEqual(self.item("scenes", changed)["mood"], link(own=mood()))
        revision = self.revision()
        self.delete("scenes", follows)
        self.assertEqual((self.revision(), len(self.store.snapshot()["scenes"])), (revision + 1, 1))

    def test_a_delete_can_be_taken_back_until_the_next_change(self) -> None:
        night = self.add("moods", "Night", mood())
        desert = self.add("moods", "Desert", mood(night))
        self.add("scenes", "Party", scene(mood=link(night)))
        restore = lambda **more: self.store.restore({"expected_revision": self.revision(), **more})
        self.refused("nothing_to_restore", restore)
        before = self.store.snapshot()
        self.delete("moods", night)
        self.refused("revision_conflict", self.store.restore, {"expected_revision": before["revision"]})
        self.refused("invalid_library_item", lambda: restore(name="Night"))
        self.assertEqual(restore(), {"revision": before["revision"] + 2})
        self.assertEqual(self.store.snapshot(), {**before, "revision": before["revision"] + 2})
        self.refused("nothing_to_restore", restore)  # only once
        self.delete("moods", desert)
        self.change("moods", night, name="Dusk")
        self.refused("nothing_to_restore", restore)

    def test_a_version_of_its_own_that_is_the_same_follows_again(self) -> None:
        bass, dusk = self.add("layers", "Bass", layer()), self.add("moods", "Dusk", mood())
        party = self.add("scenes", "Party", scene(link(bass, layer(gain=3.0)), link(None, layer(gain=3.0)),
                                                  mood=link(dusk, mood(scheme="triad"))))
        self.change("moods", dusk, colors={**COLORS, "scheme": "triad"})
        saved = self.item("scenes", party)
        self.assertEqual((saved["mood"], saved["layers"][0]["own"]), (link(dusk), layer(gain=3.0)))
        self.change("layers", bass, settings=layer(gain=3.0)["settings"])
        saved = self.item("scenes", party)["layers"]
        self.assertEqual([(one["from"], one["own"]) for one in saved], [(bass, None), (None, layer(gain=3.0))])

    def test_the_revision_is_known_without_reading_the_file_again(self) -> None:
        self.assertEqual(self.store.revision(), 0)
        bass = self.add("layers", "Bass", layer())
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError):
            self.assertEqual(self.store.revision(), 1)
        self.delete("layers", bass)
        self.assertEqual(self.store.revision(), 2)
        self.assertEqual(LibraryStore(self.store.path, bounded=validate_library_value).revision(), 2)
        self.store.path.write_text("no")
        with self.assertRaises(LibraryError):
            LibraryStore(self.store.path, bounded=validate_library_value).revision()

    def test_a_change_made_from_an_old_library_is_refused(self) -> None:
        bass = self.add("layers", "Bass", layer())
        for call, arguments in (
            (self.store.create, ("layers", {"expected_revision": 0, "name": "Other", **layer()})),
            (self.store.change, ("layers", bass, {"expected_revision": 0, "name": "Other"})),
            (self.store.delete, ("layers", bass, {"expected_revision": 0})),
        ):
            error = self.refused("revision_conflict", call, *arguments)
            self.assertEqual((int(error.status), error.as_body()["current_revision"]), (409, 1))

    def test_bad_requests_change_nothing(self) -> None:
        bass = self.add("layers", "Bass", layer())
        night = self.add("moods", "Night", mood())
        party = self.add("scenes", "Party", scene(link(bass)))
        now = {"expected_revision": self.revision()}
        good = {"layers": layer(), "moods": mood(), "scenes": scene()}
        one = scene(link(bass))["layers"][0]
        bad = [
            *((kind, None) for kind in KINDS), *((kind, {**now}) for kind in KINDS),
            *((kind, {**now, "name": "x", **good[kind], "more": 1}) for kind in KINDS),
            *((kind, {"name": "x", **good[kind]}) for kind in KINDS),
            *((kind, {**now, "expected_revision": True, "name": "x", **good[kind]}) for kind in KINDS),
            *(("layers", {**now, **good["layers"], "name": name}) for name in ("", " ", 3, None, "a\nb", "\ud800", "x" * 65)),
            *(("layers", {**now, "name": "x", **good["layers"], **more}) for more in (
                {"folder": 1}, {"folder": "x" * 41}, {"id": MISSING}, {"description": "no"}, {"settings": []},
                {"layer_type": ""}, {"settings": {"a": float("nan")}}, {"settings": {"a": "x" * 300}},
                {"settings": {str(index): "x" * 250 for index in range(60)}})),
            *(("moods", {**now, "name": "x", **mood(*moods)}) for moods in ((MISSING,), (bass,), (night, night), (3,))),
            *(("scenes", {**now, "name": "x", **good["scenes"], **more}) for more in (
                {"layers": [link(bass)]}, {"layers": [{**one, "from": None}]}, {"layers": [{**one, "from": MISSING}]},
                {"layers": [{**one, "from": night}]}, {"layers": [{**one, "visible": 1}]}, {"layers": [one, one]},
                {"layers": [{**one, "own": {"settings": {}}}]}, {"layers": {}}, {"mood": {}}, {"mood": link(bass)},
                {"mood": link()}, {"mood": link(own=mood(MISSING))}, {"output_backend": None},
                {"description": "x" * 201}, {"description": "a\tb"})),
        ]
        for kind, payload in bad:
            with self.subTest(kind=kind, payload=str(payload)[:120]):
                self.assertEqual(int(self.refused("invalid_library_item", self.store.create, kind, payload).status), 400)
        for payload in ({**now}, {**now, "id": MISSING}, {**now, "layers": None}):
            self.refused("invalid_library_item", self.store.change, "scenes", party, payload)
        self.refused("invalid_library_item", self.store.delete, "scenes", party, {**now, "name": "x"})
        for call, more in ((self.store.change, {"name": "x"}), (self.store.delete, {})):
            # An ID of another kind isn't one of this kind.
            self.assertEqual(int(self.refused("not_found", call, "layers", party, {**now, **more}).status), 404)

    def test_names_are_one_of_a_kind(self) -> None:
        bass = self.add("layers", "Bass", layer())
        self.add("moods", "bass", mood())
        other = self.add("layers", "Other", layer())
        now = {"expected_revision": self.revision()}
        self.assertEqual(int(self.refused(
            "name_conflict", self.store.create, "layers", {**now, "name": "BASS", **layer()}).status), 409)
        self.refused("name_conflict", self.store.change, "layers", other, {**now, "name": "bass"})
        self.assertEqual(self.change("layers", bass, name="BASS")["name"], "BASS")

    def test_each_kind_has_its_own_limit(self) -> None:
        full = {"version": 1, "revision": 1, "scenes": [], "moods": [], "layers": [
            {"id": f"{index:016x}", "name": str(index), "folder": "", **layer()} for index in range(MAX_ITEMS)]}
        self.store.path.parent.mkdir()
        self.store.path.write_text(json.dumps(full))
        self.refused("limit_exceeded", self.store.create, "layers", {"expected_revision": 1, "name": "x", **layer()})
        self.add("moods", "x", mood())

    def test_the_largest_scene_fits_in_a_request_and_a_launch(self) -> None:
        # Sixteen layers, all edited, with the longest lists that a layer has.
        points = [{"position": index / 15, "weight": 1.0123456789} for index in range(16)]
        floors = [{"position": index / 15, "offset_db": -1.0123456789} for index in range(16)]
        bass = self.add("layers", "Bass", layer())
        full = scene(*(link(bass, layer(weight_points=points, floor_points=floors)) for _ in range(16)),
                     mood=link(own=mood()))
        payload = {"expected_revision": self.revision(), "name": "é" * 64, **full}
        self.assertLess(len(json.dumps(payload).encode()), MAX_REQUEST_BYTES)
        self.store.create("scenes", payload)
        validate_launch_structure({"output_backend": "direct", "colors": COLORS, "layers": [
            {"layer_id": one["name"], "visible": True, "analyzer_id": "standard", **one["own"]} for one in full["layers"]]})

    def test_a_file_that_cannot_be_used_is_never_written_over(self) -> None:
        self.store.path.parent.mkdir()
        bass = {"id": "0" * 16, "name": "Bass", "folder": "", **layer()}
        good = {"version": 1, "revision": 1, "scenes": [], "layers": [bass], "moods": []}
        broken = {"id": "1" * 16, "name": "Party", "folder": "", "description": "", **scene(link(MISSING))}
        self.store.path.write_text(json.dumps(good))
        self.assertEqual(self.store.snapshot()["layers"], [bass])
        for text in (b"", b"{", b"\xff", b"[]", b"[" * 100000, b'{"version":1,"revision":NaN}',
                     *(json.dumps({**good, **change}).encode() for change in (
                         {"version": 2}, {"version": True}, {"revision": 0}, {"more": 1}, {"layers": {}}, {"layers": [3]},
                         {"layers": [bass, bass]}, {"layers": [bass, {**bass, "id": "2" * 16}]},
                         {"moods": [{**bass}]}, {"scenes": [broken]}))):
            with self.subTest(text=text[:160]):
                self.store.path.write_bytes(text)
                self.assertEqual(int(self.refused("library_unavailable", self.store.snapshot).status), 503)
                self.refused("library_unavailable", self.store.create, "layers", {})

    def test_a_failed_write_keeps_what_was_saved(self) -> None:
        self.add("layers", "Bass", layer())
        with mock.patch("matrix_controller.library.write_bytes_atomically", side_effect=OSError):
            self.refused("library_unavailable", self.store.create, "layers",
                         {"expected_revision": 1, "name": "x", **layer()})


class PanelTests(unittest.TestCase):
    def test_the_last_links_count_and_bad_ones_change_nothing(self) -> None:
        panel = PanelLinks()
        self.assertEqual(panel.snapshot(), {"run_id": None, "scene": None, "layers": {}, "mood": None})
        links = {"run_id": 3, "scene": MISSING, "layers": {"bars": MISSING, "cells": None}, "mood": None}
        self.assertEqual(panel.replace(links), links)
        for change in ({"run_id": None}, {"scene": "x"}, {"layers": []}, {"layers": {"bars": 3}}, {"layers": {"": None}},
                       {"more": 1}):
            with self.subTest(change=change), self.assertRaises(LibraryError):
                panel.replace({**links, **change})
        panel.snapshot()["layers"]["bars"] = None
        self.assertEqual(panel.snapshot(), links)


class RouteTests(unittest.TestCase):
    request = test_web_service.WebServiceTests.request
    PATH = "/api/v1/library"

    def serve(self, store: LibraryStore | None) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), build_handler(
            Supervisor(), api_token="secret-token", pairing_manager=PairingManager("123456"), library=store))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base_url = "http://%s:%d" % server.server_address

    def refused(self, path: str = "", **kwargs) -> int:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(self.PATH + path, **kwargs)
        caught.exception.close()
        return caught.exception.code

    def test_create_change_link_and_delete(self) -> None:
        store = store_in(self)
        self.serve(store)
        token = {"token": "secret-token"}
        status, made = self.request(f"{self.PATH}/layers", method="POST",
                                    payload={"expected_revision": 0, "name": "Bass", **layer()}, **token)
        bass = made["item"]["id"]
        self.assertEqual((status, made["revision"]), (201, 1))
        _, changed = self.request(f"{self.PATH}/layers/{bass}", method="PATCH",
                                  payload={"expected_revision": 1, "folder": "Bars"}, **token)
        self.assertEqual(changed["item"]["folder"], "Bars")
        self.assertEqual(self.request(self.PATH, **token)[1], store.snapshot())
        links = {"run_id": 1, "scene": None, "layers": {"bars": bass}, "mood": None}
        known = {**links, "library_revision": 2}
        self.assertEqual(self.request(f"{self.PATH}/panel", method="PUT", payload=links, **token)[1], known)
        self.assertEqual(self.request(f"{self.PATH}/panel", **token)[1], known)
        self.assertEqual(self.refused(f"/layers/{bass}", method="DELETE", payload={"expected_revision": 1}, **token), 409)
        self.assertEqual(self.request(f"{self.PATH}/layers/{bass}", method="DELETE",
                                      payload={"expected_revision": 2}, **token)[1], {"revision": 3, "deleted": bass})
        self.assertEqual(self.request(f"{self.PATH}/restore", method="POST", payload={"expected_revision": 3}, **token)[1],
                         {"revision": 4})
        self.assertEqual(store.snapshot()["layers"][0]["id"], bass)
        self.assertEqual(self.refused("/restore", method="POST", payload={"expected_revision": 4}, **token), 409)

    def test_refusals(self) -> None:
        store = store_in(self)
        self.serve(store)
        good = {"expected_revision": 0, "name": "Bass", **layer()}
        for path, method in (("", "GET"), ("/panel", "GET"), ("/panel", "PUT"), ("/layers", "POST"), ("/restore", "POST"),
                             (f"/layers/{MISSING}", "PATCH"), (f"/layers/{MISSING}", "DELETE")):
            with self.subTest(path=path, method=method):
                payload = None if method == "GET" else good
                self.assertEqual(self.refused(path, method=method, payload=payload), 401)
                if payload:
                    self.assertEqual(self.refused(path, method=method, payload=payload, token="secret-token",
                                                  headers={"Origin": "https://evil.example"}), 403)
        for path, method in (("/themes", "POST"), ("/layers/x/y", "POST"), ("/layers", "PATCH"), ("/layers/", "DELETE"),
                             ("/layers", "PUT"), (f"/layers/{MISSING}", "PATCH")):
            with self.subTest(path=path, method=method):
                self.assertEqual(self.refused(path, method=method, payload=good, token="secret-token"), 404)
        self.assertEqual(self.refused("/layers", token="secret-token"), 404)
        self.assertEqual(self.refused("/layers", method="POST", payload={}, token="secret-token"), 400)
        self.assertEqual(store.snapshot()["revision"], 0)
        _, index = self.request("/api/v1")
        for route in ("GET /api/v1/library", "POST /api/v1/library/restore", "PUT /api/v1/library/panel", "PATCH /api/v1/library/{kind}/{id}"):
            self.assertIn(route, index["endpoints"])

    def test_without_a_library(self) -> None:
        self.serve(None)
        self.assertEqual(self.refused(token="secret-token"), 503)


if __name__ == "__main__":
    unittest.main()
