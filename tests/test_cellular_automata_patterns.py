"""Cellular automata patterns: the RLE parser, the classics, and the library index.

``matrix_controller/static/ca_patterns.json`` gives the page every library pattern's
RLE (cellular-automata D-025). Regenerate it with
``python -m tests.test_cellular_automata_patterns --write``.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

from my_programs.cellular_automata.classics import CLASSICS
from my_programs.cellular_automata.engine import Engine
from my_programs.cellular_automata.library import (
    JSLIFE_ROOT,
    build_index,
    load_pattern,
    place_centered,
)
from my_programs.cellular_automata.rle import parse_rle
from my_programs.cellular_automata.palettes import all_palette_names, palette_names
from my_programs.cellular_automata.render import PALETTES
from my_programs.cellular_automata.rule_notation import AUTOMATA, PRESETS, parse_counts
from my_programs.cellular_automata.rules import parse_rule
from my_programs.cellular_automata.starters import STARTERS
from matrix_controller.definitions import (
    CELLULAR_AUTOMATA_PATTERN_IDS,
    CELLULAR_AUTOMATA_RULE_CHOICES,
    application_parameters,
)

# The jslife files that fit 64x64 today (SCOPE.md); a change here is a library change.
JSLIFE_FITTING_COUNT = 34
PAGE_LIBRARY = Path(__file__).resolve().parents[1] / "matrix_controller" / "static" / "ca_patterns.json"


def _rle_without_comments(text: str) -> str:
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line and not line.lstrip().startswith("#"))


def build_page_library() -> dict:
    """Every library id in ``build_index()`` order with its RLE, comments dropped, then
    Wireworld's starter circuits as ``wireworld/<name>`` (D-038). Each entry names
    its automaton, so the editor lists the shown automaton's."""
    patterns = []
    for entry in build_index():
        text = CLASSICS[entry.id] if entry.path is None else entry.path.read_text(encoding="utf-8", errors="replace")
        patterns.append({"id": entry.id, "automaton": "life", "rle": _rle_without_comments(text)})
    for name, text in STARTERS.items():
        patterns.append({"id": f"wireworld/{name}", "automaton": "wireworld", "rle": text})
    return {"patterns": patterns}


def render_page_library() -> str:
    return json.dumps(build_page_library(), indent=1) + "\n"


class PageLibraryTests(unittest.TestCase):
    """A5 (D-025): the page's copy of the library matches the index."""

    def test_the_page_library_is_current(self) -> None:
        self.assertEqual(
            PAGE_LIBRARY.read_text(encoding="utf-8"),
            render_page_library(),
            "regenerate with: python -m tests.test_cellular_automata_patterns --write",
        )

    def test_every_entry_parses_to_the_library_board(self) -> None:
        life = [item for item in build_page_library()["patterns"] if item["automaton"] == "life"]
        for item in life:
            with self.subTest(item["id"]):
                np.testing.assert_array_equal(parse_rle(item["rle"]).cells, load_pattern(item["id"]).cells)
        self.assertEqual(tuple(item["id"] for item in life), CELLULAR_AUTOMATA_PATTERN_IDS)
        # Then the starter circuits (D-038), each with its own automaton.
        starters = [item for item in build_page_library()["patterns"] if item["automaton"] != "life"]
        self.assertEqual([item["id"] for item in starters], [f"wireworld/{name}" for name in STARTERS])
        self.assertEqual({item["automaton"] for item in starters}, {"wireworld"})


class ParserTests(unittest.TestCase):
    def test_run_counted_row_break_skips_rows(self) -> None:
        pattern = parse_rle("x = 2, y = 21\no20$bo!")
        self.assertEqual(pattern.cells.shape, (21, 2))
        self.assertEqual(int(pattern.cells[0, 0]), 1)
        self.assertEqual(int(pattern.cells[1:20].sum()), 0)
        self.assertEqual(int(pattern.cells[20, 1]), 1)

    def test_rule_line_is_returned_and_absent_is_none(self) -> None:
        self.assertEqual(parse_rle("x = 1, y = 1, rule = B36/S23\no!").rule, "B36/S23")
        self.assertIsNone(parse_rle("x = 1, y = 1\no!").rule)

    def test_bang_ends_the_pattern(self) -> None:
        pattern = parse_rle("x = 3, y = 1\n2o!\nthis is ignored 99$ooo")
        self.assertEqual(pattern.cells.tolist(), [[1, 1, 0]])

    def test_comments_and_wrapped_lines(self) -> None:
        text = "#N name\n#C comment\nx = 4, y = 2\n2o\n2b$\n  b3\no!"
        self.assertEqual(parse_rle(text).cells.tolist(), [[1, 1, 0, 0], [0, 1, 1, 1]])

    def test_dot_and_capital_a_are_dead_and_alive(self) -> None:
        self.assertEqual(parse_rle("x = 3, y = 1\n.A.!").cells.tolist(), [[0, 1, 0]])

    def test_live_cell_outside_the_declared_size_is_an_error(self) -> None:
        for text in ("x = 2, y = 1\n3o!", "x = 2, y = 1\no$o!"):
            with self.assertRaises(ValueError):
                parse_rle(text)

    def test_missing_header_and_unknown_characters_are_errors(self) -> None:
        with self.assertRaises(ValueError):
            parse_rle("3o!")
        with self.assertRaises(ValueError):
            parse_rle("x = 3, y = 1\no?o!")

    def test_legacy_decoder_bug_is_fixed(self) -> None:
        # Legacy split on "$" and dropped run counts, so "2$" became one row break.
        pattern = parse_rle("x = 1, y = 3\no2$o!")
        self.assertEqual(pattern.cells[:, 0].tolist(), [1, 0, 1])


