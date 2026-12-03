"""FFT presets saved on the Pi (web-control-refactor D-008, D-024, D-025, D-071;
fft-authoring-workflow D-013, D-014, D-028–D-031).

A record is a name, an optional description, a ``kind``, a ``category``, and a layer
``structure`` (its layers and output backend). ``kind`` is ``preset`` (a whole page,
called a **scene** everywhere a person reads it) or ``layer`` (one **saved layer** to
insert); it is set at create and never changes. The code, the stored kinds, the API
routes, and the error codes keep the word preset (quick-items D-001), because a
version that doesn't know a stored kind refuses the whole file. A record
without ``kind`` or ``category`` is a ``preset`` in ``uncategorized``; kind is never
guessed from the number of layers (D-013). Both are stored only when they differ
from those defaults (D-028), so a store of default records keeps exactly the fields
earlier versions require. It holds no analyzer settings (fft-analysis-window D-004): the
audio source and analysis window are launch parameters a preset neither saves nor
applies. The store is one versioned JSON file in the controller's state directory.
Every operation re-reads the file under one lock, and every change replaces the file
atomically. A file that can't be read as this version is reported and never
rewritten, so a downgrade or a hand edit can't lose presets silently.

Each stored record still has a ``parameters`` object, written empty, because earlier
versions require the field (fft-analysis-window D-012). A record written before D-004
may hold values there; they load, are never returned, and are dropped by the next
replace or recategorize.

The store doesn't import FFT code. The caller supplies the web layer's
launch-structure bounds. Layer contents are checked only at launch, by the child
(D-016 ``launch_error``).
"""

from __future__ import annotations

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


PRESET_FILE_VERSION = 1
MAX_PRESETS = 32
MAX_PRESET_NAME_LENGTH = 64
MAX_PRESET_DESCRIPTION_LENGTH = 200
MAX_PRESET_CATEGORY_LENGTH = 40
PRESET_KIND = "preset"
LAYER_KIND = "layer"
DEFAULT_PRESET_CATEGORY = "uncategorized"
# D-030: the custom-theme category trim set (themes/custom.py), pinned so the
# browser's trim and this one agree.
_CATEGORY_TRIM = " \t\r\n\f\v"
DEFAULT_PRESET_FILE = DEFAULT_STATE_DIRECTORY / "fft-presets.json"
_PRESET_ID_PATTERN = re.compile(r"[0-9a-f]{16}")
# ``parameters`` is stored, always empty when written (D-012), and never returned.
_PRESET_FIELDS = frozenset({"preset_id", "name", "revision", "parameters", "structure"})
# D-071, D-028: stored only when not the default (empty description, kind
# ``preset``, category ``uncategorized``), so a store of default records keeps
# exactly the fields earlier versions require and still loads there.
_OPTIONAL_PRESET_FIELDS = frozenset({"description", "kind", "category"})

StructureValidator = Callable[[Any], Mapping[str, Any]]


