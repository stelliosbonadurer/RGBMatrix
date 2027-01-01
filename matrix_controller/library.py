"""The library: every saved scene, layer, and mood, in one file on the Pi
(docs/plans/library-refactor/design.md, docs/glossary.md).

A scene holds links. Each of its layers, and its mood, is ``{"from": id, "own": content}``:

- ``from`` alone follows that saved layer or mood, so changing the saved one changes the scene;
- both is an edited one: the scene has a version of its own and remembers where it came from;
- ``own`` alone is only in this scene.

Edited means different: a scene's own version that is the same as the saved one follows it again.

A mood names, in ``moods``, the saved moods that its big moments go to.

One file has one revision. A change names the revision it was made from and is refused when the
library changed since, so whoever updates a layer has seen every scene that follows it. Each
change is made on a copy, the whole copy is checked, and then the file is replaced. So deleting
a layer and giving its scenes a version of their own is one write, and no link leads nowhere.
A file that can't be read as this version is reported and never rewritten.

The store doesn't know FFT: ``bounded`` only bounds a value, and the running FFT checks what it
gets. Custom themes have a file of their own, which the FFT reads.
"""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
import unicodedata
from http import HTTPStatus
from pathlib import Path
from typing import Any, Callable, Mapping

from .boot_code import DEFAULT_STATE_DIRECTORY
from .state_files import write_bytes_atomically

LIBRARY_FILE_VERSION = 1
DEFAULT_LIBRARY_FILE = DEFAULT_STATE_DIRECTORY / "library.json"
KINDS = ("scenes", "layers", "moods")
MAX_ITEMS = 64  # of each kind
MAX_NAME_LENGTH = 64
MAX_FOLDER_LENGTH = 40
MAX_DESCRIPTION_LENGTH = 200
MAX_SCENE_LAYERS = 64  # the FFT takes fewer, and says so
MAX_NEXT_MOODS = 8
# The encoded content of one item. A full scene of edited layers still fits in one launch.
MAX_BYTES = {"scenes": 64 * 1024, "layers": 8 * 1024, "moods": 4 * 1024}
_ID = re.compile(r"[0-9a-f]{16}")
_CONTENT = {
    "scenes": ("description", "output_backend", "layers", "mood"),
    "layers": ("layer_type", "settings"),
    "moods": ("colors", "moods"),
}
_ONE = {"scenes": "scene", "layers": "layer", "moods": "mood"}

Bounded = Callable[..., Any]


class LibraryError(Exception):
    """A failure with a stable HTTP status and ``code``."""

    def __init__(self, code: str, message: str, status: HTTPStatus, current_revision: int | None = None):
        super().__init__(message)
        self.code, self.status, self.current_revision = code, status, current_revision

    def as_body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": str(self), "code": self.code}
        if self.current_revision is not None:
            body["current_revision"] = self.current_revision
        return body


def _invalid(message: str) -> LibraryError:
    return LibraryError("invalid_library_item", message, HTTPStatus.BAD_REQUEST)


def _unavailable(message: str) -> LibraryError:
    return LibraryError("library_unavailable", message, HTTPStatus.SERVICE_UNAVAILABLE)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


def _text(value: Any, what: str, longest: int, *, empty: bool = False, lines: bool = False) -> str:
    """Trimmed text without control characters."""

    if type(value) is not str:
        raise _invalid(f"{what} must be a string")
    text = value.strip()
    if not text and not empty:
        raise _invalid(f"{what} must not be empty")
    if len(text) > longest:
        raise _invalid(f"{what} must be at most {longest} characters")
    if any(unicodedata.category(character) in ("Cc", "Cs") and not (lines and character == "\n")
           for character in text):
        raise _invalid(f"{what} must not contain control characters")
    return text


