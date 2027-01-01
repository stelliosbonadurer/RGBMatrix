"""The music-automata layer type (ADR-0025): the board's two rules and its factions, the note
hits, the settings, and the layer through the production table on a real AudioProcessor.

Other test modules take the stand-in for sounddevice and the runtime below from here.
"""

from __future__ import annotations

from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("music automata tests require NumPy") from exc


ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

_sounddevice = ModuleType("sounddevice")
_sounddevice.query_devices = lambda *_args, **_kwargs: {
    "name": "test input",
    "default_samplerate": 44_100,
}
_sounddevice.InputStream = object
_prior_sounddevice = sys.modules.get("sounddevice")
sys.modules["sounddevice"] = _sounddevice
try:
    from config import Settings  # noqa: E402
    from core.analyzer_registry import AnalyzerRegistry, STANDARD_ANALYZER_TYPE  # noqa: E402
    from core.audio import AudioProcessor  # noqa: E402
    from core.layer_plan import (  # noqa: E402
        LayerSettingsError,
        compile_layer_plan,
        current_bars_runtime_definition,
        current_bars_settings_from_runtime,
    )
    from core.layer_types import (  # noqa: E402
        PRODUCTION_LAYER_TYPES,
        production_runtime_capabilities,
    )
    from core.beat_steps import LOST, RUSH_PART, BeatSteps  # noqa: E402
    from core.beat_tracker import SURE, Beat, BeatClock  # noqa: E402
    from core.burst_bank import BurstBank, DrumHits  # noqa: E402
    from core.faction_board import ALIVE, BRAIN, DYING, LIFE, OFF, FactionBoard  # noqa: E402
    from core.music_automata import (  # noqa: E402
        MUSIC_AUTOMATA_LAYER_TYPE,
        SHADES,
        MusicAutomataPresentation,
        default_music_automata_settings,
        even_notes,
        even_ranges,
        music_automata_settings_descriptor,
        normalize_music_automata_settings,
    )
    from core.level_hits import NEAR_LOUDEST_DB, NOTE_STRONG_DB, LevelHits  # noqa: E402
    from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
    from core.runtime_graph import compile_runtime_graph  # noqa: E402
    from core.shared_colors import default_shared_colors  # noqa: E402
    from structural_control import (  # noqa: E402
        StructuralValidationError,
        structure_document_to_definition,
    )
    from themes import get_theme  # noqa: E402
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice


SIZE = 64
SAMPLE_RATE = 44_100
BLOCK = 512
FPS = 60.0


def automata_layer(layer_id: str = "automata", *, visible: bool = True, **changes) -> dict:
    settings = default_music_automata_settings()
    settings.update(changes)
    return {
        "layer_id": layer_id,
        "layer_type": MUSIC_AUTOMATA_LAYER_TYPE,
        "analyzer_id": "main-audio",
        "visible": visible,
        "settings": settings,
    }


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class RecordingCanvas:
    def __init__(self) -> None:
        self.pixels: dict[tuple[int, int], tuple[int, int, int]] = {}
        self.clears = 0

    def Clear(self) -> None:
        self.clears += 1
        self.pixels.clear()

    def SetPixel(self, x: int, y: int, red: int, green: int, blue: int) -> None:
        self.pixels[(x, y)] = (red, green, blue)

    def SetImage(self, image, left: int, top: int) -> None:
        """A whole picture; only its lit pixels are kept."""
        width, height = image.size
        for y in range(height):
            for x in range(width):
                color = image.getpixel((x, y))
                if any(color):
                    self.pixels[(left + x, top + y)] = color
                else:
                    self.pixels.pop((left + x, top + y), None)


class _Runtime:
    """The default launch with a real AudioProcessor and the production table."""

    def __init__(self) -> None:
        self.settings = Settings()
        self.settings.audio.max_hop_size = BLOCK
        self.settings.audio.resolved_sample_rate = 44_100  # the page lays out bars with it
        self.settings.shadow.enabled = False
        self.settings.peak.enabled = False
        self.definition = current_bars_runtime_definition(
            audio_settings=self.settings.audio,
            frequency_settings=self.settings.frequency,
            sensitivity_settings=self.settings.sensitivity,
            num_bins=SIZE,
            output_backend=DIRECT_OUTPUT_PATH,
            layer_settings=current_bars_settings_from_runtime(self.settings),
        )
        self.bars = {
            "layer_id": "bars",
            "layer_type": "current-bars",
            "analyzer_id": "main-audio",
            "visible": True,
            "settings": dict(self.definition.layers[0].settings),
        }
        self.capabilities = production_runtime_capabilities()
        self.clock = FakeClock()
        graph = compile_runtime_graph(self.definition, self.capabilities)
        self.processor = AudioProcessor(
            audio_settings=self.settings.audio,
            freq_settings=self.settings.frequency,
            sensitivity_settings=self.settings.sensitivity,
            num_bins=SIZE,
        )
        self.registry = AnalyzerRegistry(
            graph, {STANDARD_ANALYZER_TYPE: lambda _definition: self.processor}
        )
        self.registry.setup()

    def document(self, layers, backend: str = DIRECT_OUTPUT_PATH, **extra):
        return structure_document_to_definition(
            self.definition,
            {"output_backend": backend, "layers": layers, **extra},
            self.capabilities,
        )

    def commit(self, layers, **extra):
        graph = compile_runtime_graph(self.document(layers, **extra), self.capabilities)
        prepared = self.registry.begin_projection_prepare()
        try:
            plan = compile_layer_plan(
                graph, self.registry, PRODUCTION_LAYER_TYPES,
                settings=self.settings, width=SIZE, height=SIZE, clock=self.clock,
            )
        except BaseException:
            prepared.rollback()
            raise
        prepared.commit()
        return plan

    def feed(self, samples: np.ndarray) -> None:
        with self.processor._sample_lock:
            self.processor.latest_samples = samples.astype(np.float32)
            self.processor.sample_generation += 1
        self.processor._process_latest_samples_once()