class PresetError(Exception):
    """A preset operation failure with a stable HTTP status and ``code``."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: HTTPStatus,
        current_revision: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status = status
        self.current_revision = current_revision

    def as_body(self) -> dict[str, Any]:
        body: dict[str, Any] = {"error": str(self), "code": self.code}
        if self.current_revision is not None:
            body["current_revision"] = self.current_revision
        return body


def _invalid(message: str) -> PresetError:
    return PresetError("invalid_preset", message, status=HTTPStatus.BAD_REQUEST)


def _unavailable(message: str) -> PresetError:
    return PresetError(
        "preset_store_unavailable", message, status=HTTPStatus.SERVICE_UNAVAILABLE
    )


def _not_found() -> PresetError:
    return PresetError("preset_not_found", "scene or saved layer not found", status=HTTPStatus.NOT_FOUND)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"{name} is not valid JSON")


def normalize_preset_name(value: Any) -> str:
    """Return the trimmed name, or raise ``invalid_preset``."""

    if type(value) is not str:
        raise _invalid("name must be a string")
    name = value.strip()
    if not name:
        raise _invalid("name must not be empty")
    if len(name) > MAX_PRESET_NAME_LENGTH:
        raise _invalid(f"name must be at most {MAX_PRESET_NAME_LENGTH} characters")
    if any(unicodedata.category(character) == "Cc" for character in name):
        raise _invalid("name must not contain control characters")
    return name


def normalize_preset_description(value: Any) -> str:
    """Return the trimmed description (``""`` for none), or raise ``invalid_preset``.

    Line breaks are allowed; other control characters aren't.
    """

    if type(value) is not str:
        raise _invalid("description must be a string")
    description = value.strip()
    if len(description) > MAX_PRESET_DESCRIPTION_LENGTH:
        raise _invalid(
            f"description must be at most {MAX_PRESET_DESCRIPTION_LENGTH} characters"
        )
    if any(
        character != "\n" and unicodedata.category(character) == "Cc"
        for character in description
    ):
        raise _invalid("description must not contain control characters other than line breaks")
    return description


def normalize_preset_category(value: Any) -> str:
    """Return the trimmed category, or raise ``invalid_preset`` (D-014, D-030).

    The custom-theme rule (1 to 40 code points after trimming), plus no control
    characters, like the other preset text.
    """

    if type(value) is not str:
        raise _invalid("category must be a string")
    category = value.strip(_CATEGORY_TRIM)
    if not category or len(category) > MAX_PRESET_CATEGORY_LENGTH:
        raise _invalid(
            f"category must be 1 to {MAX_PRESET_CATEGORY_LENGTH} characters after trimming"
        )
    if any(unicodedata.category(character) == "Cc" for character in category):
        raise _invalid("category must not contain control characters")
    return category


def _require_layer_shape(kind: str, structure: Mapping[str, Any]) -> None:
    """A saved layer holds exactly one layer (D-030)."""

    if kind == LAYER_KIND:
        layers = structure.get("layers")
        if not isinstance(layers, list) or len(layers) != 1:
            raise _invalid("a saved layer must hold exactly one layer")


def _record(
    preset_id: str,
    name: str,
    description: str,
    kind: str,
    category: str,
    revision: int,
    structure: dict[str, Any],
) -> dict[str, Any]:
    """A preset as stored: ``description``, ``kind``, and ``category`` only when not
    the default (D-071, D-028), and an empty ``parameters`` so earlier versions still
    load the file (D-012)."""

    preset: dict[str, Any] = {"preset_id": preset_id, "name": name}
    if description:
        preset["description"] = description
    if kind != PRESET_KIND:
        preset["kind"] = kind
    if category != DEFAULT_PRESET_CATEGORY:
        preset["category"] = category
    preset.update(revision=revision, parameters={}, structure=structure)
    return preset


def _kind(preset: Mapping[str, Any]) -> str:
    return preset.get("kind", PRESET_KIND)


def _category(preset: Mapping[str, Any]) -> str:
    return preset.get("category", DEFAULT_PRESET_CATEGORY)


def _summary(preset: Mapping[str, Any]) -> dict[str, Any]:
    """A list entry: every field but the structure."""

    return {
        "preset_id": preset["preset_id"],
        "name": preset["name"],
        "description": preset.get("description", ""),
        "kind": _kind(preset),
        "category": _category(preset),
        "revision": preset["revision"],
    }


def _public(preset: Mapping[str, Any]) -> dict[str, Any]:
    """A stored preset as the API returns it: ``description``, ``kind``, and
    ``category`` always present and no ``parameters`` (D-004, D-012)."""

    return {**_summary(preset), "structure": preset["structure"]}


def _revision(value: Any, *, label: str) -> int:
    if type(value) is not int or value < 1:
        raise _invalid(f"{label} must be a positive integer")
    return value


class PresetStore:
    """Thread-safe create, read, replace, and delete over one preset file."""

    def __init__(
        self,
        path: str | os.PathLike[str] = DEFAULT_PRESET_FILE,
        *,
        validate_structure: StructureValidator,
        id_factory: Callable[[], str] | None = None,
    ):
        self.path = Path(path)
        self._validate_structure = validate_structure
        self._id_factory = id_factory or (lambda: secrets.token_hex(8))
        self._lock = threading.Lock()

    @staticmethod
    def limits() -> dict[str, int]:
        return {
            "max_presets": MAX_PRESETS,
            "max_name_length": MAX_PRESET_NAME_LENGTH,
            "max_description_length": MAX_PRESET_DESCRIPTION_LENGTH,
            "max_category_length": MAX_PRESET_CATEGORY_LENGTH,
        }

    def list(self) -> dict[str, Any]:
        with self._lock:
            presets = self._load_locked()
        return {"presets": [_summary(preset) for preset in presets], "limits": self.limits()}

    def records(self) -> dict[str, Any]:
        """Every preset with its structure, from one locked read (the FFT Library
        read model, D-031). Bounded by ``MAX_PRESETS`` and the launch-structure
        byte cap per record."""

        with self._lock:
            presets = self._load_locked()
        return {"presets": [_public(preset) for preset in presets], "limits": self.limits()}

    def get(self, preset_id: str) -> dict[str, Any]:
        with self._lock:
            presets = self._load_locked()
            return _public(presets[self._index_locked(presets, preset_id)])

    # Each change reads the file before validating the request, so an unreadable
    # store answers 503 whatever the body holds (criterion 4).

    def create(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            presets = self._load_locked()
            name, description, category, structure = self._content(
                payload, allowed={"kind"}
            )
            kind = payload.get("kind", PRESET_KIND)
            if kind not in (PRESET_KIND, LAYER_KIND):
                raise _invalid(f'kind must be "{PRESET_KIND}" or "{LAYER_KIND}"')
            _require_layer_shape(kind, structure)
            self._require_unique_name(presets, name, exclude=None)
            if len(presets) >= MAX_PRESETS:
                raise PresetError(
                    "limit_exceeded",
                    f"at most {MAX_PRESETS} scenes and saved layers can be saved",
                    status=HTTPStatus.BAD_REQUEST,
                )
            preset_id = self._new_id_locked(presets)
            preset = _record(preset_id, name, description, kind, category, 1, structure)
            self._write_locked([*presets, preset])
            return _public(preset)

    def replace(self, preset_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            presets = self._load_locked()
            if isinstance(payload, Mapping) and "kind" in payload:
                # D-029: converting between scenes and saved layers is out of scope.
                raise _invalid("the kind is set when the record is created and can't be replaced")
            name, description, category, structure = self._content(
                payload, allowed={"expected_revision"}
            )
            expected = _revision(payload.get("expected_revision"), label="expected_revision")
            index = self._index_locked(presets, preset_id)
            self._require_revision(presets[index], expected)
            kind = _kind(presets[index])
            _require_layer_shape(kind, structure)
            self._require_unique_name(presets, name, exclude=preset_id)
            # A replace is whole: leaving out the description clears it, leaving
            # out the category resets it to uncategorized (D-029), and any pre-D-004
            # stored parameters are dropped. The stored kind is kept.
            preset = _record(
                preset_id,
                name,
                description,
                kind,
                category,
                presets[index]["revision"] + 1,
                structure,
            )
            updated = list(presets)
            updated[index] = preset
            self._write_locked(updated)
            return _public(preset)

    def recategorize(self, preset_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Change only the category at the expected revision (``PATCH``, D-029).

        The stored structure is kept as it is and not checked again, so a record
        today's launch bounds would refuse can still be recategorized.
        """

        with self._lock:
            presets = self._load_locked()
            if not isinstance(payload, Mapping) or set(payload) != {
                "expected_revision",
                "category",
            }:
                raise _invalid("request must contain expected_revision and category only")
            expected = _revision(payload["expected_revision"], label="expected_revision")
            category = normalize_preset_category(payload["category"])
            index = self._index_locked(presets, preset_id)
            current = presets[index]
            self._require_revision(current, expected)
            preset = _record(
                preset_id,
                current["name"],
                current.get("description", ""),
                _kind(current),
                category,
                current["revision"] + 1,
                current["structure"],
            )
            updated = list(presets)
            updated[index] = preset
            self._write_locked(updated)
            return _public(preset)

    def delete(self, preset_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            presets = self._load_locked()
            if not isinstance(payload, Mapping) or set(payload) != {"expected_revision"}:
                raise _invalid("request must contain expected_revision only")
            expected = _revision(payload["expected_revision"], label="expected_revision")
            index = self._index_locked(presets, preset_id)
            self._require_revision(presets[index], expected)
            self._write_locked(presets[:index] + presets[index + 1 :])
        return {"deleted": True, "preset_id": preset_id}

    def _content(
        self, payload: Mapping[str, Any], *, allowed: set[str]
    ) -> tuple[str, str, str, dict[str, Any]]:
        """Validate the client-supplied content of a create or replace."""

        if not isinstance(payload, Mapping):
            raise _invalid("request body must be a JSON object")
        if "parameters" in payload:
            # D-004: analyzer settings belong to the launch, not to a preset.
            raise _invalid(
                "scenes and saved layers don't hold launch parameters; leave out parameters "
                "(the audio source and analysis window are set at launch)"
            )
        optional = {"description", "category", "kind"}
        unknown = set(payload) - {"name", "description", "category", "structure", *allowed}
        if unknown:
            raise _invalid(f"unknown fields: {', '.join(sorted(unknown))}")
        missing = {"name", "structure", *allowed} - optional - set(payload)
        if missing:
            raise _invalid(f"missing fields: {', '.join(sorted(missing))}")
        name = normalize_preset_name(payload["name"])
        description = normalize_preset_description(payload.get("description", ""))
        category = normalize_preset_category(
            payload.get("category", DEFAULT_PRESET_CATEGORY)
        )
        try:
            structure = self._validate_structure(payload["structure"])
        except ValueError as exc:  # ValidationError is a ValueError
            raise _invalid(str(exc)) from exc
        return name, description, category, dict(structure)

    @staticmethod
    def _index_locked(presets: list[dict[str, Any]], preset_id: Any) -> int:
        for index, preset in enumerate(presets):
            if preset["preset_id"] == preset_id:
                return index
        raise _not_found()

    @staticmethod
    def _require_revision(preset: Mapping[str, Any], expected: int) -> None:
        if preset["revision"] != expected:
            raise PresetError(
                "revision_conflict",
                "the scene or saved layer changed since it was loaded",
                status=HTTPStatus.CONFLICT,
                current_revision=preset["revision"],
            )

    @staticmethod
    def _require_unique_name(
        presets: list[dict[str, Any]], name: str, *, exclude: str | None
    ) -> None:
        folded = name.casefold()
        for preset in presets:
            if preset["preset_id"] != exclude and preset["name"].casefold() == folded:
                raise PresetError(
                    "name_conflict",
                    "a scene or saved layer with this name already exists",
                    status=HTTPStatus.CONFLICT,
                )

    def _new_id_locked(self, presets: list[dict[str, Any]]) -> str:
        existing = {preset["preset_id"] for preset in presets}
        for _ in range(8):
            candidate = self._id_factory()
            if _PRESET_ID_PATTERN.fullmatch(candidate) and candidate not in existing:
                return candidate
        raise RuntimeError("could not generate a unique preset ID")

    def _load_locked(self) -> list[dict[str, Any]]:
        """Read and shape-check the file; a missing file is an empty store."""

        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise _unavailable("the scene and layer file can't be read") from exc
        try:
            # NaN and Infinity aren't JSON; Python accepts them unless told not to.
            document = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
        except (UnicodeDecodeError, ValueError, RecursionError) as exc:
            # RecursionError: deeply nested input; not a ValueError (as in
            # program_files.py). Without it the library route sends no reply.
            raise _unavailable("the scene and layer file is not valid JSON") from exc
        if not isinstance(document, dict) or set(document) != {"version", "presets"}:
            raise _unavailable("the scene and layer file has an unknown layout")
        if document["version"] != PRESET_FILE_VERSION or type(document["version"]) is not int:
            raise _unavailable("the scene and layer file has an unsupported version")
        presets = document["presets"]
        if not isinstance(presets, list) or len(presets) > MAX_PRESETS:
            raise _unavailable("the scene and layer file has an invalid record list")
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        for preset in presets:
            if not self._stored_preset_is_valid(preset):
                raise _unavailable("the scene and layer file contains an invalid record")
            folded = preset["name"].casefold()
            if preset["preset_id"] in seen_ids or folded in seen_names:
                raise _unavailable("the scene and layer file contains duplicate records")
            seen_ids.add(preset["preset_id"])
            seen_names.add(folded)
        return presets

    @staticmethod
    def _stored_preset_is_valid(preset: Any) -> bool:
        if not isinstance(preset, dict):
            return False
        if not _PRESET_FIELDS <= set(preset) <= _PRESET_FIELDS | _OPTIONAL_PRESET_FIELDS:
            return False
        if "description" in preset:
            description = preset["description"]
            try:
                if not description or normalize_preset_description(description) != description:
                    return False
            except PresetError:
                return False
        # D-028: a default kind or category is never stored, so one that is was
        # not written by this store.
        if "kind" in preset and preset["kind"] != LAYER_KIND:
            return False
        if "category" in preset:
            category = preset["category"]
            try:
                if (
                    category == DEFAULT_PRESET_CATEGORY
                    or normalize_preset_category(category) != category
                ):
                    return False
            except PresetError:
                return False
        preset_id = preset["preset_id"]
        revision = preset["revision"]
        if type(preset_id) is not str or not _PRESET_ID_PATTERN.fullmatch(preset_id):
            return False
        if type(revision) is not int or revision < 1:
            return False
        if not isinstance(preset["parameters"], dict) or not isinstance(
            preset["structure"], dict
        ):
            return False
        try:
            _require_layer_shape(_kind(preset), preset["structure"])
        except PresetError:
            return False
        try:
            return normalize_preset_name(preset["name"]) == preset["name"]
        except PresetError:
            return False

    def _write_locked(self, presets: list[dict[str, Any]]) -> None:
        """Replace the file atomically: same-directory temp file, fsync, rename."""

        try:
            encoded = json.dumps(
                {"version": PRESET_FILE_VERSION, "presets": presets},
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8") + b"\n"
        except ValueError:
            # The stored presets load without NaN or Infinity, so this one came from
            # the request; nothing has been written yet.
            raise _invalid("values must be finite numbers") from None
        try:
            write_bytes_atomically(self.path, encoded)
        except OSError as exc:
            raise _unavailable("the scene and layer file can't be written") from exc
