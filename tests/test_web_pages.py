"""Checks on the web pages' files and their JavaScript (web-control-refactor M4).

- The flag-string fixture the page JavaScript is tested against must match
  ``ParameterSpec.cli_arguments``. Regenerate it with
  ``python -m tests.test_web_pages --write-fixture``.
- Every page asset has a literal route, and every module import resolves to one.
- No page mentions the fixed pairing code (D-013) or carries inline script/style.
- ``node --test`` runs the JavaScript tests under ``tests/js``; skipped without
  Node 22 or newer.
- Custom FFT theme documents the page builds agree with the FFT's parser
  (fft-themes M3 criterion 2); also skipped without Node.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from posixpath import dirname, join, normpath

from matrix_controller.registry import build_default_registry
from matrix_controller.web_service import PROGRAM_PAGE_CONNECT_HOSTS, PROGRAM_PAGE_IMAGE_HOSTS, STATIC_ASSETS


ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "matrix_controller" / "static"
FIXTURE = ROOT / "tests" / "fixtures" / "cli_flag_vectors.json"
JS_TESTS = ROOT / "tests" / "js"
PAGES = ("home.html", "program.html", "telemetry.html", "fft_library.html", "library.html", "color_driver.html",
         "network_watch.html")

# Values beyond each parameter's default that exercise every cli_arguments rule:
# both boolean forms, a fixed true value, Python float formatting, and strings
# that need quoting on the page.
EXTRA_VALUES = {
    "led_no_hardware_pulse": (True,),
    "led_show_refresh": (True,),
    "led_pixel_mapper": ("Rotate:90", "U-mapper;Rotate:180"),
    "led_panel_type": ("FM6126A",),
    "delay": (0.0, 2.0, 0.00005, 1.25, 0.1, 0.0001),
    "frame_duration": (0.01, 10.0, 0.333),
    "directed": (True,),
    "connected": (False,),
    "e": (45,),
    "seed": (2_147_483_647,),
}


def build_fixture() -> dict:
    registry = build_default_registry()
    seen: dict[str, object] = {}
    for spec in registry.list():
        for parameter in (*spec.matrix_parameters, *spec.parameters):
            # Two programs share a name (delay, n, seed) with different ranges;
            # keep each distinct contract once.
            key = json.dumps(parameter.as_public_dict(), sort_keys=True)
            seen.setdefault(key, parameter)
    cases = []
    for parameter in seen.values():
        values = (parameter.default, *EXTRA_VALUES.get(parameter.name, ()))
        for value in values:
            try:
                normalized = parameter.normalize(value)
            except ValueError:
                continue  # outside this contract's range (a shared name)
            cases.append(
                {
                    "parameter": parameter.as_public_dict(),
                    "value": normalized,
                    "argv": parameter.cli_arguments(normalized),
                }
            )
    return {
        "about": "ParameterSpec.cli_arguments vectors for the page JavaScript "
        "(tests/test_web_pages.py).",
        "cases": cases,
    }


def write_fixture() -> None:
    FIXTURE.write_text(json.dumps(build_fixture(), indent=1) + "\n", encoding="utf-8")


class FlagFixtureTests(unittest.TestCase):
    def test_fixture_matches_the_python_rules(self) -> None:
        stored = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(
            stored,
            build_fixture(),
            "regenerate with: python -m tests.test_web_pages --write-fixture",
        )

    def test_fixture_covers_every_rule(self) -> None:
        cases = build_fixture()["cases"]
        argv = [case["argv"] for case in cases]
        self.assertIn([], argv)  # false with no negative flag
        self.assertIn(["--not-connected"], argv)
        self.assertIn(["--led-no-hardware-pulse", "1"], argv)
        self.assertIn(["--delay", "5e-05"], argv)
        self.assertIn(["--delay", "2.0"], argv)  # a whole float keeps its ".0"
        self.assertIn(["--led-pixel-mapper", ""], argv)


class PageAssetTests(unittest.TestCase):
    def test_every_static_file_has_a_route_and_every_route_a_file(self) -> None:
        on_disk = {
            path.relative_to(STATIC).as_posix()
            for path in STATIC.rglob("*")
            if path.is_file() and path.name != ".DS_Store"
        }
        routed = {filename for filename, _content_type in STATIC_ASSETS.values()}
        self.assertEqual(
            on_disk - routed,
            {"home.html", "program.html", "setup.html", "telemetry.html", "fft_library.html",
             "library.html", "color_driver.html", "network_watch.html"},
        )
        self.assertEqual(routed - on_disk, set())
        for route, (filename, _content_type) in STATIC_ASSETS.items():
            self.assertEqual(route, f"/static/{filename}")

    def test_module_imports_and_page_references_resolve_to_routes(self) -> None:
        import_pattern = re.compile(r"""(?<!_)(?:from|import)\s*\(?\s*['"]([^'"]+)['"]""")
        found = 0
        for route, (filename, content_type) in STATIC_ASSETS.items():
            if "javascript" not in content_type:
                continue
            for target in import_pattern.findall((STATIC / filename).read_text(encoding="utf-8")):
                found += 1
                with self.subTest(module=filename, target=target):
                    self.assertTrue(target.startswith("./") or target.startswith("../"))
                    self.assertIn(normpath(join(dirname(route), target)), STATIC_ASSETS)
        self.assertGreaterEqual(found, 8)  # the pattern really finds the imports
        reference = re.compile(r"""(?:src|href)="(/static/[^"]+)\"""")
        for page in PAGES:
            for target in reference.findall((STATIC / page).read_text(encoding="utf-8")):
                with self.subTest(page=page, target=target):
                    self.assertIn(target, STATIC_ASSETS)

    def test_no_page_mentions_the_fixed_pairing_code(self) -> None:
        for path in STATIC.rglob("*"):
            if path.is_file() and path.suffix in {".html", ".js", ".css"}:
                with self.subTest(path=path.name):
                    self.assertNotIn("000000", path.read_text(encoding="utf-8"))

    def test_pages_carry_no_inline_script_or_style(self) -> None:
        # The page policy allows only same-origin scripts and styles.
        for page in PAGES:
            text = (STATIC / page).read_text(encoding="utf-8")
            with self.subTest(page=page):
                self.assertNotRegex(text, r"<script(?![^>]*\bsrc=)")
                self.assertNotIn("<style", text)
                self.assertNotRegex(text, r"\sstyle=")
                self.assertNotRegex(text, r"\son[a-z]+=")

    def test_the_tile_template_is_on_the_one_allowed_image_host(self) -> None:
        # flight-tracker D-017: the street map loads from exactly the host its page's
        # img-src names, and only Flight Tracker's page names one.
        text = (STATIC / "js" / "programs" / "flight_tracker.js").read_text(encoding="utf-8")
        (template,) = re.findall(r"export const TILE_TEMPLATE = '([^']+)';", text)
        self.assertEqual(PROGRAM_PAGE_IMAGE_HOSTS, {"flight_tracker": template.split("/{z}")[0]})
        outside = {
            path.relative_to(STATIC).as_posix()
            for path in STATIC.rglob("*.js")
            if "tile.openstreetmap.org" in path.read_text(encoding="utf-8")
        }
        self.assertEqual(outside, {"js/programs/flight_tracker.js"})

    def test_the_place_search_is_on_the_one_allowed_connect_host(self) -> None:
        # flight-tracker D-022: the phone's place search goes to exactly the host its
        # page's connect-src names, and only Flight Tracker's page names one.
        text = (STATIC / "js" / "programs" / "flight_tracker.js").read_text(encoding="utf-8")
        (endpoint,) = re.findall(r"export const SEARCH_ENDPOINT = '([^']+)';", text)
        self.assertEqual(PROGRAM_PAGE_CONNECT_HOSTS, {"flight_tracker": endpoint.removesuffix("/search")})
        outside = {
            path.relative_to(STATIC).as_posix()
            for path in STATIC.rglob("*.js")
            if "nominatim.openstreetmap.org" in path.read_text(encoding="utf-8")
        }
        self.assertEqual(outside, {"js/programs/flight_tracker.js"})


def _node() -> str | None:
    node = shutil.which("node")
    if node is None:
        return None
    try:
        version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
        major = int(version.stdout.strip().lstrip("v").split(".")[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    # Node 22 loads these .js files as ES modules without a package.json.
    return node if major >= 22 else None


class JavaScriptTests(unittest.TestCase):
    def test_node_suite_passes(self) -> None:
        node = _node()
        if node is None:
            self.skipTest("Node 22 or newer is not installed")
        files = sorted(str(path) for path in JS_TESTS.glob("*.test.mjs"))
        self.assertTrue(files)
        result = subprocess.run(
            [node, "--test", *files], cwd=ROOT, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])


# Builds documents the way the Theme Maker does and says whether the page
# accepts each; the parser must agree (fft-themes D-008, D-012, M3 criterion 2).
_THEME_CASES_SCRIPT = r"""
const themes = await import(process.argv[1]);
const full = () => {
  return Array.from({length: themes.MAX_STOPS}, (_stop, index) =>
    ({position: index / (themes.MAX_STOPS - 1), color: [255 - index, 0, index]}));
};
const theme = (changes = {}) => {
  const made = themes.newTheme([]);
  return {...made, display_name: changes.name ?? made.display_name, ...changes};
};
const many = (count, changes = {}) => Array.from({length: count}, (_unused, index) =>
  theme({name: `my_t${index}`, ...changes}));