def _object(value: Any, fields: tuple[str, ...], what: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or set(value) != set(fields):
        raise _invalid(f"{what} must have {', '.join(fields)} only")
    return value


def _list(value: Any, what: str, longest: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > longest:
        raise _invalid(f"{what} must be a list of at most {longest}")
    return value


class LibraryStore:
    """Thread-safe reads and changes of the one file."""

    def __init__(
        self,
        path: str | os.PathLike[str] = DEFAULT_LIBRARY_FILE,
        *,
        bounded: Bounded,
        id_factory: Callable[[], str] = lambda: secrets.token_hex(8),
    ):
        self.path = Path(path)
        self._bounded = bounded
        self._id_factory = id_factory
        self._lock = threading.Lock()
        self._revision: int | None = None  # as last read or written
        self._deleted: tuple[int, dict[str, Any]] | None = None  # the revision that a delete made, and what was before

    def revision(self) -> int:
        """Cheap enough to ask every second: the file is only read the first time."""

        with self._lock:
            return self._read_locked()["revision"] if self._revision is None else self._revision

    def snapshot(self) -> dict[str, Any]:
        """``{revision, scenes, layers, moods}``; revision 0 and nothing before the first save."""

        with self._lock:
            return self._read_locked()

    def create(self, kind: str, payload: Any) -> dict[str, Any]:
        """Save a new item; the reply is ``{revision, item}``."""

        with self._lock:
            library, fields = self._start_locked(payload)
            self._only(fields, ("name", "folder", *_CONTENT[kind]))
            if len(library[kind]) >= MAX_ITEMS:
                raise LibraryError("limit_exceeded", f"at most {MAX_ITEMS} {kind} can be saved",
                                   HTTPStatus.BAD_REQUEST)
            item = {"id": self._new_id(library), "folder": "", **fields}
            if kind == "scenes":
                item.setdefault("description", "")
            library[kind].append(item)
            return self._finish_locked(library, kind, item["id"])

    def change(self, kind: str, item_id: str, payload: Any) -> dict[str, Any]:
        """Change the fields that are given; the reply is ``{revision, item}``."""

        with self._lock:
            library, fields = self._start_locked(payload)
            self._only(fields, ("name", "folder", *_CONTENT[kind]))
            if not fields:
                raise _invalid("the request changes nothing")
            self._find(library, kind, item_id).update(fields)
            return self._finish_locked(library, kind, item_id)

    def delete(self, kind: str, item_id: str, payload: Any) -> dict[str, Any]:
        """Delete one. Scenes that followed it get a version of their own, and moods forget it."""

        with self._lock:
            library, fields = self._start_locked(payload)
            self._only(fields, ())
            before = copy.deepcopy(library)
            item = self._find(library, kind, item_id)
            library[kind].remove(item)
            if kind != "scenes":
                self._unlink(library, kind, item)
            revision = self._save_locked(library)["revision"]
            self._deleted = revision, before
            return {"revision": revision, "deleted": item_id}

    def restore(self, payload: Any) -> dict[str, Any]:
        """Put back what the last delete took, with its ID and every link to it. Only while nothing
        was saved since, and until this service restarts."""

        with self._lock:
            library, fields = self._start_locked(payload)
            self._only(fields, ())
            if self._deleted is None or self._deleted[0] != library["revision"]:
                raise LibraryError("nothing_to_restore", "the library was saved since the delete",
                                   HTTPStatus.CONFLICT)
            before = self._deleted[1]
            return {"revision": self._save_locked({**before, "revision": library["revision"]})["revision"]}

    @staticmethod
    def _unlink(library: dict[str, Any], kind: str, item: Mapping[str, Any]) -> None:
        for scene in library["scenes"]:
            links = scene["layers"] if kind == "layers" else [scene["mood"]] if scene["mood"] else []
            for link in links:
                if link["from"] == item["id"]:
                    if link["own"] is None:
                        link["own"] = {field: copy.deepcopy(item[field]) for field in _CONTENT[kind]}
                    link["from"] = None
        if kind == "moods":
            own = [scene["mood"]["own"] for scene in library["scenes"] if scene["mood"] and scene["mood"]["own"]]
            for mood in [*library["moods"], *own]:
                mood["moods"] = [other for other in mood["moods"] if other != item["id"]]

    # ---- One change ------------------------------------------------------------

    def _start_locked(self, payload: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """The library to change, and the request without its revision. An unreadable file
        answers first, whatever the request holds."""

        library = self._read_locked()
        if not isinstance(payload, Mapping) or "expected_revision" not in payload:
            raise _invalid("request must be an object with expected_revision")
        expected = payload["expected_revision"]
        if type(expected) is not int or expected < 0:
            raise _invalid("expected_revision must be a non-negative integer")
        if expected != library["revision"]:
            raise LibraryError("revision_conflict", "the library changed since it was loaded",
                               HTTPStatus.CONFLICT, library["revision"])
        return library, {name: value for name, value in payload.items() if name != "expected_revision"}

    @staticmethod
    def _only(fields: Mapping[str, Any], allowed: tuple[str, ...]) -> None:
        unknown = sorted(str(name) for name in set(fields) - set(allowed))
        if unknown:
            raise _invalid(f"unknown fields: {', '.join(unknown)}")

    @staticmethod
    def _find(library: Mapping[str, Any], kind: str, item_id: str) -> dict[str, Any]:
        for item in library[kind]:
            if item["id"] == item_id:
                return item
        raise LibraryError("not_found", f"this {_ONE[kind]} isn't in the library", HTTPStatus.NOT_FOUND)

    def _new_id(self, library: Mapping[str, Any]) -> str:
        taken = {item["id"] for kind in KINDS for item in library[kind]}
        for _ in range(8):
            candidate = self._id_factory()
            if _ID.fullmatch(candidate) and candidate not in taken:
                return candidate
        raise RuntimeError("could not generate a unique library ID")

    def _finish_locked(self, library: dict[str, Any], kind: str, item_id: str) -> dict[str, Any]:
        saved = self._save_locked(library)
        return {"revision": saved["revision"], "item": self._find(saved, kind, item_id)}

    def _save_locked(self, library: dict[str, Any]) -> dict[str, Any]:
        saved = {"revision": library["revision"] + 1, **self._checked(library)}
        self._follow_again(saved)
        encoded = json.dumps({"version": LIBRARY_FILE_VERSION, **saved}, separators=(",", ":"), allow_nan=False)
        try:
            write_bytes_atomically(self.path, encoded.encode("utf-8") + b"\n")
        except OSError as exc:
            raise _unavailable("the library file can't be written") from exc
        self._revision = saved["revision"]
        return saved

    @staticmethod
    def _follow_again(library: Mapping[str, Any]) -> None:
        content = {item["id"]: {field: item[field] for field in _CONTENT[kind]}
                   for kind in ("layers", "moods") for item in library[kind]}
        for scene in library["scenes"]:
            for link in [*scene["layers"], *([scene["mood"]] if scene["mood"] else [])]:
                if link["from"] is not None and link["own"] == content[link["from"]]:
                    link["own"] = None

    # ---- Checking, of a request and of the file alike -----------------------------

    def _checked(self, library: Mapping[str, Any]) -> dict[str, Any]:
        ids: dict[str, set[str]] = {}
        everywhere: set[str] = set()
        for kind in KINDS:
            items = _list(library[kind], kind, MAX_ITEMS)
            ids[kind] = set()
            for item in items:
                _object(item, ("id", "name", "folder", *_CONTENT[kind]), f"a {_ONE[kind]}")
                if type(item["id"]) is not str or not _ID.fullmatch(item["id"]) or item["id"] in everywhere:
                    raise _invalid(f"a {_ONE[kind]} has an invalid ID")
                ids[kind].add(item["id"])
                everywhere.add(item["id"])
        checked: dict[str, Any] = {}
        for kind in KINDS:
            names: set[str] = set()
            checked[kind] = []
            for item in library[kind]:
                name = _text(item["name"], "name", MAX_NAME_LENGTH)
                if name.casefold() in names:
                    raise LibraryError("name_conflict", f"there is already a {_ONE[kind]} {name}", HTTPStatus.CONFLICT)
                names.add(name.casefold())
                content = self._checked_content(kind, item, ids)
                if len(json.dumps(content, separators=(",", ":"), allow_nan=False)) > MAX_BYTES[kind]:
                    raise _invalid(f"a {_ONE[kind]} must be at most {MAX_BYTES[kind]} bytes")
                checked[kind].append({
                    "id": item["id"], "name": name,
                    "folder": _text(item["folder"], "folder", MAX_FOLDER_LENGTH, empty=True), **content,
                })
        return checked

    def _checked_content(self, kind: str, item: Mapping[str, Any], ids: Mapping[str, set[str]]) -> dict[str, Any]:
        if kind == "layers":
            return {"layer_type": _text(item["layer_type"], "layer_type", MAX_NAME_LENGTH),
                    "settings": self._value(item["settings"], "settings")}
        if kind == "moods":
            moods = _list(item["moods"], "moods", MAX_NEXT_MOODS)
            if any(type(other) is not str or other not in ids["moods"] for other in moods):
                raise _invalid("moods must be the IDs of saved moods")
            if len(set(moods)) != len(moods):
                raise _invalid("moods must not name a mood twice")
            return {"colors": self._value(item["colors"], "colors"), "moods": list(moods)}
        layers = []
        names: set[str] = set()
        for layer in _list(item["layers"], "layers", MAX_SCENE_LAYERS):
            _object(layer, ("name", "visible", "from", "own"), "a scene's layer")
            name = _text(layer["name"], "a layer's name", MAX_NAME_LENGTH)
            if name in names:
                raise _invalid("each layer of a scene needs a name of its own")
            names.add(name)
            if type(layer["visible"]) is not bool:
                raise _invalid("visible must be true or false")
            layers.append({"name": name, "visible": layer["visible"], **self._checked_link("layers", layer, ids)})
        mood = item["mood"]
        if mood is not None:
            mood = self._checked_link("moods", _object(mood, ("from", "own"), "a scene's mood"), ids)
        return {
            "description": _text(item["description"], "description", MAX_DESCRIPTION_LENGTH, empty=True, lines=True),
            "output_backend": _text(item["output_backend"], "output_backend", MAX_NAME_LENGTH),
            "layers": layers, "mood": mood,
        }

    def _checked_link(self, kind: str, link: Mapping[str, Any], ids: Mapping[str, set[str]]) -> dict[str, Any]:
        source, own = link["from"], link["own"]
        if source is None and own is None:
            raise _invalid(f"a scene's {_ONE[kind]} needs from, own, or both")
        if source is not None and (type(source) is not str or source not in ids[kind]):
            raise _invalid(f"from must be the ID of a saved {_ONE[kind]}")
        if own is not None:
            own = self._checked_content(kind, _object(own, _CONTENT[kind], f"a {_ONE[kind]} of its own"), ids)
        return {"from": source, "own": own}

    def _value(self, value: Any, label: str) -> dict[str, Any]:
        if not isinstance(value, Mapping):
            raise _invalid(f"{label} must be an object")
        try:
            return self._bounded(value, label=label)
        except ValueError as exc:  # ValidationError is a ValueError
            raise _invalid(str(exc)) from exc

    def _read_locked(self) -> dict[str, Any]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            self._revision = 0
            return {"revision": 0, **{kind: [] for kind in KINDS}}
        except OSError as exc:
            raise _unavailable("the library file can't be read") from exc
        try:
            document = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
        except (ValueError, RecursionError) as exc:  # bad UTF-8 is a ValueError
            raise _unavailable("the library file is not valid JSON") from exc
        if not isinstance(document, dict) or set(document) != {"version", "revision", *KINDS}:
            raise _unavailable("the library file has an unknown layout")
        if type(document["version"]) is not int or document["version"] != LIBRARY_FILE_VERSION:
            raise _unavailable("the library file has an unsupported version")
        revision = document["revision"]
        if type(revision) is not int or revision < 1:
            raise _unavailable("the library file has an invalid revision")
        try:
            library = {"revision": revision, **self._checked(document)}
        except LibraryError as exc:
            raise _unavailable(f"the library file has an invalid item: {exc}") from exc
        self._revision = revision
        return library


class PanelLinks:
    """Which saved scene runs on the panel, and which saved item each of its layers and its mood
    came from, so that every phone and page shows the same. It's for one run of the FFT, which
    ends with this service, so it isn't kept in a file. What an ID means, and whether the item was
    edited since, is for the page to compare.
    """

    _FIELDS = ("run_id", "scene", "layers", "mood")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._links: dict[str, Any] = {"run_id": None, "scene": None, "layers": {}, "mood": None}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._links)

    def replace(self, payload: Any) -> dict[str, Any]:
        links = _object(payload, self._FIELDS, "the panel's links")
        layers = links["layers"]
        if type(links["run_id"]) not in (int, str):
            raise _invalid("run_id must be a string or an integer")
        if not isinstance(layers, Mapping) or len(layers) > MAX_SCENE_LAYERS:
            raise _invalid(f"layers must be an object of at most {MAX_SCENE_LAYERS}")
        for one in (links["scene"], links["mood"], *layers.values()):
            if one is not None and (type(one) is not str or not _ID.fullmatch(one)):
                raise _invalid("each link must be a library ID or null")
        for name in layers:
            _text(name, "a layer's name", MAX_NAME_LENGTH)
        with self._lock:
            self._links = copy.deepcopy(dict(links))
            return copy.deepcopy(self._links)
