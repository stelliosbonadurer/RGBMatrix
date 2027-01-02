"""Import boundaries between the control plane, the FFT child, and the pure models.

The check is static. It reads every import statement in a file, including imports
inside functions and ``importlib.import_module("...")`` calls with a literal name,
so a lazy import can't hide. It follows imports that resolve to files in this
repository and checks everything reachable, not just the first file.
"""

from __future__ import annotations

import ast
from collections import deque
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
FFT_ROOT = ROOT / "my_programs" / "fft_program"
DSA_ROOT = ROOT / "my_programs" / "dsa_visualizations"
CA_ROOT = ROOT / "my_programs" / "cellular_automata"
NW_ROOT = ROOT / "my_programs" / "network_watcher"
FT_ROOT = ROOT / "my_programs" / "flight_tracker"
# The two cellular-automata files that drive the panel; everything else is pure.
CA_PANEL_ENTRY_POINTS = frozenset({"main.py", "legacy_baseline.py"})

HARDWARE_AND_AUDIO = frozenset({"rgbmatrix", "numpy", "sounddevice"})


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _module_file(base: Path, dotted: str) -> Path | None:
    target = base.joinpath(*dotted.split("."))
    for candidate in (target.with_suffix(".py"), target / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _package_inits(base: Path, dotted: str) -> list[Path]:
    """The ``__init__.py`` files an import of ``dotted`` executes on the way down."""
    parts = dotted.split(".")
    inits = []
    for depth in range(1, len(parts)):
        init = base.joinpath(*parts[:depth], "__init__.py")
        if init.is_file():
            inits.append(init)
    return inits


def _search_roots(path: Path) -> list[Path]:
    # main.py puts its own directory on sys.path, so FFT modules import
    # ``core``, ``config``, and ``themes`` as top-level names.
    if FFT_ROOT in path.parents:
        return [ROOT, FFT_ROOT]
    # The cellular-automata entry points put my_programs/ on sys.path and import
    # ``cellular_automata.*`` and ``dsa_visualizations.*`` as top-level names.
    if CA_ROOT in path.parents or NW_ROOT in path.parents or FT_ROOT in path.parents:
        return [ROOT, ROOT / "my_programs"]
    return [ROOT]


def _imported_names(tree: ast.AST) -> list[tuple[int, str, tuple[str, ...]]]:
    """(relative level, module, imported names) for every import in the tree."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((0, alias.name, ()) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names = tuple(alias.name for alias in node.names if alias.name != "*")
            found.append((node.level, node.module or "", names))
        elif (
            isinstance(node, ast.Call)
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and (
                (isinstance(node.func, ast.Attribute) and node.func.attr == "import_module")
                or (isinstance(node.func, ast.Name) and node.func.id in {"import_module", "__import__"})
            )
        ):
            found.append((0, node.args[0].value, ()))
    return found


def _resolve(path: Path) -> tuple[set[Path], set[str]]:
    """Repository files and external top-level packages that ``path`` imports directly."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    local: set[Path] = set()
    external: set[str] = set()
    for level, module, names in _imported_names(tree):
        if level:
            base = path.parent
            for _ in range(level - 1):
                base = base.parent
            dotted = [module] if module else []
            candidates = [(base, ".".join(dotted + [name])) for name in names]
            if module:
                candidates.insert(0, (base, module))
            for cand_base, cand in candidates:
                found = _module_file(cand_base, cand)
                if found:
                    local.add(found)
                    local.update(_package_inits(cand_base, cand))
            continue
        resolved = False
        for root in _search_roots(path):
            found = _module_file(root, module)
            if found is None:
                continue
            resolved = True
            local.add(found)
            local.update(_package_inits(root, module))
            for name in names:
                sub = _module_file(root, f"{module}.{name}")
                if sub:
                    local.add(sub)
            break
        if not resolved:
            external.add(module.split(".")[0])
    local.discard(path)
    return local, external


def _reachable(start: Path) -> dict[Path, tuple[Path | None, set[str]]]:
    """Every repository file ``start`` reaches: its parent in the chain and its external imports."""
    seen: dict[Path, tuple[Path | None, set[str]]] = {}
    queue: deque[tuple[Path, Path | None]] = deque([(start, None)])
    while queue:
        path, parent = queue.popleft()
        if path in seen:
            continue
        local, external = _resolve(path)
        seen[path] = (parent, external)
        queue.extend((child, path) for child in sorted(local) if child not in seen)
    return seen


def _chain(seen: dict[Path, tuple[Path | None, set[str]]], path: Path) -> str:
    links = []
    node: Path | None = path
    while node is not None:
        links.append(_rel(node))
        node = seen[node][0]
    return " <- ".join(links)


def _python_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.rglob("*.py") if "__pycache__" not in p.parts)