const cases = {
  new_theme: {themes: [themes.newTheme([])]},
  legacy_without_category: {themes: [(() => { const item = theme({name: 'my_legacy'}); delete item.category; return item; })()]},
  legacy_without_display_name: themes.savedDocument({themes: [theme({name: 'my_legacy'})]}),
  longest_display_name: {themes: [theme({display_name: '\u{1f600}'.repeat(themes.MAX_DISPLAY_NAME)})]},
  equal_display_names: {themes: [theme({display_name: 'Dusk'}), theme({display_name: 'Dusk'})]},
  no_break_spaces: {themes: [theme({display_name: '\u00a0Dusk\u00a0'})]},
  display_name_empty: {themes: [theme({display_name: ''})]},
  display_name_too_long: {themes: [theme({display_name: 'x'.repeat(themes.MAX_DISPLAY_NAME + 1)})]},
  display_name_edge_space: {themes: [theme({display_name: 'Dusk '})]},
  display_name_tab: {themes: [theme({display_name: 'Du\tsk'})]},
  display_name_c1_control: {themes: [theme({display_name: 'Du\u0085sk'})]},
  empty: {themes: []},
  longest_name_and_description: {themes: [theme({name: `my_${'a'.repeat(29)}`, description: '\u00e9'.repeat(80)})]},
  longest_category: {themes: [theme({category: '\u00e9'.repeat(themes.MAX_CATEGORY)})]},
  full_lists: {themes: [theme({axis: 'column', stops: full(), overflow: [full(), full(), full(), full()]})]},
  thirty_two: {themes: many(32)},
  near_the_cap: {themes: many(10, {stops: full(), overflow: [full(), full(), full(), full()]})},
  over_the_cap: {themes: many(32, {stops: full(), overflow: [full(), full(), full(), full()]})},
  thirty_three: {themes: many(33)},
  name_too_long: {themes: [theme({name: `my_${'a'.repeat(30)}`})]},
  duplicate: {themes: [theme({name: 'my_a'}), theme({name: 'my_a'})]},
  description_too_long: {themes: [theme({description: 'x'.repeat(81)})]},
  category_too_long: {themes: [theme({category: 'x'.repeat(themes.MAX_CATEGORY + 1)})]},
  category_has_edge_space: {themes: [theme({category: ' custom'})]},
  decreasing: {themes: [theme({stops: [{position: 0, color: [0, 0, 0]}, {position: 0.7, color: [0, 0, 0]},
    {position: 0.3, color: [0, 0, 0]}, {position: 1, color: [0, 0, 0]}]})]},
  five_overflow: {themes: [theme({overflow: Array.from({length: 5}, full)})]},
};
// New theme copies (fft-authoring-workflow D-023): every copyable built-in in the
// catalog, and a copy of a longest-named custom theme.
const {readFileSync} = await import('node:fs');
const catalog = JSON.parse(readFileSync('matrix_controller/static/fft_catalog.json', 'utf8'));
const builtins = themes.themeMetadata(catalog.structure, catalog.structure.layers[0].layer_type);
const copies = [];
for (const source of themes.themeSources(builtins, []).sources) {
  copies.push(themes.copyTheme(source, copies));
}
const longest = theme({name: `my_${'a'.repeat(29)}`, category: 'Chill'});
copies.push(longest, themes.copyTheme(themes.themeSources([], [longest]).sources[0], [longest]));
cases.copies = {themes: copies};
// What the Theme Maker saves: every scheme and shade, from few to the most colors, blended
// and in hard steps, with overflow colors of each kind.
const maker = await import(new URL('theme_maker.js', process.argv[1]));
const made = [];
for (const [scheme] of maker.SCHEMES) {
  for (const [shades] of maker.SHADES) {
    let draft = maker.newDraft();
    let list = maker.generated({...draft.lists[0], scheme, shades, top: maker.TOPS[made.length % maker.TOPS.length][0]});
    for (let more = made.length % 13; more > 0; more -= 1) list = maker.inserted(list, 1 + more % (list.colors.length - 1));
    list = maker.placed(list, 1, 0.12345);
    if (made.length % 2) list = maker.withSteps(list, true);
    draft = maker.withOverflow(maker.withList(draft, 0, list), maker.OVERFLOWS[made.length % 3][0]);
    made.push(maker.themeOf(draft, themes.newTheme(made)));
  }
}
cases.made = {themes: made};
const out = Object.fromEntries(Object.entries(cases).map(([name, document]) =>
  [name, {document, ok: Object.keys(themes.themeErrors(document)).length === 0}]));