class ClassicTests(unittest.TestCase):
    def _engine(self, pattern_id: str) -> tuple[Engine, np.ndarray]:
        start = place_centered(load_pattern(pattern_id).cells, 64, 64)
        return Engine(parse_rule("life"), start), start

    def test_oscillators_and_spaceships_return_to_their_start(self) -> None:
        # Spaceships come back after crossing the 64-cell torus.
        for pattern_id, period in (
            ("classic/pulsar", 3),
            ("classic/pentadecathlon", 15),
            ("classic/glider", 256),
            ("classic/lwss", 128),
        ):
            engine, start = self._engine(pattern_id)
            for _ in range(period):
                engine.step()
            self.assertTrue(np.array_equal(engine.board, start), pattern_id)

    def test_gosper_gun_emits_a_glider_every_thirty_generations(self) -> None:
        engine, start = self._engine("classic/gosper-gun")
        self.assertEqual(int(start.sum()), 36)
        populations = []
        for generation in range(1, 61):
            engine.step()
            if generation % 30 == 0:
                populations.append(int(engine.board.sum()))
        self.assertEqual(populations, [41, 46])

    def test_every_classic_parses_and_names_life(self) -> None:
        for pattern_id, text in CLASSICS.items():
            pattern = parse_rle(text, pattern_id)
            self.assertEqual(pattern.rule, "B3/S23", pattern_id)
            self.assertGreater(int(pattern.cells.sum()), 0, pattern_id)


class LibraryTests(unittest.TestCase):
    def test_index_holds_the_fitting_jslife_files_plus_the_classics(self) -> None:
        index = build_index()
        jslife = [entry for entry in index if entry.path is not None]
        self.assertEqual(len(jslife), JSLIFE_FITTING_COUNT)
        self.assertEqual([e.id for e in index if e.path is None], list(CLASSICS))
        self.assertTrue(all(e.width <= 64 and e.height <= 64 for e in index))
        ids = [e.id for e in index]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("osc/o0045-gun", ids)
        self.assertIn("classic/gosper-gun", ids)

    def test_oversized_files_are_left_out_not_cropped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "small.lif").write_text("x = 3, y = 1, rule = B3/S23\n3o!\n")
            (root / "wide.lif").write_text("x = 65, y = 1, rule = B3/S23\n65o!\n")
            (root / "tall.lif").write_text("#C tall\nx = 1, y = 65\n65$o!\n")
            jslife_ids = [e.id for e in build_index(root) if e.path is not None]
        self.assertEqual(jslife_ids, ["small"])

    def test_every_jslife_file_parses(self) -> None:
        files = sorted(JSLIFE_ROOT.rglob("*.lif"))
        self.assertEqual(len(files), 700)
        for path in files:
            parse_rle(path.read_text(encoding="utf-8", errors="replace"), str(path))

    def test_every_indexed_pattern_loads_and_centers(self) -> None:
        for entry in build_index():
            pattern = load_pattern(entry.id)
            self.assertEqual((pattern.width, pattern.height), (entry.width, entry.height), entry.id)
            board = place_centered(pattern.cells, 64, 64)
            self.assertEqual(int(board.sum()), int(pattern.cells.sum()), entry.id)

    def test_place_centered_centers_and_refuses_oversized(self) -> None:
        board = place_centered(np.ones((2, 4), dtype=np.uint8), 6, 8)
        self.assertEqual(np.argwhere(board).min(axis=0).tolist(), [2, 2])
        with self.assertRaises(ValueError):
            place_centered(np.ones((65, 1), dtype=np.uint8), 64, 64)

    def test_unknown_or_escaping_ids_are_rejected(self) -> None:
        for pattern_id in ("classic/nope", "osc/nope", "../README", "", "osc/../../readme", "/etc/passwd"):
            with self.assertRaises(ValueError, msg=pattern_id):
                load_pattern(pattern_id)



class LaunchChoiceTests(unittest.TestCase):
    """cellular-automata M2: the page's menus stay pinned to the program (D-015, D-016)."""

    def test_pattern_choices_equal_the_library_index_in_order(self) -> None:
        self.assertEqual(
            list(CELLULAR_AUTOMATA_PATTERN_IDS), [entry.id for entry in build_index()]
        )

    def test_rule_choices_are_pattern_the_presets_and_custom(self) -> None:
        self.assertEqual(
            CELLULAR_AUTOMATA_RULE_CHOICES, ("pattern", *PRESETS, "custom")
        )

    def test_palette_choices_are_the_builtin_palettes_and_custom(self) -> None:
        palette = next(
            p for p in application_parameters("cellular_automata") if p.name == "palette"
        )
        # Every automaton's built-ins, then custom (D-033); Life's come first.
        self.assertEqual(palette.choices, all_palette_names())
        self.assertEqual(palette.choices[: len(PALETTES)], tuple(PALETTES))
        for automaton in AUTOMATA:
            self.assertTrue(set(palette_names(automaton)) <= set(palette.choices), automaton)

    def test_rule_notation_matches_parse_rule(self) -> None:
        for text in ("life", "B36/S23", "s23/b3", "23/3", "B2/S"):
            with self.subTest(text=text):
                birth, survive = parse_counts(text)
                rule = parse_rule(text)
                self.assertEqual((birth, survive), (rule.birth, rule.survive))


if __name__ == "__main__":
    if "--write" in sys.argv:
        PAGE_LIBRARY.write_text(render_page_library(), encoding="utf-8")
        print(f"wrote {PAGE_LIBRARY}")
    else:
        unittest.main()