class ImportBoundaryTests(unittest.TestCase):
    def test_control_plane_stays_hardware_free_and_out_of_the_fft_runtime(self) -> None:
        allowed_fft = FFT_ROOT / "themes"
        problems = []
        for start in _python_files(ROOT / "matrix_controller"):
            seen = _reachable(start)
            for path, (_parent, external) in seen.items():
                for name in sorted(external & HARDWARE_AND_AUDIO):
                    problems.append(f"{name} via {_chain(seen, path)}")
                if FFT_ROOT in path.parents and allowed_fft not in path.parents:
                    problems.append(f"FFT runtime module {_rel(path)} via {_chain(seen, path)}")
        self.assertEqual(
            sorted(set(problems)),
            [],
            "matrix_controller runs as an unprivileged, hardware-free service and must not "
            "import rgbmatrix, NumPy, sounddevice, or FFT runtime code (only "
            "my_programs/fft_program/themes/, for custom-theme parsing). Inject the "
            "validator from the caller, as LibraryStore does, or do the work in the "
            "visualization child and reach it through runtime_transport.",
        )

    def test_only_matrix_app_imports_rgbmatrix_in_the_fft_program(self) -> None:
        importers = sorted(
            _rel(path)
            for path in _python_files(FFT_ROOT)
            if "rgbmatrix" in _resolve(path)[1]
        )
        self.assertEqual(
            importers,
            ["my_programs/fft_program/core/matrix_app.py"],
            "Only MatrixApp.initialize_matrix() in core/matrix_app.py may import "
            "rgbmatrix, so renderers stay testable with fake canvases. Take the canvas "
            "or matrix as an argument instead.",
        )

    def test_dsa_models_and_renderers_import_no_hardware_or_audio(self) -> None:
        problems = []
        for name in ("graph_model.py", "graph_rendering.py"):
            seen = _reachable(DSA_ROOT / name)
            for path, (_parent, external) in seen.items():
                for bad in sorted(external & {"rgbmatrix", "sounddevice"}):
                    problems.append(f"{bad} via {_chain(seen, path)}")
        self.assertEqual(
            problems,
            [],
            "DSA models and renderers must run without the panel or audio. Put native "
            "output in native_matrix.py and pass the canvas in.",
        )

    def test_dsa_programs_do_not_use_upstream_samplebase(self) -> None:
        users = sorted(
            _rel(path)
            for path in _python_files(DSA_ROOT)
            if "samplebase" in _resolve(path)[1]
        )
        self.assertEqual(
            users,
            [],
            "DSA programs must not import upstream samplebase (it needs the ignored "
            "rpi-rgb-led-matrix checkout). Use native_matrix.py.",
        )

    def test_cellular_automata_modules_import_no_hardware_or_audio(self) -> None:
        problems = []
        for path in _python_files(CA_ROOT):
            if path.name in CA_PANEL_ENTRY_POINTS:
                continue
            seen = _reachable(path)
            for reached, (_parent, external) in seen.items():
                for bad in sorted(external & {"rgbmatrix", "sounddevice", "samplebase"}):
                    problems.append(f"{bad} via {_chain(seen, reached)}")
        self.assertEqual(
            problems,
            [],
            "The cellular-automata engine, rules, patterns, and renderer must run "
            "without the panel. Only main.py and legacy_baseline.py drive it.",
        )

    def test_cellular_automata_does_not_import_upstream_samplebase(self) -> None:
        users = sorted(
            _rel(path)
            for path in _python_files(CA_ROOT)
            if "samplebase" in _resolve(path)[1]
        )
        self.assertEqual(users, [], "Use dsa_visualizations/native_matrix.py, not samplebase.")

    def test_network_watcher_is_standard_library_apart_from_main(self) -> None:
        # network-watcher D-001: no NumPy or new packages; only main.py and panel.py drive the panel.
        problems = []
        for path in _python_files(NW_ROOT):
            seen = _reachable(path)
            for reached, (_parent, external) in seen.items():
                banned = {"numpy", "sounddevice", "samplebase"}
                if path.name not in ("main.py", "panel.py"):
                    banned.add("rgbmatrix")
                for bad in sorted(external & banned):
                    problems.append(f"{bad} via {_chain(seen, reached)}")
        self.assertEqual(problems, [])

    def test_flight_tracker_is_standard_library_apart_from_main(self) -> None:
        # flight-tracker: no new packages on the Pi; only main.py and panel.py may drive the panel.
        problems = []
        for path in _python_files(FT_ROOT):
            seen = _reachable(path)
            for reached, (_parent, external) in seen.items():
                allowed = set(sys.stdlib_module_names)
                if path.name in ("main.py", "panel.py"):
                    allowed.add("rgbmatrix")
                for bad in sorted(external - allowed):
                    problems.append(f"{bad} via {_chain(seen, reached)}")
        self.assertEqual(problems, [])

    def test_the_control_plane_reaches_only_the_flight_trackers_home_parser(self) -> None:
        # flight-tracker D-018: the Home file's parser is the one flight module the
        # controller may import (to check a save), and it imports no other flight module.
        expected = ["my_programs/flight_tracker/__init__.py", "my_programs/flight_tracker/home.py"]
        reached = set()
        for start in _python_files(ROOT / "matrix_controller"):
            reached |= {path for path in _reachable(start) if FT_ROOT in path.parents}
        self.assertEqual(sorted(_rel(path) for path in reached), expected)
        own = {path for path in _reachable(FT_ROOT / "home.py") if FT_ROOT in path.parents}
        self.assertEqual(sorted(_rel(path) for path in own), ["my_programs/flight_tracker/home.py"])

    def test_weighting_helpers_import_no_numpy_or_core(self) -> None:
        start = FFT_ROOT / "config" / "weighting.py"
        seen = _reachable(start)
        problems = [
            f"numpy via {_chain(seen, path)}"
            for path, (_parent, external) in seen.items()
            if "numpy" in external
        ] + [
            f"{_rel(path)} via {_chain(seen, path)}"
            for path in seen
            if (FFT_ROOT / "core") in path.parents
        ]
        self.assertEqual(
            problems,
            [],
            "config/weighting.py must import no NumPy and no core module, so "
            "config.settings can use it without an import cycle. Evaluate curves on "
            "arrays in core/analysis_plan.py instead.",
        )


if __name__ == "__main__":
    unittest.main()