const parityDocument = {themes: [theme({
  name: 'my_parity', description: 'Metadata parity', category: 'constructor', axis: 'column',
  stops: [{position: 0, color: [1, 2, 3]}, {position: 1, color: [4, 5, 6]}],
  overflow: [[{position: 0, color: [7, 8, 9]}, {position: 1, color: [10, 11, 12]}]],
})]};
out.parity = {
  document: parityDocument,
  metadata: themes.savedThemeMetadata({error: null, document: parityDocument})[0],
};
out.limits = {
  MAX_THEMES: themes.MAX_THEMES, MIN_STOPS: themes.MIN_STOPS, MAX_STOPS: themes.MAX_STOPS,
  MAX_OVERFLOW_LAYERS: themes.MAX_OVERFLOW, MAX_DESCRIPTION: themes.MAX_DESCRIPTION,
  MAX_CATEGORY: themes.MAX_CATEGORY, MAX_DISPLAY_NAME: themes.MAX_DISPLAY_NAME,
  MAX_DOCUMENT_BYTES: themes.MAX_DOCUMENT_BYTES, AXES: themes.AXES,
};
process.stdout.write(JSON.stringify(out));
"""


class CustomThemeDocumentTests(unittest.TestCase):
    def test_page_documents_agree_with_the_fft_parser(self) -> None:
        from my_programs.fft_program.themes import custom

        node = _node()
        if node is None:
            self.skipTest("Node 22 or newer is not installed")
        module = (STATIC / "js" / "programs" / "fft_themes.js").as_uri()
        result = subprocess.run(
            [node, "--input-type=module", "-e", _THEME_CASES_SCRIPT, module],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        cases = json.loads(result.stdout)
        limits = cases.pop("limits")
        parity = cases.pop("parity")
        for name in ("MAX_THEMES", "MIN_STOPS", "MAX_STOPS", "MAX_OVERFLOW_LAYERS",
                     "MAX_DESCRIPTION", "MAX_CATEGORY", "MAX_DISPLAY_NAME",
                     "MAX_DOCUMENT_BYTES"):
            self.assertEqual(limits[name], getattr(custom, name), name)
        self.assertEqual(tuple(limits["AXES"]), custom.AXES)
        expected = {"new_theme", "legacy_without_category", "legacy_without_display_name",
                    "longest_display_name", "equal_display_names", "no_break_spaces", "empty",
                    "longest_name_and_description", "longest_category", "full_lists",
                    "thirty_two", "near_the_cap", "copies", "made"}
        self.assertEqual({name for name, case in cases.items() if case["ok"]}, expected)
        for name, case in cases.items():
            with self.subTest(case=name):
                try:
                    custom.parse_custom_themes(case["document"])
                    accepted = True
                except custom.CustomThemeError:
                    accepted = False
                self.assertEqual(accepted, case["ok"])

        from my_programs.fft_program.themes import registry

        (theme_class,) = custom.parse_custom_themes(parity["document"])
        # The running FFT reports IDs only; names come from the saved file (D-019).
        self.assertEqual(parity["metadata"].pop("display_name"), "my_parity")
        self.assertEqual(registry._theme_metadata(theme_class), parity["metadata"])


# The pattern editor's documents and frames, built the way the page does; the
# program must read them alike (cellular-automata M4, A2 and A3).
_CA_CASES_SCRIPT = r"""
const board = await import(process.argv[1]);
const make = (width, height, cells) => {
  const b = board.createBoard(width, height);
  for (const [x, y, state] of cells) board.paint(b, x, y, state);
  return b;
};
const glider = make(64, 64, [[10, 10, 1], [11, 11, 1], [9, 12, 1], [10, 12, 1], [11, 12, 1], [40, 50, 1]]);
const mirrored = board.createBoard();
board.stroke(mirrored, [3, 3], [20, 9], 1, 'both');
const dense = board.createBoard();
for (let index = 0; index < dense.cells.length; index += 3) dense.cells[index] = 1;
const multi = make(64, 64, [[0, 0, 1], [1, 0, 2], [63, 63, 3], [5, 30, 2]]);
// M8 (D-044): ants beyond the colored cells widen the saved box.
const antBoard = make(64, 64, [[20, 20, 1], [21, 20, 3]]);
for (const [x, y, taps] of [[18, 25, 1], [24, 19, 5], [30, 30, 3]]) for (let i = 0; i < taps; i += 1) board.tapAnt(antBoard, x, y);
const antRle = board.encodeRle(antBoard, 'LLRR');
const antPlaced = board.placeCentered(board.decodeRle(antRle));
// M9 (D-049): an elementary waterfall saves only its newest row, placed back on it.
const waterfall = make(64, 64, [[3, 10, 1], [40, 62, 1], [7, 63, 1], [9, 63, 1], [50, 63, 1]]);
const rowRle = board.encodeRle(board.newestRowOnly(waterfall), board.chosenRule({automaton: 'elementary', elementary_rule: 90}));
const rowPlaced = board.placeRow(board.decodeRle(rowRle));
const out = {
  rle: {
    glider: board.encodeRle(glider, 'B3/S23'),
    mirrored: board.encodeRle(mirrored, 'B36/S23'),
    dense: board.encodeRle(dense, 'B3/S23'),
    empty: board.encodeRle(board.createBoard(), 'B3/S23'),
    multi: board.encodeRle(multi, 'B3/S23'),
  },
  boards: {glider: Array.from(glider.cells), mirrored: Array.from(mirrored.cells), dense: Array.from(dense.cells), multi: Array.from(multi.cells)},
  frame: board.encodeFrame(multi),
  ants: {rle: antRle, board: Array.from(antBoard.cells), ants: antBoard.ants, placed: antPlaced.ants, frame: board.frameAnts(antBoard)},
  elementary: {
    rle: rowRle, placed: Array.from(rowPlaced.cells),
    rules: Object.fromEntries([0, 30, 255, 256, -1, 2.5, '90', ''].map(rule => [JSON.stringify(rule), board.elementaryRuleProblem(rule) === ''])),
    fallback: board.chosenRule({automaton: 'elementary', elementary_rule: 300}),
  },
  constants: {
    PRESETS: board.PRESETS, AUTOMATON_STATES: board.AUTOMATON_STATES, MAX_PATTERNS: board.MAX_PATTERNS,
    MAX_NAME_LENGTH: board.MAX_NAME_LENGTH, CHUNK_DIGITS: board.CHUNK_DIGITS, MAX_CHUNKS: board.MAX_CHUNKS,
    SIZE: board.SIZE, BRIANS_BRAIN_NOTATION: board.BRIANS_BRAIN_NOTATION,
    WIREWORLD_NOTATION: board.WIREWORLD_NOTATION, LANGTONS_ANT: board.LANGTONS_ANT,
    ANT_TURN_LETTERS: board.ANT_TURN_LETTERS, ANT_RULE_LENGTH: board.ANT_RULE_LENGTH, MAX_ANTS: board.MAX_ANTS,
    ANT_HEADINGS: board.ANT_HEADINGS, ELEMENTARY: board.ELEMENTARY, ELEMENTARY_RULES: board.ELEMENTARY_RULES,
    NEIGHBORHOOD_SIZES: board.NEIGHBORHOOD_SIZES, CYCLIC_COLORS_RANGE: board.CYCLIC_COLORS_RANGE,
  },
  cyclicNotation: [board.cyclicNotation(12, 1, 'von-neumann'), board.cyclicNotation(5, 3, 'moore')],
  names: Object.fromEntries(['ok', '', 'x'.repeat(41), ' a', 'a\u0085b', 'été'].map(name => [name, board.nameProblem(name) === ''])),
  antRules: Object.fromEntries(['RL', 'llrr', ' RLNU ', 'R', 'R'.repeat(17), 'RX', '-RL', ''].map(rule => [rule, board.antRuleProblem(rule) === ''])),
};
process.stdout.write(JSON.stringify(out));
"""


_CA_PALETTE_SCRIPT = r"""
const palettes = await import(process.argv[1]);
const colors = palettes.paletteColors('custom', 'life', {palettes: {life: {
  dead: '#101010', alive: '#ff0000', newborn: '#00ff00', old: '#0000ff', trail: '#7f3f21'}}});