_OFFSETS = tuple((dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)


def reference_step(state: np.ndarray, rule: str) -> np.ndarray:
    """The plain rule on a wrapping board, for cells that never run out of time."""
    alive = state == ALIVE
    count = sum(np.roll(alive, off, (0, 1)).astype(int) for off in _OFFSETS)
    if rule == LIFE:
        return np.where((count == 3) | (alive & (count == 2)), ALIVE, OFF)
    return np.where(alive, DYING, np.where((state == OFF) & (count == 2), ALIVE, OFF))


def soup(rule: str, width: int = SIZE, height: int = SIZE, seed: int = 5) -> FactionBoard:
    """A board full of spawns of three factions."""
    board = FactionBoard(width, height, rule, np.random.default_rng(seed))
    for spawn in range(24):
        x, y = board.rng.random(2) * (width, height)
        board.spawn(spawn % 3, x, y, 12, 1000 + spawn)
    return board


class BoardTests(unittest.TestCase):
    def test_both_rules_are_the_plain_ones_on_a_wrapping_board(self) -> None:
        for rule in (LIFE, BRAIN):
            for width, height in ((SIZE, SIZE), (32, 16)):
                with self.subTest(rule=rule, size=(width, height)):
                    board = soup(rule, width, height)
                    for generation in range(60):
                        expected = reference_step(board.state.copy(), rule)
                        board.step()
                        np.testing.assert_array_equal(board.state, expected, str(generation))
                    self.assertTrue(board.state.any())

    def test_a_child_is_one_of_its_living_neighbors(self) -> None:
        for rule in (LIFE, BRAIN):
            with self.subTest(rule=rule):
                board = soup(rule)
                mixed = 0
                for _ in range(20):
                    state, faction, left = board.state.copy(), board.faction.copy(), board.left.copy()
                    board.step()
                    for y, x in zip(*np.nonzero((board.state == ALIVE) & (state != ALIVE))):
                        parents = [
                            (faction[a, b], left[a, b] - 1)
                            for a, b in (((y + dy) % SIZE, (x + dx) % SIZE) for dy, dx in _OFFSETS)
                            if state[a, b] == ALIVE
                        ]
                        self.assertIn((board.faction[y, x], board.left[y, x]), parents)
                        mixed += len({one for one, _left in parents}) > 1
                    stays = (board.state == ALIVE) & (state == ALIVE)
                    np.testing.assert_array_equal(board.faction[stays], faction[stays])
                self.assertGreater(mixed, 10)  # factions did meet

    def test_the_side_with_more_parents_gets_more_children(self) -> None:
        # A row of three, two of them faction 0: two children each time.
        board = FactionBoard(8, 8, LIFE, np.random.default_rng(1))
        children = []
        for _ in range(600):
            board.state.fill(OFF)
            board.state[4, 2:5] = ALIVE
            board.faction[4, 2:5] = (0, 1, 0)
            board.left[4, 2:5] = 9
            board.step()
            children += board.faction[(3, 5), (3, 3)].tolist()
        self.assertAlmostEqual(np.mean(children), 1 / 3, delta=0.05)

    def test_everything_is_gone_when_the_time_of_the_last_spawn_is_up(self) -> None:
        for rule in (LIFE, BRAIN):
            with self.subTest(rule=rule):
                board = FactionBoard(SIZE, SIZE, rule, np.random.default_rng(2))
                for place in range(0, SIZE, 8):
                    board.spawn(0, place, place, 14, 40)
                for _ in range(20):
                    board.step()
                self.assertTrue(board.state.any())
                for _ in range(20):
                    board.step()
                self.assertFalse(board.state.any())

    def test_a_still_shape_runs_out_of_time_too(self) -> None:
        board = FactionBoard(16, 16, LIFE)
        board.state[4:6, 4:6] = ALIVE
        board.left[4:6, 4:6] = 3
        for left in (4, 4, 0):
            board.step()
            self.assertEqual(np.count_nonzero(board.state), left)

    def test_forever_no_cell_runs_out_and_a_child_starts_anew(self) -> None:
        for rule in (LIFE, BRAIN):
            with self.subTest(rule=rule):
                board = FactionBoard(SIZE, SIZE, rule, np.random.default_rng(2), forever=8)
                for place in range(0, SIZE, 8):
                    board.spawn(0, place, place, 14, 10)
                for _ in range(40):
                    expected, off = reference_step(board.state.copy(), rule), board.state == OFF
                    board.step()
                    np.testing.assert_array_equal(board.state, expected)
                    self.assertTrue((board.left[(board.state == ALIVE) & off] == 7).all())
                self.assertTrue(board.state.any())
                if rule == LIFE:  # the other one's cells are all new
                    self.assertEqual(board.left[board.state > 0].min(), 1)

    def test_rescaling_keeps_the_part_of_its_time_that_a_cell_has_left(self) -> None:
        board = FactionBoard(8, 8, LIFE, np.random.default_rng(3))
        board.left[0, :5] = (0, 1, 2, 30, 60)
        board.rescale(60, 20)
        self.assertEqual(board.left[0, :5].tolist(), [0, 1, 1, 10, 20])
        board.rescale(20, 60_000)
        self.assertEqual(board.left[0, 4], 60_000)

    def test_a_spawn_takes_a_round_place_and_wraps(self) -> None:
        board = FactionBoard(SIZE, SIZE, LIFE, np.random.default_rng(0))
        board.state.fill(ALIVE)
        board.faction.fill(4)
        board.spawn(2, 0, 0, 10, 50)
        mine = board.faction == 2
        self.assertTrue(mine[0, 0] and mine[SIZE - 5, 0] and mine[0, 5] and not mine[4, 4])
        self.assertTrue(0.2 < board.state[mine].mean() < 0.8)  # not what was there
        self.assertTrue((board.left[mine] == 50).all())


def heard(hits: LevelHits, levels: list[float], seconds: float) -> list[tuple[int, float]]:
    return [hit for _ in range(round(seconds * FPS)) for hit in hits.hear(levels, 1 / FPS)]


def level(**notes: float) -> list[float]:
    """Twelve amplitudes from decibels: ``level(C=-20, E=-26)``."""
    from core.notes import NOTE_NAMES
    return [10.0 ** (notes[name] / 20.0) if name in notes else 0.0 for name in NOTE_NAMES]


class FallingBoardTests(unittest.TestCase):
    """A board with gravity: open at the top and the bottom."""

    def soup(self, rule: str) -> FactionBoard:
        board = FactionBoard(SIZE, SIZE, rule, np.random.default_rng(5), falling=True)
        for spawn in range(40):
            x, y = board.rng.random(2) * SIZE
            board.spawn(spawn % 3, x, y, 12, 1000)
        return board

    def test_all_move_down_together_and_the_lowest_are_gone(self) -> None:
        board = self.soup(LIFE)
        before = [cells.copy() for cells in (board.state, board.faction, board.left)]
        self.assertTrue(before[0][-3:].any())
        board.fall(3)
        for old, new in zip(before, (board.state, board.faction, board.left)):
            np.testing.assert_array_equal(new[3:], old[:-3])
            self.assertFalse(new[:3].any())
        board.fall(SIZE + 5)
        self.assertFalse(board.state.any())

    def test_nothing_reaches_across_the_top_and_the_bottom(self) -> None:
        for rule in (LIFE, BRAIN):
            with self.subTest(rule=rule):
                board = self.soup(rule)
                board.state[[0, -1]] = board.rng.integers(0, 2, (2, SIZE))
                board.left[[0, -1]] = 1000
                for _ in range(20):
                    # The plain rule on a higher board, whose own edges meet in empty rows.
                    higher = np.pad(board.state, ((2, 2), (0, 0)))
                    expected = reference_step(higher, rule)[2:-2]
                    board.step()
                    np.testing.assert_array_equal(board.state, expected)

    def test_a_parent_is_never_across_the_edge(self) -> None:
        for seed in range(20):
            board = FactionBoard(SIZE, SIZE, LIFE, np.random.default_rng(seed), falling=True)
            # Three of faction 1 around (0, 5), and two of faction 2 just across the edge.
            board.state[[0, 1, 1], [4, 4, 5]] = board.state[-1, 5:7] = ALIVE
            board.faction[:2], board.faction[-1] = 1, 2
            board.left[[0, 1, -1]] = 9
            board.step()
            self.assertEqual((board.state[0, 5], board.faction[0, 5]), (ALIVE, 1))

    def test_a_patch_at_an_edge_is_cut_off_there(self) -> None:
        for y, rows in ((0, slice(8, None)), (SIZE - 1, slice(0, SIZE - 8))):
            board = FactionBoard(SIZE, SIZE, LIFE, np.random.default_rng(1), falling=True)
            board.spawn(0, 20, y, 12, 100)
            self.assertTrue(board.state.any())
            self.assertFalse(board.state[rows].any())


class HitTests(unittest.TestCase):
    def hits(self, jump: float = 6.0) -> LevelHits:
        return LevelHits(12, jump, -65.0, 4096 / SAMPLE_RATE, strong_db=NOTE_STRONG_DB, near_db=NEAR_LOUDEST_DB)

    def test_a_note_hits_once_when_it_starts_and_again_after_it_stopped(self) -> None:
        hits = self.hits()
        self.assertEqual(heard(hits, level(), 1.0), [])
        self.assertEqual([note for note, _ in heard(hits, level(C=-20), 2.0)], [0])
        self.assertEqual(heard(hits, level(), 0.5), [])
        self.assertEqual([note for note, _ in heard(hits, level(C=-20), 2.0)], [0])

    def test_a_note_that_gets_much_louder_hits_and_a_little_louder_does_not(self) -> None:
        hits = self.hits()
        heard(hits, level(C=-30), 5.0)
        self.assertEqual(heard(hits, level(C=-26), 2.0), [])
        heard(hits, level(C=-30), 2.0)
        self.assertEqual([note for note, _ in heard(hits, level(C=-20), 1.0)], [0])

    def test_a_quiet_note_next_to_a_loud_one_is_taken_for_an_overtone(self) -> None:
        hits = self.hits()
        self.assertEqual([note for note, _ in heard(hits, level(C=-20, G=-35), 1.0)], [0])

    def test_all_notes_at_once_all_hit(self) -> None:
        self.assertEqual(
            sorted(note for note, _ in heard(self.hits(), [0.1] * 12, 1.0)), list(range(12)))

    def test_a_bigger_jump_is_a_stronger_hit(self) -> None:
        strengths = []
        for before in (-28, -34, -64):
            hits = self.hits()
            heard(hits, level(C=before), 10.0)
            ((_note, strength),) = heard(hits, level(C=-20), 1.0)
            strengths.append(strength)
        self.assertEqual(strengths, sorted(strengths))
        self.assertTrue(0.0 <= strengths[0] < strengths[1] < strengths[2] <= 1.0)

    def test_a_slowly_filling_window_is_one_hit(self) -> None:
        hits, found = self.hits(), []
        for step in range(6):  # 0.1 s up to -20 dB
            found += hits.hear(level(C=-20 + 20 * np.log10((step + 1) / 6)), 1 / FPS)
        found += heard(hits, level(C=-20), 1.0)
        self.assertEqual(len(found), 1)

    def test_odd_levels_read_as_silence(self) -> None:
        nan, inf = float("nan"), float("inf")
        hits = self.hits()
        self.assertEqual(heard(hits, [nan, inf, -inf, -1.0] + [0.0] * 8, 0.5), [])
        self.assertEqual([note for note, _ in heard(hits, level(C=-20), 0.5)], [0])

    def test_what_sounds_after_a_pause_is_no_hit(self) -> None:
        hits = self.hits()
        hits.settle(level(C=-20))
        self.assertEqual(heard(hits, level(C=-20), 1.0), [])


def layer(runtime: _Runtime, seed: int = 0, below: list | None = None, **changes):
    """The plan with one automata layer on top of ``below``, and that layer's state."""
    plan = runtime.commit([*(below or []), automata_layer(**changes)])
    state = plan.layers[-1].presentation_state
    state.board.rng = np.random.default_rng(seed)
    return plan, state


def play(runtime: _Runtime, plan, sound: np.ndarray):
    """A second of sound through the capture; returns the last frame's telemetry bars."""
    size = runtime.settings.audio.callback_size
    for start in range(0, len(sound) - size + 1, size):
        block = sound[start:start + size].astype(np.float32).reshape(-1, 1)
        runtime.processor._audio_callback(block, size, None, None)
        runtime.processor._process_latest_samples_once()
        runtime.clock.now += size / SAMPLE_RATE
        bars = plan.prepare_frame()
    return bars


def sizes(state: MusicAutomataPresentation) -> list[int]:
    return np.bincount(state.board.faction[state.board.state > 0], minlength=6).tolist()


class SettingsTests(unittest.TestCase):
    def check(self, **changes) -> dict:
        return normalize_music_automata_settings(
            {**default_music_automata_settings(), **changes}, DIRECT_OUTPUT_PATH)

    def test_the_defaults_are_valid_and_share_the_notes_evenly(self) -> None:
        defaults = default_music_automata_settings()
        self.assertEqual(self.check(), defaults)
        self.assertEqual(defaults["factions"], 3)
        self.assertEqual(defaults["note_factions"], [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3])
        for count in range(1, 7):
            shares = np.bincount(even_notes(count), minlength=count + 1)[1:]
            self.assertLessEqual(shares.max() - shares.min(), 1, count)
            self.assertEqual(len(shares), count)

    def test_every_field_has_a_group_and_a_faction_theme_shows_with_its_faction(self) -> None:
        descriptor = music_automata_settings_descriptor()
        groups = {group["id"] for group in descriptor["groups"]}
        fields = {field["name"]: field for field in descriptor["fields"]}
        self.assertEqual({field["group"] for field in fields.values()}, groups)
        self.assertNotIn("shown_when", fields["faction_1_theme"])
        self.assertEqual(
            fields["faction_4_theme"]["shown_when"], {"field": "factions", "values": [4, 5, 6]})

    def test_a_bad_value_names_its_field(self) -> None:
        for field, value in (
            ("factions", 0), ("factions", 7), ("factions", 2.5), ("factions", True),
            ("note_factions", [1] * 11), ("note_factions", [1] * 11 + [7]),
            ("note_factions", [1] * 11 + [True]), ("note_factions", [1] * 11 + [1.0]),
            ("note_factions", "1"), ("faction_6_theme", "no such theme"), ("rule", "seeds"),
            ("speed", 0.0), ("life_seconds", 61), ("life_seconds", -1), ("cell_size", 2), ("note_window", "1024"),
            ("jump_db", float("nan")), ("based_on", "beat"), ("spawning", "never"),
            ("burst_on_drums", 1), ("burst_from", 1.5), ("fill_seconds", 0), ("burst_patches", 0), ("hit_patches", 9), ("range_window", "256"),
            ("faction_ranges", even_ranges(3)[:5]), ("faction_ranges", [[50, 250]] * 6),
            ("faction_ranges", [{"low": 250, "high": 250}] * 6),
            ("faction_ranges", [{"low": 19, "high": 250}] * 6),
            ("faction_ranges", [{"low": 50, "high": True}] * 6), ("sound_part", "voice"), ("noise_floor_dbfs", 0),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    self.check(**{field: value})
                self.assertEqual(caught.exception.field, field)

    def test_missing_or_unknown_fields_are_refused(self) -> None:
        settings = default_music_automata_settings()
        settings.pop("rule")
        with self.assertRaisesRegex(LayerSettingsError, "missing"):
            normalize_music_automata_settings(settings, DIRECT_OUTPUT_PATH)
        with self.assertRaisesRegex(LayerSettingsError, "unknown"):
            self.check(bass_color="red")


class RangeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def test_even_ranges_are_side_by_side(self) -> None:
        for count in range(1, 7):
            ranges = even_ranges(count)
            self.assertEqual(len(ranges), 6)
            for one, other in zip(ranges, ranges[1:count]):
                self.assertEqual(one["high"], other["low"])
        self.assertEqual(
            [(item["low"], item["high"]) for item in even_ranges(3)[:3]],
            [(50, 250), (250, 2000), (2000, 10_000)])

    def reading(self, sound, **changes) -> list[float]:
        """What the layer's own reading holds after a second of ``sound``."""
        plan, state = layer(self.runtime, based_on="ranges", noise_floor_dbfs=-100.0, **changes)
        seen = []
        state.hits = SimpleNamespace(
            settle=seen.append, hear=lambda levels, _elapsed: seen.append(levels) or [])
        play(self.runtime, plan, sound)
        return seen[-1]

    def test_a_reading_is_the_band_energy_of_each_range(self) -> None:
        time = np.arange(SAMPLE_RATE) / SAMPLE_RATE
        tone = lambda hertz, level: level * np.sin(2 * np.pi * hertz * time)  # noqa: E731
        ranges = [{"low": low, "high": high} for low, high in (
            (60.0, 200.0), (100.0, 1000.0), (3000.0, 9000.0), (300.0, 2000.0), (50.0, 60.0), (20.0, 20_000.0))]
        levels = self.reading(
            tone(120, 0.1) + tone(500, 0.2) + tone(800, 0.1), factions=6, faction_ranges=ranges)
        both = lambda *parts: np.sqrt(np.sum(np.square(parts)))  # noqa: E731
        np.testing.assert_allclose(
            levels, [0.1, both(0.1, 0.2, 0.1), 0.0, both(0.2, 0.1), 0.0, both(0.1, 0.2, 0.1)], atol=0.004)

    def test_each_range_feeds_its_own_faction_also_a_part_of_the_sound(self) -> None:
        time = np.arange(SAMPLE_RATE) / SAMPLE_RATE
        for part in ("everything", "held"):
            for faction, hertz in enumerate((100.0, 700.0, 5000.0)):
                with self.subTest(part=part, hertz=hertz):
                    self.setUp()
                    plan, state = layer(
                        self.runtime, below=[self.runtime.bars], based_on="ranges", sound_part=part,
                        life_seconds=0.0)
                    # A soft start: a sudden one is a click, which every range hears.
                    loudness = 0.3 * np.sin(np.pi / 2 * np.clip((time - 0.5) / 0.3, 0.0, 1.0)) ** 2
                    play(self.runtime, plan, loudness * np.sin(2 * np.pi * hertz * time))
                    self.assertGreater(sizes(state)[faction], 0)
                    self.assertEqual(sum(sizes(state)), sizes(state)[faction])

    def test_a_quiet_range_counts_next_to_a_loud_one(self) -> None:
        plan, state = layer(self.runtime, based_on="ranges")
        loud, quiet = 10 ** (-10 / 20), 10 ** (-45 / 20)
        for levels in [[loud, 0.0, 0.0]] * 60 + [[loud, 0.0, quiet]] * 3:
            self.runtime.clock.now += 1 / FPS
            plan.layers[-1].prepare(np.array(levels))
        self.assertGreater(sizes(state)[2], 0)

    def test_ranges_stand_side_by_side(self) -> None:
        _plan, state = layer(self.runtime, based_on="ranges", factions=4)
        for faction in range(4):
            state.board.state.fill(0)
            state.spawn(faction, 0.0)
            _down, across = np.nonzero(state.board.state)
            self.assertEqual(int(across.mean() // 16), faction)

    def test_another_source_takes_what_sounds_as_usual(self) -> None:
        plan, state = layer(self.runtime)
        for loudness in [0.0] * 10 + [0.1] * 10:
            self.runtime.clock.now += 1 / FPS
            plan.layers[-1].prepare(np.full(12, loudness))
        other, new = layer(self.runtime, based_on="ranges")
        other.adopt_state_from(plan)
        before = sizes(new)
        self.assertGreater(sum(before), 0)  # the cells stay
        spawned = []
        new.spawn = lambda *hit: spawned.append(hit)
        for _ in range(30):
            self.runtime.clock.now += 1 / FPS
            other.layers[-1].prepare(np.full(3, 0.1))
        self.assertEqual(spawned, [])


def amplitude(db: float) -> float:
    return 10.0 ** (db / 20.0)


class BankTests(unittest.TestCase):
    def hear(self, bank: BurstBank, levels: list[float], seconds: float) -> None:
        for _ in range(round(seconds * FPS)):
            bank.hear([amplitude(level) for level in levels], 1 / FPS)

    def test_the_loudest_sound_fills_it_in_its_time_whatever_the_volume(self) -> None:
        for db in (-10.0, -40.0):
            bank = BurstBank(1, 3.0, -65.0)
            self.hear(bank, [db], 5.0)
            bank.take(0)
            self.hear(bank, [db], 1.5)
            self.assertAlmostEqual(bank.full[0], 0.5, delta=0.02)

    def test_quiet_sound_and_silence_empty_it(self) -> None:
        for db in (-25.0, -300.0):
            bank = BurstBank(1, 3.0, -65.0)
            self.hear(bank, [-10.0], 5.0)
            self.assertEqual(bank.full[0], 1.0)
            self.hear(bank, [db], 12.0)
            self.assertEqual(bank.full[0], 0.0)

    def test_a_long_quiet_part_stays_quiet(self) -> None:
        bank = BurstBank(1, 3.0, -65.0)
        self.hear(bank, [-10.0], 5.0)
        self.hear(bank, [-25.0], 40.0)
        self.assertEqual(bank.full[0], 0.0)

    def test_silence_alone_never_fills_it(self) -> None:
        bank = BurstBank(1, 0.25, -65.0)
        self.hear(bank, [-300.0], 5.0)
        self.assertEqual(bank.full[0], 0.0)

    def test_each_is_measured_against_itself(self) -> None:
        bank = BurstBank(2, 3.0, -65.0)
        self.hear(bank, [-10.0, -40.0], 2.0)
        self.assertGreater(bank.full[0], 0.3)
        self.assertAlmostEqual(*bank.full, delta=0.1)

    def test_odd_levels_read_as_silence(self) -> None:
        bank = BurstBank(3, 3.0, -65.0)
        for level in (float("nan"), float("inf"), -1.0):
            bank.hear([level] * 3, 1 / FPS)
        self.assertEqual(bank.full, [0.0] * 3)


class BurstTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def bursting(self, drum: bool = False, **changes):
        """A layer that saves up, with a drum that is hit when its ``hit`` says so."""
        plan, state = layer(self.runtime, **{
            "based_on": "ranges", "spawning": "bursts", "burst_on_drums": False, **changes})
        bursts = []
        state.burst = lambda faction, full: bursts.append((faction, full))
        if drum:
            state.drums = SimpleNamespace(
                hit=False, hear=lambda elapsed: elapsed is not None and state.drums.hit)
        self.runtime.clock.now += 1 / FPS
        plan.layers[-1].prepare(np.zeros(3))
        return plan, state, bursts

    def frames(self, plan, levels: list[float], seconds: float) -> None:
        for _ in range(round(seconds * FPS)):
            self.runtime.clock.now += 1 / FPS
            plan.layers[-1].prepare(np.array([amplitude(level) for level in levels]))

    def test_a_jump_sets_off_its_own_faction_once_it_is_full_enough(self) -> None:
        plan, state, bursts = self.bursting()
        self.frames(plan, [-20, -20, -20], 1.0)
        self.frames(plan, [-10, -20, -20], 0.5)
        self.assertEqual(bursts, [])  # not full enough yet
        self.frames(plan, [-20, -20, -20], 3.0)
        self.assertEqual(bursts, [])  # full, and nothing jumps
        self.frames(plan, [-10, -20, -20], 0.1)
        ((faction, full),) = bursts
        self.assertEqual(faction, 0)
        self.assertGreaterEqual(full, 0.5)
        self.assertLess(state.bank.full[0], 0.1)
        self.assertGreater(state.bank.full[1], 0.5)

    def test_a_drum_sets_off_all_together_as_soon_as_one_is_full_enough(self) -> None:
        plan, state, bursts = self.bursting(drum=True, burst_on_jump=False)
        state.drums.hit = True
        self.frames(plan, [-20, -20, -300], 1.0)
        self.assertEqual(bursts, [])
        state.drums.hit = False
        self.frames(plan, [-20, -20, -20], 1.0)
        state.bank.full[2] = 0.2
        state.drums.hit = True
        self.frames(plan, [-20, -20, -20], 1 / FPS)
        self.assertEqual([faction for faction, _full in bursts], [0, 1, 2])
        self.assertAlmostEqual(bursts[2][1], 0.2, delta=0.02)
        self.assertEqual(state.bank.full, [0.0] * 3)

    def test_loudness_sets_it_off_when_it_is_reached(self) -> None:
        plan, _state, bursts = self.bursting(burst_on_jump=False, burst_loudness=0.9)
        self.frames(plan, [-20, -20, -20], 1.0)
        self.frames(plan, [-24, -24, -24], 4.0)  # 78 %
        self.assertEqual(bursts, [])
        self.frames(plan, [-20, -24, -24], 1.0)
        self.assertEqual([faction for faction, _full in bursts], [0])

    def test_a_burst_has_as_many_patches_as_the_bank_was_full(self) -> None:
        for based_on, members in (("notes", {4, 5, 6, 7}), ("ranges", {1})):
            _plan, state = layer(
                self.runtime, based_on=based_on, spawning="bursts", burst_patches=10)
            spawned = []
            state.spawn = lambda *hit: spawned.append(hit)
            state.burst(1, 0.7)
            self.assertEqual(len(spawned), 7)
            self.assertLessEqual({which for which, _strength in spawned}, members)
            state.burst(1, 0.01)
            self.assertEqual(len(spawned), 8)
        _plan, state = layer(self.runtime, note_factions=[1] * 12, spawning="bursts")
        state.burst(1, 1.0)  # it has no notes
        self.assertEqual(sum(sizes(state)), 0)

    def test_drums_in_the_sound_set_it_off_and_only_then_is_it_heard(self) -> None:
        time = np.arange(3 * SAMPLE_RATE) / SAMPLE_RATE
        rng = np.random.default_rng(0)
        since = time % 0.5
        kick = np.sin(2 * np.pi * 55 * since + 3 * np.exp(-since * 40)) * np.exp(-since * 14)
        snare = rng.standard_normal(len(time)) * np.exp(-since * 25) * 0.4
        sound = 0.5 * np.where(time % 1.0 < 0.5, kick, snare)
        plan, state = layer(
            self.runtime, based_on="ranges", spawning="bursts", burst_on_jump=False, fill_seconds=0.5)
        play(self.runtime, plan, sound)
        self.assertGreater(sum(sizes(state)), 0)
        for changes in ({"burst_on_drums": False}, {"spawning": "hits"}, {"visible": False}):
            below = [self.runtime.bars]
            _plan, state = layer(
                self.runtime, below=below, **{"spawning": "bursts", **changes})
            self.assertIsNone(state.drums)

    def test_the_jump_of_a_drum_can_be_set(self) -> None:
        for jump, hit in ((3.0, True), (9.0, False)):
            _plan, state = layer(
                self.runtime, based_on="ranges", spawning="bursts", drum_jump_db=jump)
            self.assertIsInstance(state.drums, DrumHits)
            sound = [-30.0, -30.0]
            state.drums._view = SimpleNamespace(
                get_fft_magnitudes=lambda: np.array([amplitude(db) for db in sound]),
                release_fft_magnitudes=lambda: None)
            state.drums.hear(None)
            self.assertFalse(any(state.drums.hear(1 / FPS) for _ in range(60)))
            sound[0] = -24.0
            self.assertEqual(any(state.drums.hear(1 / FPS) for _ in range(30)), hit, jump)

    def test_an_edit_keeps_what_is_saved_up(self) -> None:
        plan, state, _bursts = self.bursting()
        self.frames(plan, [-20, -20, -20], 1.0)
        other, new = layer(self.runtime, based_on="ranges", spawning="bursts", burst_patches=3)
        other.adopt_state_from(plan)
        self.assertEqual(new.bank.full, state.bank.full)
        other, new = layer(self.runtime, based_on="ranges", spawning="bursts", factions=2)
        other.adopt_state_from(plan)
        self.assertEqual(new.bank.full, [0.0, 0.0])

    def test_two_readers_of_the_same_thing_do_not_stop_the_program(self) -> None:
        # The layer's own reading is then just what the note themes read.
        plan, _state = layer(
            self.runtime, note_window="8192", noise_floor_dbfs=-80.0, faction_1_theme="notes")
        play(self.runtime, plan, np.zeros(SAMPLE_RATE // 2))
        plan, _state = layer(
            self.runtime, based_on="ranges", spawning="bursts", sound_part="drums", factions=2,
            faction_ranges=[{"low": 40.0, "high": 150.0}, {"low": 800.0, "high": 5000.0}] * 3)
        play(self.runtime, plan, np.zeros(SAMPLE_RATE // 2))


class _Song:
    """A tracker that knows the beat of a song, which began at 0."""

    def __init__(self, seconds: float = 0.5, confidence: float = 1.0) -> None:
        self.seconds, self.confidence, self.song = seconds, confidence, 1
        self.now = self.off = 0.0  # ``off``: how far its place is corrected, in beats
        self.silent = False

    def want(self) -> Beat | None:
        if self.silent:
            return None
        place = self.now / self.seconds + self.off
        return Beat(place, self.seconds, self.confidence, self.now, self.song)


class BeatStepTests(unittest.TestCase):
    def take(self, steps: BeatSteps, song: _Song, until: float) -> list[float]:
        """When the generations come, up to a time."""
        came = []
        while song.now < until:
            song.now += 1 / 128
            came += [song.now] * steps.take(song.now)
        return came

    def test_each_beat_has_as_many_and_the_first_comes_with_it(self) -> None:
        for per_beat in (1, 3, 4, 16):
            for rush in (False, True):
                with self.subTest(per_beat=per_beat, rush=rush):
                    song = _Song()
                    steps = BeatSteps(BeatClock(song), per_beat, rush)
                    self.take(steps, song, 0.99)
                    came = self.take(steps, song, 4.99)
                    self.assertEqual(len(came), 8 * per_beat)
                    firsts = np.array(came[::per_beat])
                    np.testing.assert_allclose(firsts, 1.0 + 0.5 * np.arange(8), atol=0.01)
                    lasts = np.array(came[per_beat - 1::per_beat]) - firsts
                    length = 0.5 * (RUSH_PART if rush else 1.0) * (per_beat - 1) / per_beat
                    np.testing.assert_allclose(lasts, length, atol=0.02)
                    self.assertEqual(steps.rate, 2 * per_beat)

    def test_it_follows_from_sure_until_it_is_lost(self) -> None:
        song = _Song(confidence=(SURE + LOST) / 2)
        steps = BeatSteps(BeatClock(song), 4, False)
        self.assertEqual(self.take(steps, song, 2.0), [])
        self.assertFalse(steps.follows)
        song.confidence = SURE
        self.take(steps, song, 3.0)
        song.confidence = (SURE + LOST) / 2
        self.assertEqual(len(self.take(steps, song, 4.0)), 8)
        for lost in ({"confidence": LOST - 0.01}, {"silent": True}):
            song.confidence, song.silent = SURE, False
            self.take(steps, song, song.now + 0.1)
            self.assertTrue(steps.follows)
            vars(song).update(lost)
            self.assertEqual(self.take(steps, song, song.now + 1.0), [])
            self.assertFalse(steps.follows)

    def test_a_corrected_place_never_repeats_generations(self) -> None:
        song = _Song()
        steps = BeatSteps(BeatClock(song), 4, False)
        self.take(steps, song, 2.1)
        song.off = -0.4
        came = self.take(steps, song, 3.1)
        self.assertGreater(came[0], 2.25)  # it waits
        self.assertEqual(len(came), 7)  # the quarters from 4.25 to 5.75

    def test_a_gap_or_another_song_is_not_caught_up(self) -> None:
        song = _Song()
        steps = BeatSteps(BeatClock(song), 16, False)
        self.take(steps, song, 2.0)
        song.now += 3.0
        self.assertEqual(steps.take(song.now), 0)
        song.song, song.off = 2, -0.5
        self.assertEqual(steps.take(song.now), 0)
        self.assertEqual(len(self.take(steps, song, song.now + 1.0)), 32)


class StructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def test_bars_and_automata_mix_in_any_order(self) -> None:
        bars = lambda name: dict(self.runtime.bars, layer_id=name)  # noqa: E731
        for layers in (
            [bars("a"), automata_layer("b")],
            [automata_layer(f"m{i}") if i % 2 else bars(f"b{i}") for i in range(8)],
        ):
            with self.subTest(count=len(layers)):
                definition = self.runtime.document(layers)
                self.assertEqual(
                    [layer.layer_type for layer in definition.layers],
                    [layer["layer_type"] for layer in layers],
                )

    def test_a_bad_setting_names_its_path(self) -> None:
        with self.assertRaises(StructuralValidationError) as caught:
            self.runtime.document([self.runtime.bars, automata_layer(note_factions=[9] * 12)])
        self.assertEqual(caught.exception.path, "structure.layers[1].settings.note_factions")

    def test_only_the_standard_analyzer_and_only_direct(self) -> None:
        with self.assertRaises(StructuralValidationError) as caught:
            self.runtime.document([dict(automata_layer(), analyzer_id="music-signals")])
        self.assertEqual(caught.exception.path, "structure.layers[0].analyzer_id")
        with self.assertRaises(StructuralValidationError):
            self.runtime.document([automata_layer()], backend=PILLOW_BULK_OUTPUT_PATH)


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def frames(self, plan, levels: list[float], seconds: float) -> None:
        """Frames of one plan with what its notes reading would hold."""
        for _ in range(round(seconds * FPS)):
            self.runtime.clock.now += 1 / FPS
            plan.layers[-1].prepare(np.array(levels))

    def test_a_note_feeds_its_own_faction(self) -> None:
        for name, faction in (("D", 0), ("F", 1), ("B", 2)):
            with self.subTest(note=name):
                plan, state = layer(self.runtime)
                self.frames(plan, level(), 0.2)
                self.frames(plan, level(**{name: -20}), 0.05)
                self.assertGreater(sizes(state)[faction], 0)
                self.assertEqual(sum(sizes(state)), sizes(state)[faction])

    def test_a_hit_gives_as_many_patches_as_set_in_its_factions_places(self) -> None:
        for patches in (1, 6):
            plan, state = layer(self.runtime, hit_patches=patches)
            spawned = []
            state.spawn = lambda *hit: spawned.append(hit)
            self.frames(plan, level(), 0.2)
            self.frames(plan, level(F=-20), 0.1)
            self.assertEqual(len(spawned), patches)
            self.assertEqual(spawned[0][0], 5)
            self.assertLessEqual({which for which, _strength in spawned}, {4, 5, 6, 7})
            self.assertEqual(len({strength for _which, strength in spawned}), 1)

    def test_a_note_of_nobody_or_of_a_faction_too_many_does_nothing(self) -> None:
        plan, state = layer(
            self.runtime, factions=2, note_factions=[0, 0, 5, 3] + [1] * 8, hit_patches=4)
        self.frames(plan, level(), 0.2)
        self.frames(plan, level(C=-20, D=-20, **{"D#": -20}), 0.5)
        self.assertEqual(sum(sizes(state)), 0)
        self.frames(plan, level(E=-20), 0.5)
        self.assertGreater(sizes(state)[0], 0)

    def test_each_note_has_its_place(self) -> None:
        plan, state = layer(self.runtime)
        for note, (column, row) in ((0, (0, 0)), (3, (3, 0)), (11, (3, 2))):
            with self.subTest(note=note):
                state.board.state.fill(0)
                state.spawn(note, 0.0)
                down, across = np.nonzero(state.board.state)
                self.assertEqual((int(across.mean() // 16), int(down.mean() // (SIZE / 3))), (column, row))

    def test_the_panel_is_dark_when_the_cells_time_is_up(self) -> None:
        for rule in (LIFE, BRAIN):
            with self.subTest(rule=rule):
                plan, state = layer(self.runtime, rule=rule, life_seconds=2.0)
                self.frames(plan, level(), 0.2)
                self.frames(plan, [0.1] * 12, 0.1)
                self.assertGreater(sum(sizes(state)), 0)
                self.frames(plan, level(), 2.2)
                self.assertEqual(sum(sizes(state)), 0)

    def test_at_0_seconds_a_still_shape_stays_and_an_edit_gives_it_an_end(self) -> None:
        plan, state = layer(self.runtime, life_seconds=0.0)
        self.frames(plan, level(), 0.1)
        state.board.state[4:6, 4:6], state.board.left[4:6, 4:6] = ALIVE, state._generations
        self.frames(plan, level(), 30.0)
        self.assertEqual(sum(sizes(state)), 4)
        self.assertTrue(state.picture()[4:6, 4:6].any())
        other, new = layer(self.runtime, life_seconds=2.0)
        other.adopt_state_from(plan)
        self.assertEqual(sum(sizes(new)), 4)
        self.frames(other, level(), 2.2)
        self.assertEqual(sum(sizes(new)), 0)

    def test_gravity_is_in_pixels_and_keeps_the_shape(self) -> None:
        for size in ("1", "2", "4"):
            with self.subTest(cell=size):
                plan, state = layer(self.runtime, gravity=16.0, cell_size=size, life_seconds=0.0)
                self.frames(plan, level(), 0.1)
                state._fallen = 1e-6  # not just short of a row at the end
                state.board.state[1:3, 4:6] = ALIVE
                state.board.left[1:3, 4:6] = state._generations
                self.frames(plan, level(), 2.0)
                down, across = np.nonzero(state.board.state)
                self.assertEqual((down.min(), down.max()), (1 + 32 // int(size), 2 + 32 // int(size)))
                self.assertEqual((across.min(), across.max(), len(down)), (4, 5, 4))
                self.frames(plan, level(), 2.5)  # and out, though no cell dies of age
                self.assertEqual(sum(sizes(state)), 0)

    def test_an_edit_can_turn_gravity_on_and_keeps_the_cells(self) -> None:
        plan, state = layer(self.runtime, life_seconds=0.0)
        self.frames(plan, level(), 0.1)
        state.board.state[10:12, 4:6], state.board.left[10:12, 4:6] = ALIVE, state._generations
        other, new = layer(self.runtime, life_seconds=0.0, gravity=20.0)
        other.adopt_state_from(plan)
        self.frames(other, level(), 0.99)
        self.assertEqual(sum(sizes(new)), 4)
        self.assertAlmostEqual(int(np.nonzero(new.board.state)[0].min()), 30, delta=1)

    def test_along_the_top_each_has_a_column_of_its_own(self) -> None:
        for changes, count in (({}, 12), ({"based_on": "ranges"}, 3)):
            _plan, state = layer(self.runtime, place="top", gravity=10.0, **changes)
            for which in range(count):
                state.board.state.fill(0)
                state.spawn(which, 1.0)
                down, across = np.nonzero(state.board.state)
                self.assertLessEqual(down.max(), 14)
                off = (across - (which + 0.5) * SIZE / count + SIZE / 2) % SIZE - SIZE / 2
                self.assertLess(abs(off.mean()), 0.3 * SIZE / count + 2)

    def on_beat(self, song: _Song, **changes):
        plan, state = layer(self.runtime, **{"pace": "beat", "beat_generations": 2, **changes})
        state.beats.clock.tracker = song
        steps = []
        state.board.step = lambda: steps.append(self.runtime.clock.now)
        return plan, state, steps

    def beats(self, plan, song: _Song, seconds: float) -> None:
        for _ in range(round(seconds * FPS)):
            song.now = self.runtime.clock.now + 1 / FPS
            self.frames(plan, level(), 1 / FPS)

    def test_with_the_beat_it_steps_on_it_and_at_the_set_speed_without_one(self) -> None:
        song = _Song(confidence=0.0)
        plan, state, steps = self.on_beat(song)
        self.beats(plan, song, 2.0)
        self.assertAlmostEqual(len(steps), 24, delta=1)
        self.assertEqual(state._generations, 12 * 6)
        song.confidence = 1.0
        self.beats(plan, song, 1.0)
        state.spawn(0, 1.0)
        steps.clear()
        self.beats(plan, song, 3.0)
        self.assertAlmostEqual(len(steps), 12, delta=1)
        apart = np.array(steps) % 0.25
        self.assertLess(np.minimum(apart, 0.25 - apart).max(), 0.02)
        self.assertEqual(state._generations, 4 * 6)  # as many seconds as before
        self.assertEqual(state.board.left.max(), 4 * 6)
        song.silent = True
        steps.clear()
        self.beats(plan, song, 2.0)
        self.assertAlmostEqual(len(steps), 24, delta=1)
        self.assertEqual(state.board.left.max(), 12 * 6)

    def test_a_tempo_that_wavers_does_not_change_the_cells_time(self) -> None:
        song = _Song()
        plan, state, _steps = self.on_beat(song)
        self.beats(plan, song, 1.0)
        self.assertEqual(state._generations, 24)
        for _ in range(10):
            song.seconds = 0.25
            self.beats(plan, song, 0.1)
            song.seconds = 0.5
            self.beats(plan, song, 0.1)
            self.assertEqual(state._generations, 24)
        song.seconds = 0.25
        self.beats(plan, song, 1.0)
        self.assertEqual(state._generations, 48)

    def test_an_edit_goes_on_with_the_beat(self) -> None:
        song = _Song()
        plan, _state, _steps = self.on_beat(song)
        self.beats(plan, song, 2.0)
        other, new = layer(self.runtime, pace="rush", beat_generations=4)
        new.beats.clock.tracker = song
        other.adopt_state_from(plan)
        self.assertTrue(new.beats.follows)
        self.assertEqual(new._generations, 8 * 6)

    def test_the_beat_is_only_followed_by_a_visible_layer_that_wants_it(self) -> None:
        for changes, follows in (({}, False), ({"pace": "beat"}, True), ({"pace": "rush"}, True),
                                 ({"pace": "beat", "visible": False}, False)):
            _plan, state = layer(self.runtime, below=[self.runtime.bars], **changes)
            self.assertEqual(state.beats is not None, follows, changes)
        self.runtime.processor.beats = None  # a capture that it doesn't suit
        plan, state = layer(self.runtime, pace="beat")
        self.assertIsNone(state.beats)
        self.frames(plan, level(), 0.5)

    def test_a_beat_in_the_sound_reaches_the_board(self) -> None:
        from tests.test_fft_beat import drums
        self.runtime.processor.beats.clock = self.runtime.clock
        plan, state = layer(self.runtime, pace="beat", beat_generations=1)
        play(self.runtime, plan, drums(120, 9))
        self.assertTrue(state.beats.follows)
        steps, step = [], state.board.step
        state.board.step = lambda: (steps.append(self.runtime.clock.now), step())
        play(self.runtime, plan, drums(120, 4))  # the 18 beats before end where these begin
        self.assertAlmostEqual(len(steps), 8, delta=1)
        apart = (np.array(steps) - 9.0) % 0.5
        self.assertLess(np.minimum(apart, 0.5 - apart).max(), 0.08)

    def test_a_long_gap_is_short_and_what_then_sounds_is_no_hit(self) -> None:
        plan, state = layer(self.runtime, speed=8.0)
        self.frames(plan, level(), 0.2)
        steps = []
        step = state.board.step
        state.board.step = lambda: (steps.append(1), step())
        self.runtime.clock.now += 100.0
        self.frames(plan, level(C=-20), 1 / FPS)
        self.assertLessEqual(len(steps), 3)
        self.assertEqual(sum(sizes(state)), 0)

    def test_sound_through_the_analysis_reaches_the_right_faction(self) -> None:
        time = np.arange(SAMPLE_RATE) / SAMPLE_RATE
        sound = np.where(time < 0.5, 0.0, 0.3 * np.sin(2 * np.pi * 440.0 * time))  # A, of faction 3
        for part in ("everything", "held"):
            with self.subTest(part=part):
                self.setUp()
                plan, state = layer(self.runtime, below=[self.runtime.bars], sound_part=part)
                self.assertEqual(play(self.runtime, plan, sound).shape, (SIZE,))  # telemetry reads the bars
                self.assertGreater(sizes(state)[2], 0)
                self.assertEqual(sizes(state)[:2], [0, 0])

    def test_cells_are_drawn_in_their_factions_theme_and_darken(self) -> None:
        plan, state = layer(self.runtime, faction_1_theme="warm", faction_2_theme="ocean")
        self.frames(plan, level(), 2 / FPS)
        board, generations = state.board, state._generations
        board.state[1, 1:6] = (ALIVE, ALIVE, ALIVE, ALIVE, DYING)
        board.faction[1, 1:6] = (0, 0, 0, 1, 0)
        board.left[1, 1:6] = (generations, generations // 2, 1, generations // 2, generations // 2)
        state._changed = True
        canvas = RecordingCanvas()
        plan.draw_frame(canvas)
        self.assertEqual(set(canvas.pixels), {(x, 1) for x in range(1, 6)})
        flash, middle, old, other, dying = (canvas.pixels[(x, 1)] for x in range(1, 6))
        self.assertEqual(flash, get_theme("warm").get_color(1.0, 0.5))
        self.assertTrue(sum(flash) > sum(middle) > sum(old) > 0)
        self.assertGreater(middle[0], middle[2])  # warm is red, ocean blue
        self.assertGreater(other[2], other[0])
        self.assertTrue(0 < sum(dying) < 0.4 * sum(middle))

    def test_over_other_layers_only_the_lit_cells_are_drawn(self) -> None:
        pictures = []
        for below in (None, [self.runtime.bars]):
            plan, state = layer(self.runtime, below=below, cell_size="2")
            self.frames(plan, level(), 2 / FPS)
            state.spawn(5, 1.0)
            canvas = RecordingCanvas()
            plan.layers[-1].draw(canvas)
            pictures.append(canvas.pixels)
            self.assertEqual(len(canvas.pixels), 4 * np.count_nonzero(state.board.state))
        self.assertEqual(*pictures)
        self.assertTrue(state.painter.pixels)  # one by one over the bars

    def test_the_mood_colors_reach_the_cells(self) -> None:
        plan = self.runtime.commit(
            [automata_layer()], colors={**default_shared_colors(), "source": "theme", "theme": "warm"})
        state = plan.layers[0].presentation_state
        self.frames(plan, level(), 2 / FPS)
        red, _green, blue = state._colors[0, SHADES // 2]
        self.assertGreater(red, blue)
        self.assertFalse(np.array_equal(state._colors[0], state._colors[1]))  # Colors 1 and 2
        self.assertIsNotNone(state.feed.shared_colors)

    def test_an_edit_keeps_the_cells_that_still_have_a_faction(self) -> None:
        plan, state = layer(self.runtime, rule=BRAIN)
        self.frames(plan, level(), 0.1)
        for note in range(12):
            state.spawn(note, 1.0)
        usual = state.hits.usual = [-20.0] * 12
        for changes, factions, states in (
            ({"factions": 2, "life_seconds": 1.0}, 2, {ALIVE, DYING}), ({"rule": LIFE}, 3, {ALIVE}),
        ):
            with self.subTest(**changes):
                other, new = layer(self.runtime, **{"rule": BRAIN, **changes})
                other.adopt_state_from(plan)
                expected = (state.board.faction < factions) & np.isin(state.board.state, tuple(states))
                np.testing.assert_array_equal(new.board.state > 0, expected)
                self.assertLessEqual(new.board.left.max(), new._generations)
                self.assertEqual(new.hits.usual, usual)
        other, new = layer(self.runtime, cell_size="4")
        other.adopt_state_from(plan)
        self.assertEqual(sum(sizes(new)), 0)

    def test_a_hidden_layer_rests(self) -> None:
        plan, state = layer(self.runtime, below=[self.runtime.bars], visible=False)
        for _ in range(3):
            self.runtime.clock.now += 0.1
            self.runtime.feed(np.zeros(BLOCK))
            plan.prepare_frame()
        self.assertIsNone(state._last)


if __name__ == "__main__":
    unittest.main()