const ages = Array.from({length: 40}, (_unused, index) => palettes.ageColor(colors, index + 1));
const trail = Array.from({length: palettes.TRAIL_GENERATIONS}, (_unused, index) => palettes.trailColor(colors, index + 1));
const cyclic = {};
for (const [name, stops] of Object.entries(palettes.BUILTIN.cyclic)) {
  cyclic[name] = Object.fromEntries([3, 5, 7, 12, 16].map(count => [count, palettes.cyclicColors(stops, count)]));
}
const states = Object.fromEntries(Object.entries(palettes.BUILTIN).map(([automaton, named]) =>
  [automaton, palettes.stateColors(automaton, Object.values(named)[0], automaton === 'cyclic' ? 9 : 3)]));
const ants = Object.fromEntries(Object.entries(palettes.BUILTIN['langtons-ant']).map(([name, colors]) =>
  [name, Object.fromEntries([2, 3, 7, 16].map(count => [count, palettes.antColors(colors, count)]))]));
console.log(JSON.stringify({
  BUILTIN: palettes.BUILTIN, CUSTOM_DEFAULT: palettes.CUSTOM_DEFAULT, ROLES: palettes.ROLES,
  AGE_SPAN: palettes.AGE_SPAN, TRAIL_GENERATIONS: palettes.TRAIL_GENERATIONS, colors, ages, trail,
  AUTOMATON_ROLES: palettes.AUTOMATON_ROLES, AGE_MODE_AUTOMATA: palettes.AGE_MODE_AUTOMATA,
  all: palettes.allPaletteNames(), cyclic, states, ants,
}));
"""


class CellularAutomataPaletteTests(unittest.TestCase):
    def test_page_palettes_and_age_colors_agree_with_the_program(self) -> None:
        from my_programs.cellular_automata import palettes

        node = _node()
        if node is None:
            self.skipTest("Node 22 or newer is not installed")
        module = (STATIC / "js" / "programs" / "ca_palettes.js").as_uri()
        result = subprocess.run(
            [node, "--input-type=module", "-e", _CA_PALETTE_SCRIPT, module],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        out = json.loads(result.stdout)
        self.assertEqual(out["BUILTIN"], palettes.BUILTIN)
        self.assertEqual(out["CUSTOM_DEFAULT"], palettes.CUSTOM_DEFAULT)
        self.assertEqual(tuple(out["ROLES"]), palettes.ROLES)
        self.assertEqual(out["AGE_SPAN"], palettes.AGE_SPAN)
        self.assertEqual(out["TRAIL_GENERATIONS"], palettes.TRAIL_GENERATIONS)
        table = palettes.color_table({role: palettes.parse_hex(out["colors"][role]) for role in palettes.ROLES}, True)
        hexed = lambda rgb: "#%02x%02x%02x" % rgb  # noqa: E731
        for age, color in enumerate(out["ages"], start=1):
            self.assertEqual(color, hexed(table[min(palettes.ALIVE_BASE + age - 1, 255)]), age)
        for since, color in enumerate(out["trail"], start=1):
            expected = table[since]
            self.assertEqual(color, hexed(expected) if expected else out["colors"]["dead"], since)
        # M6 (D-033): every automaton's roles, the launch choices, and the cyclic sampling.
        self.assertEqual({key: tuple(value) for key, value in out["AUTOMATON_ROLES"].items()}, palettes.AUTOMATON_ROLES)
        self.assertEqual(set(out["AGE_MODE_AUTOMATA"]), palettes.AGE_MODE_AUTOMATA)
        self.assertEqual(tuple(out["all"]), palettes.all_palette_names())
        for name, by_count in out["cyclic"].items():
            stops = palettes.resolve("cyclic", name)
            for count, colors in by_count.items():
                expected = [hexed(rgb) for rgb in palettes.cyclic_colors(stops, int(count))]
                self.assertEqual(colors, expected, (name, count))
        for automaton, colors in out["states"].items():
            first = next(iter(palettes.BUILTIN[automaton]))
            resolved = palettes.resolve(automaton, first)
            expected = palettes.state_colors(automaton, resolved, 9 if automaton == "cyclic" else 3)
            self.assertEqual(colors, [hexed(rgb) for rgb in expected], automaton)
        # M8 (D-045): the ant's colors between first and last.
        for name, by_count in out["ants"].items():
            resolved = palettes.resolve("langtons-ant", name)
            for count, colors in by_count.items():
                self.assertEqual(colors, [hexed(rgb) for rgb in palettes.ant_colors(resolved, int(count))], (name, count))


class CellularAutomataEditorTests(unittest.TestCase):
    def test_page_patterns_and_frames_agree_with_the_program(self) -> None:
        import numpy as np

        from my_programs.cellular_automata import config_file, frame_codec, rule_notation
        from my_programs.cellular_automata.library import place_centered
        from my_programs.cellular_automata.rle import parse_rle

        node = _node()
        if node is None:
            self.skipTest("Node 22 or newer is not installed")
        module = (STATIC / "js" / "programs" / "ca_board.js").as_uri()
        result = subprocess.run(
            [node, "--input-type=module", "-e", _CA_CASES_SCRIPT, module],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        out = json.loads(result.stdout)
        constants = out["constants"]
        self.assertEqual(constants["PRESETS"], rule_notation.PRESETS)
        self.assertEqual(constants["AUTOMATON_STATES"], config_file.AUTOMATON_STATES)
        self.assertEqual(constants["MAX_PATTERNS"], config_file.MAX_PATTERNS)
        self.assertEqual(constants["MAX_NAME_LENGTH"], config_file.MAX_NAME_LENGTH)
        self.assertEqual(constants["SIZE"], config_file.BOARD_SIZE)
        self.assertEqual(constants["CHUNK_DIGITS"], frame_codec.CHUNK_DIGITS)
        self.assertEqual(constants["MAX_CHUNKS"], frame_codec.MAX_CHUNKS)
        self.assertEqual(constants["BRIANS_BRAIN_NOTATION"], rule_notation.BRIANS_BRAIN_NOTATION)
        self.assertEqual(constants["WIREWORLD_NOTATION"], rule_notation.WIREWORLD_NOTATION)
        # M8 (D-041 to D-044): the ant constants, turn-rule check, and RLE ants.
        self.assertEqual(constants["LANGTONS_ANT"], rule_notation.LANGTONS_ANT)
        self.assertEqual(set(constants["ANT_TURN_LETTERS"]), set(rule_notation.ANT_TURNS))
        self.assertEqual(tuple(constants["ANT_RULE_LENGTH"]), rule_notation.ANT_RULE_LENGTH)
        self.assertEqual(constants["MAX_ANTS"], rule_notation.MAX_ANTS)
        self.assertEqual(constants["ANT_HEADINGS"], rule_notation.ANT_HEADINGS)
        for rule, ok in out["antRules"].items():
            with self.subTest(rule=rule):
                try:
                    rule_notation.check_ant_rule(rule)
                    accepted = True
                except ValueError:
                    accepted = False
                self.assertEqual(accepted, ok)
        ants = out["ants"]
        # Place, three turns, and a fifth tap removes (D-046).
        self.assertEqual(ants["ants"], [[18, 25, 0], [30, 30, 2]])
        self.assertEqual(ants["frame"], ants["ants"])
        config_file.validate_document({"patterns": [{"name": "a", "automaton": "langtons-ant", "rle": ants["rle"]}]})
        pattern = parse_rle(ants["rle"], "ants", max_state=3)
        # The box runs from (18, 20) to (30, 30): the ants widen it.
        self.assertEqual((pattern.width, pattern.height), (13, 11))
        self.assertEqual(pattern.ants, ((0, 5, 0), (12, 10, 2)))
        self.assertEqual(pattern.cells[0, 2:4].tolist(), [1, 3])
        from my_programs.cellular_automata.library import centered_ants

        self.assertEqual(
            [list(ant) for ant in centered_ants(pattern.ants, pattern.height, pattern.width, 64, 64)], ants["placed"]
        )
        # M9 (D-047 to D-049): the elementary constants, rule check, and one-row patterns.
        from my_programs.cellular_automata.library import place_row

        self.assertEqual(constants["ELEMENTARY"], rule_notation.ELEMENTARY)
        self.assertEqual(tuple(constants["ELEMENTARY_RULES"]), rule_notation.ELEMENTARY_RULES)
        elementary = out["elementary"]
        for text, ok in elementary["rules"].items():
            rule = json.loads(text)
            if isinstance(rule, str):
                # The page's field gives text; the registry gets the parsed integer.
                ok_python = rule.strip().lstrip("-").isdigit() and 0 <= int(rule) <= 255
            else:
                try:
                    rule_notation.check_elementary_rule(rule)
                    ok_python = True
                except ValueError:
                    ok_python = False
            with self.subTest(rule=text):
                self.assertEqual(ok, ok_python)
        self.assertEqual(elementary["fallback"], rule_notation.elementary_notation(30))
        config_file.validate_document({"patterns": [{"name": "row", "automaton": "elementary", "rle": elementary["rle"]}]})
        row = parse_rle(elementary["rle"], "row")
        self.assertEqual((row.height, row.rule), (1, rule_notation.elementary_notation(90)))
        np.testing.assert_array_equal(
            place_row(row.cells, 64, 64), np.array(elementary["placed"], dtype=np.uint8).reshape(64, 64)
        )
        self.assertEqual(np.nonzero(place_row(row.cells, 64, 64)[63])[0].tolist(), [10, 12, 53])  # 44 wide, centered
        self.assertEqual(constants["NEIGHBORHOOD_SIZES"], rule_notation.NEIGHBORHOOD_SIZES)
        self.assertEqual(tuple(constants["CYCLIC_COLORS_RANGE"]), rule_notation.CYCLIC_COLORS_RANGE)
        self.assertEqual(
            out["cyclicNotation"],
            [rule_notation.cyclic_notation(12, 1, "von-neumann"), rule_notation.cyclic_notation(5, 3, "moore")],
        )
        for name, cells in out["boards"].items():
            with self.subTest(rle=name):
                states = 4 if name == "multi" else 2
                pattern = parse_rle(out["rle"][name], name, max_state=states - 1)
                board = place_centered(pattern.cells, 64, 64)
                expected = np.array(cells, dtype=np.uint8).reshape(64, 64)
                # Encoding trims to the live area, so compare the live cells' shape.
                rows, cols = np.nonzero(expected)
                trimmed = expected[rows.min() : rows.max() + 1, cols.min() : cols.max() + 1]
                np.testing.assert_array_equal(pattern.cells, trimmed)
                self.assertEqual(int(np.count_nonzero(board)), int(np.count_nonzero(expected)))
                if states == 2:
                    config_file.validate_document(
                        {"patterns": [{"name": name, "automaton": "life", "rle": out["rle"][name]}]}
                    )
        self.assertEqual(int(np.count_nonzero(parse_rle(out["rle"]["empty"]).cells)), 0)
        frame = {"width": 64, "height": 64, "rows": out["frame"]}
        np.testing.assert_array_equal(
            frame_codec.decode_frame(frame, 64, 64, 4),
            np.array(out["boards"]["multi"], dtype=np.uint8).reshape(64, 64),
        )
        self.assertEqual(frame_codec.encode_frame(frame_codec.decode_frame(frame, 64, 64, 4))["rows"], out["frame"])
        for name, ok in out["names"].items():
            with self.subTest(name=name):
                try:
                    config_file.check_name(name)
                    accepted = True
                except ValueError:
                    accepted = False
                self.assertEqual(accepted, ok)

class CellularAutomataStartTests(unittest.TestCase):
    def test_page_disabled_starts_match_the_program_check(self) -> None:
        # M7 review: disabledStarts is a copy of rule_notation.check_start (D-037).
        from matrix_controller.definitions import application_parameters
        from my_programs.cellular_automata.rule_notation import AUTOMATA, check_start

        node = _node()
        if node is None:
            self.skipTest("Node 22 or newer is not installed")
        module = (STATIC / "js" / "programs" / "cellular_automata.js").as_uri()
        script = (
            "const m = await import(process.argv[1]);"
            "process.stdout.write(JSON.stringify(Object.fromEntries("
            "JSON.parse(process.argv[2]).map(a => [a, m.disabledStarts(a)]))));"
        )
        result = subprocess.run(
            [node, "--input-type=module", "-e", script, module, json.dumps(AUTOMATA)],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        disabled = json.loads(result.stdout)
        starts = next(p.choices for p in application_parameters("cellular_automata") if p.name == "start")
        for automaton in AUTOMATA:
            for start in starts:
                with self.subTest(automaton=automaton, start=start):
                    try:
                        check_start(automaton, start)
                        refused = False
                    except ValueError:
                        refused = True
                    self.assertEqual(start in disabled[automaton], refused)


if __name__ == "__main__":
    if "--write-fixture" in sys.argv:
        write_fixture()
        print(f"wrote {FIXTURE.relative_to(ROOT)}")
    else:
        unittest.main()
