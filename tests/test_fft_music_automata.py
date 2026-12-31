"""The music-automata layer type (music-automata M3, D-008, D-017, D-019).

Settings and structure validation through the production table, the colony step
(the prototype's rule, allocation-free), routes from the signals vector, drawing,
state across ``structure.set``, and the synthetic-track criteria through the M2
worker path.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tracemalloc
from types import ModuleType
import unittest
from unittest import mock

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
    from core.music_automata import (  # noqa: E402
        COLONY_NAMES,
        COLORS,
        MAX_BURSTS_PER_FRAME,
        MAX_STEPS_PER_FRAME,
        MUSIC_AUTOMATA_LAYER_TYPE,
        Colony,
        MusicAutomataPresentation,
        default_music_automata_settings,
        music_automata_settings_descriptor,
        normalize_music_automata_settings,
    )
    from core.music_signals import SIGNAL_COUNT, SIGNAL_LAYOUT  # noqa: E402
    from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
    from core.runtime_graph import compile_runtime_graph  # noqa: E402
    from structural_control import (  # noqa: E402
        StructuralValidationError,
        structure_document_to_definition,
    )
    from tests.fft_music_track import synth  # noqa: E402
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice


SIZE = 64
SAMPLE_RATE = 44_100
BLOCK = 512
FPS = 30.0


def automata_layer(layer_id: str = "automata", *, visible: bool = True, **changes) -> dict:
    settings = default_music_automata_settings()
    settings.update(changes)
    return {
        "layer_id": layer_id,
        "layer_type": MUSIC_AUTOMATA_LAYER_TYPE,
        "analyzer_id": "music-signals",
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


def vector(**values) -> np.ndarray:
    """A signals vector: ``bass_level=0.5``, ``bass_onset=(count, strength_sum)``."""
    result = np.zeros(SIGNAL_COUNT, dtype=np.float64)
    for key, value in values.items():
        name = key.replace("_", ".")
        indices = SIGNAL_LAYOUT[name]
        for index, item in zip(indices, np.atleast_1d(value)):
            result[index] = item
    return result


def presentation(seed: int = 0, clock: FakeClock | None = None, **changes) -> MusicAutomataPresentation:
    settings = normalize_music_automata_settings(
        {**default_music_automata_settings(), **changes}, DIRECT_OUTPUT_PATH
    )
    return MusicAutomataPresentation(
        settings, width=SIZE, height=SIZE, clock=clock or FakeClock(), seed=seed
    )


_OFFSETS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))


def reference_step(state: np.ndarray, life: np.ndarray):
    """The prototype's colonies.py step, verbatim in effect."""
    firing = state == 1
    f8 = firing.astype(np.uint8)
    fl = np.where(firing, life, 0).astype(np.int16)
    count = np.zeros_like(f8)
    parent = np.zeros_like(fl)
    for off in _OFFSETS:
        count += np.roll(f8, off, (0, 1))
        np.maximum(parent, np.roll(fl, off, (0, 1)), out=parent)
    parent -= 1
    birth = (state == 0) & (count == 2) & (parent > 0)
    life = np.where(birth, parent, np.where(state > 0, life, 0)).astype(np.int16)
    state = np.where(birth, 1, np.where(firing, 2, 0)).astype(np.uint8)
    return state, life


class SettingsTests(unittest.TestCase):
    def test_descriptor_has_three_groups_of_seven_fields(self) -> None:
        descriptor = music_automata_settings_descriptor()
        self.assertEqual([group["id"] for group in descriptor["groups"]], list(COLONY_NAMES))
        self.assertEqual(len(descriptor["fields"]), 21)
        for colony in COLONY_NAMES:
            fields = [field for field in descriptor["fields"] if field["group"] == colony]
            self.assertEqual(len(fields), 7, colony)
            self.assertEqual(fields[0]["type"], "choice")
            self.assertEqual(fields[0]["choices"], list(COLORS))
        defaults = default_music_automata_settings()
        self.assertEqual(
            (defaults["bass_color"], defaults["mid_color"], defaults["treble_color"]),
            ("orange", "green", "blue"),
        )
        self.assertEqual(
            normalize_music_automata_settings(defaults, DIRECT_OUTPUT_PATH), defaults
        )

    def test_a_bad_value_names_its_field(self) -> None:
        for field, value in (
            ("bass_color", "mauve"),
            ("mid_speed_min", 0.0),
            ("treble_speed_max", 61),
            ("bass_life_min", 2.5),
            ("mid_life_max", 101),
            ("treble_burst_min", True),
            ("bass_burst_max", 0),
        ):
            with self.subTest(field=field):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_music_automata_settings(
                        {**default_music_automata_settings(), field: value},
                        DIRECT_OUTPUT_PATH,
                    )
                self.assertEqual(caught.exception.field, field)

    def test_a_minimum_above_its_maximum_names_the_maximum(self) -> None:
        for kind, low, high in (("speed", 20.0, 10.0), ("life", 30, 20), ("burst", 5, 3)):
            with self.subTest(kind=kind):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_music_automata_settings(
                        {**default_music_automata_settings(),
                         f"mid_{kind}_min": low, f"mid_{kind}_max": high},
                        DIRECT_OUTPUT_PATH,
                    )
                self.assertEqual(caught.exception.field, f"mid_{kind}_max")

    def test_missing_or_unknown_fields_are_refused(self) -> None:
        settings = default_music_automata_settings()
        settings.pop("bass_color")
        with self.assertRaisesRegex(LayerSettingsError, "missing"):
            normalize_music_automata_settings(settings, DIRECT_OUTPUT_PATH)
        with self.assertRaisesRegex(LayerSettingsError, "unknown"):
            normalize_music_automata_settings(
                {**default_music_automata_settings(), "glow": 1}, DIRECT_OUTPUT_PATH
            )


class _Runtime:
    """The default launch with a real AudioProcessor and the production table."""

    def __init__(self) -> None:
        self.settings = Settings()
        self.settings.audio.max_hop_size = BLOCK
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


class StructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def test_bars_and_automata_mix_in_any_order_up_to_eight(self) -> None:
        bars = lambda name: dict(self.runtime.bars, layer_id=name)  # noqa: E731
        for layers in (
            [bars("a"), automata_layer("b")],
            [automata_layer("a"), bars("b"), automata_layer("c")],
            [automata_layer(f"m{i}") if i % 2 else bars(f"b{i}") for i in range(8)],
        ):
            with self.subTest(count=len(layers)):
                definition = self.runtime.document(layers)
                self.assertEqual(
                    [layer.layer_type for layer in definition.layers],
                    [layer["layer_type"] for layer in layers],
                )

    def test_a_bad_setting_names_its_path(self) -> None:
        layers = [self.runtime.bars, automata_layer(mid_speed_min=20.0, mid_speed_max=10.0)]
        with self.assertRaises(StructuralValidationError) as caught:
            self.runtime.document(layers)
        self.assertEqual(caught.exception.path, "structure.layers[1].settings.mid_speed_max")

    def test_only_the_signals_analyzer_and_only_direct(self) -> None:
        with self.assertRaises(StructuralValidationError) as caught:
            self.runtime.document([dict(automata_layer(), analyzer_id="main-audio")])
        self.assertEqual(caught.exception.path, "structure.layers[0].analyzer_id")
        with self.assertRaises(StructuralValidationError):
            self.runtime.document([automata_layer()], backend=PILLOW_BULK_OUTPUT_PATH)

    def test_a_compiled_layer_reads_the_vector_and_draws_over_the_bars(self) -> None:
        plan = self.runtime.commit([self.runtime.bars, automata_layer()])
        self.assertTrue(self.runtime.processor.signals_active)
        layer = plan.layers[1].presentation_state
        self.assertIsInstance(layer, MusicAutomataPresentation)
        tone = 0.5 * np.sin(2 * np.pi * 100 * np.arange(BLOCK) / SAMPLE_RATE)
        for _ in range(3):
            self.runtime.feed(tone)
        self.assertIsNotNone(plan.prepare_frame())
        self.assertIsNotNone(layer.seen[0])
        # Telemetry still reads the bars layer (D-010).
        self.assertEqual(plan.prepare_frame().shape, (SIZE,))
        layer.colonies[0].cluster(1.0)
        canvas = RecordingCanvas()
        plan.draw_frame(canvas)
        self.assertEqual(canvas.clears, 1)
        lit = {(x, y) for y, x in zip(*np.nonzero(layer.colonies[0].state))}
        self.assertTrue(lit)
        for position in lit:
            self.assertEqual(canvas.pixels[position][0], layer.compose()[position[1], position[0], 0])

    def test_a_surviving_layer_keeps_its_boards_and_a_hidden_one_rests(self) -> None:
        plan = self.runtime.commit([automata_layer()])
        tone = 0.5 * np.sin(2 * np.pi * 100 * np.arange(BLOCK) / SAMPLE_RATE)
        self.runtime.feed(tone)
        plan.prepare_frame()
        old = plan.layers[0].presentation_state
        for _ in range(20):
            old.colonies[1].cluster(1.0)
        board = old.colonies[1].state.copy()

        replacement = self.runtime.commit([automata_layer(mid_color="pink")])
        replacement.adopt_state_from(plan)
        new = replacement.layers[0].presentation_state
        self.assertIsNot(new, old)
        self.assertTrue(np.array_equal(new.colonies[1].state, board))
        self.assertEqual(new.seen, old.seen)
        self.assertEqual(new.colonies[1].color, COLORS["pink"])

        hidden = self.runtime.commit([self.runtime.bars, automata_layer(visible=False)])
        hidden.adopt_state_from(replacement)
        resting = hidden.layers[1].presentation_state
        steps = resting.colonies[1].steps
        for _ in range(5):
            self.runtime.clock.now += 0.1
            self.runtime.feed(tone)
            hidden.prepare_frame()
        self.assertEqual(resting.colonies[1].steps, steps)
        canvas = RecordingCanvas()
        hidden.draw_frame(canvas)
        self.assertTrue(np.array_equal(resting.colonies[1].state, board))


class ColonyTests(unittest.TestCase):
    def _seeded(self, width: int = SIZE, height: int = SIZE, clusters: int = 40) -> Colony:
        colony = Colony((255, 70, 0), width=width, height=height, rng=np.random.default_rng(5))
        for _ in range(clusters):
            colony.cluster(1.0)
        return colony

    def test_the_step_is_the_prototypes_rule(self) -> None:
        for width, height in ((SIZE, SIZE), (32, 16)):
            with self.subTest(size=(width, height)):
                colony = self._seeded(width, height)
                state, life = colony.state.copy(), colony.life.astype(np.int16)
                for generation in range(80):
                    colony.step()
                    state, life = reference_step(state, life)
                    self.assertTrue(np.array_equal(colony.state, state), generation)
                    lit = colony.state > 0
                    self.assertTrue(np.array_equal(colony.life[lit], life[lit]), generation)

    def test_activity_ends_once_lifetimes_run_out(self) -> None:
        colony = self._seeded()
        for _ in range(colony.life_span[1] + 2):
            colony.step()
        self.assertEqual(colony.lit(), 0)

    def test_step_and_colors_allocate_almost_nothing(self) -> None:
        colony = self._seeded()
        rgb = np.zeros((colony.cells, 3), np.uint16)
        scratch = np.zeros_like(rgb)
        colony.step()
        colony.add_colors(rgb, scratch)
        tracemalloc.start()
        try:
            base = tracemalloc.get_traced_memory()[0]
            for _ in range(10):
                colony.step()
                colony.add_colors(rgb, scratch)
            peak = tracemalloc.get_traced_memory()[1] - base
        finally:
            tracemalloc.stop()
        # One 64x64 uint8 board is 4 KB; the scratch per step stays under 2 KB.
        self.assertLess(peak, 2048)

    def test_the_layer_compose_allocates_almost_nothing(self) -> None:
        layer = presentation(seed=3)
        for colony in layer.colonies:
            for _ in range(20):
                colony.cluster(1.0)
        layer.compose()
        tracemalloc.start()
        try:
            base = tracemalloc.get_traced_memory()[0]
            for _ in range(10):
                for colony in layer.colonies:
                    colony.step()
                layer.compose()
            peak = tracemalloc.get_traced_memory()[1] - base
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 2048)

    def test_speed_follows_level_with_a_floor_and_a_step_cap(self) -> None:
        colony = Colony((1, 1, 1), speed=(8.0, 30.0), rng=np.random.default_rng(0))
        self.assertEqual(colony.advance(1.0), MAX_STEPS_PER_FRAME)  # 8 gen/s, capped
        colony.credit = 0.0
        self.assertEqual(colony.advance(0.125), 1)  # silence still steps (floor)
        colony.speed_input = 1.0
        colony.credit = 0.0
        self.assertEqual(colony.advance(0.1), 3)  # 30 gen/s

    def test_spare_columns_stay_off(self) -> None:
        colony = self._seeded(clusters=200)
        for _ in range(10):
            colony.step()
            self.assertFalse(colony._state_rows[:, SIZE:].any())


class RouteTests(unittest.TestCase):
    def test_first_read_only_records_the_event_totals(self) -> None:
        layer = presentation()
        layer.prepare(vector(bass_onset=(5, 4.0)))
        self.assertEqual(layer.colonies[0].lit(), 0)
        self.assertEqual(layer.seen[0], (5.0, 4.0))

    def test_new_onsets_burst_at_most_three_times_a_frame(self) -> None:
        layer = presentation()
        bass = layer.colonies[0]
        with mock.patch.object(Colony, "burst", autospec=True) as burst:
            layer.prepare(vector(bass_onset=(5, 4.0)))
            layer.prepare(vector(bass_onset=(6, 4.5)))
            self.assertEqual(burst.call_args_list, [mock.call(bass, 0.5)])
            layer.prepare(vector(bass_onset=(16, 9.5)))  # 10 new, mean strength 0.5
            self.assertEqual(burst.call_count, 1 + MAX_BURSTS_PER_FRAME)
            self.assertTrue(all(call.args[0] is bass for call in burst.call_args_list))

    def test_levels_drive_speed_and_trickle(self) -> None:
        clock = FakeClock()
        layer = presentation(clock=clock)
        layer.prepare(vector(bass_level=1.0, mid_level=0.5))
        bass, mid, treble = layer.colonies
        self.assertEqual(bass.speed_input, 1.0)
        self.assertAlmostEqual(mid.trickle_input, 0.6 * 0.25)
        self.assertEqual(treble.speed_input, 0.0)
        # Two loud seconds of sustained bass trickle spawns in; treble stays dark.
        most = {"bass": 0, "treble": 0}
        for _ in range(60):
            clock.now += 1 / FPS
            layer.prepare(vector(bass_level=1.0))
            most["bass"] = max(most["bass"], bass.lit())
            most["treble"] = max(most["treble"], treble.lit())
        self.assertGreater(most["bass"], 0)
        self.assertEqual(most["treble"], 0)

    def test_non_finite_values_read_as_quiet_and_never_raise(self) -> None:
        clock = FakeClock()
        layer = presentation(clock=clock)
        layer.prepare(vector(bass_onset=(1, 0.5)))
        nan, inf = float("nan"), float("inf")
        for bad in (
            vector(bass_level=nan, mid_level=inf, bass_onset=(2, nan)),
            vector(treble_level=-inf, mid_onset=(nan, 1.0), bass_onset=(1, 0.5)),
        ):
            clock.now += 1 / FPS
            layer.prepare(bad)
            self.assertTrue(all(0.0 <= c.speed_input <= 1.0 for c in layer.colonies))
        self.assertEqual(layer.colonies[0].speed_input, 0.0)
        self.assertEqual(layer.seen[0], (1.0, 0.5))  # the bad total was not taken
        clock.now += 1 / FPS
        layer.prepare(vector(bass_onset=(2, 1.0)))  # a good read bursts again
        self.assertGreater(layer.colonies[0].lit(), 0)

    def test_onsets_from_before_a_long_gap_do_not_burst(self) -> None:
        clock = FakeClock()
        layer = presentation(clock=clock)
        layer.prepare(vector(bass_onset=(5, 4.0)))
        clock.now = 60.0  # hidden for a minute, then shown again
        with mock.patch.object(Colony, "burst", autospec=True) as burst:
            layer.prepare(vector(bass_onset=(40, 30.0)))
            burst.assert_not_called()
            self.assertEqual(layer.seen[0], (40.0, 30.0))
            clock.now += 1 / FPS
            layer.prepare(vector(bass_onset=(41, 30.8)))
            self.assertEqual(burst.call_count, 1)

    def test_a_long_gap_counts_as_a_quarter_second(self) -> None:
        clock = FakeClock()
        layer = presentation(clock=clock)
        layer.prepare(vector())
        clock.now = 100.0
        layer.prepare(vector())
        self.assertEqual(layer.colonies[0].steps, 2)  # 0.25 s at 8 gen/s


class DrawTests(unittest.TestCase):
    def test_overlapping_colonies_add_and_cap(self) -> None:
        layer = presentation(bass_color="red", treble_color="blue")
        bass, _mid, treble = layer.colonies
        for colony in (bass, treble):
            colony.state[3, 4] = 1
            colony.life[3, 4] = colony.life_span[1]
        bass.state[10, 10] = 2
        bass.life[10, 10] = bass.life_span[1]
        canvas = RecordingCanvas()
        layer.draw(canvas)
        self.assertEqual(set(canvas.pixels), {(4, 3), (10, 10)})
        red, blue = COLORS["red"], COLORS["blue"]
        self.assertEqual(canvas.pixels[(4, 3)], tuple(min(a + b, 255) for a, b in zip(red, blue)))
        self.assertEqual(canvas.pixels[(10, 10)], tuple(round(0.3 * value) for value in red))

    def test_brightness_follows_remaining_life(self) -> None:
        layer = presentation(bass_color="white", bass_life_max=20)
        bass = layer.colonies[0]
        bass.state[0, 0] = bass.state[0, 1] = 1
        bass.life[0, 0], bass.life[0, 1] = 20, 0
        canvas = RecordingCanvas()
        layer.draw(canvas)
        self.assertEqual(canvas.pixels[(0, 0)], (255, 255, 255))
        self.assertEqual(canvas.pixels[(1, 0)], (89, 89, 89))  # 0.35 of white


class SyntheticTrackTests(unittest.TestCase):
    """Criterion 7: signals from the M2 worker path drive the layer at 30 fps."""

    @classmethod
    def setUpClass(cls) -> None:
        audio, _truth = synth()
        settings = Settings()
        settings.audio.max_hop_size = BLOCK
        processor = AudioProcessor(
            audio_settings=settings.audio,
            freq_settings=settings.frequency,
            sensitivity_settings=settings.sensitivity,
            num_bins=SIZE,
        )
        processor.setup()
        processor.set_signals_active(True)
        view = processor.signals_view()
        rows = []
        for start in range(0, len(audio) - BLOCK + 1, BLOCK):
            with processor._sample_lock:
                processor.latest_samples = audio[start:start + BLOCK].astype(np.float32)
                processor.sample_generation += 1
            processor._process_latest_samples_once()
            rows.append(view.get_fft_magnitudes().copy())
            view.release_fft_magnitudes()
        block_times = (np.arange(len(rows)) + 1) * BLOCK / SAMPLE_RATE
        cls.runs = []
        for seed in (0, 1, 2):
            clock = FakeClock()
            layer = presentation(seed=seed, clock=clock)
            times, lit = [], []
            frames = int(len(audio) / SAMPLE_RATE * FPS)
            for frame in range(frames):
                clock.now = (frame + 1) / FPS
                index = int(np.searchsorted(block_times, clock.now, side="right")) - 1
                if index < 0:
                    continue
                layer.prepare(rows[index])  # latest value: the newest published block
                times.append(clock.now)
                lit.append(layer.lit())
            cls.runs.append((np.array(times), np.array(lit)))

    def test_the_panel_is_empty_within_three_seconds_of_silence(self) -> None:
        for seed, (times, lit) in enumerate(self.runs):
            with self.subTest(seed=seed):
                self.assertGreater(lit[(times > 23.0) & (times < 24.0)].max(), 0)
                self.assertEqual(lit[(times >= 27.0) & (times < 29.0)].max(), 0)

    def test_a_louder_section_lights_more_at_first(self) -> None:
        for seed, (times, lit) in enumerate(self.runs):
            with self.subTest(seed=seed):
                before = lit[(times >= 13.0) & (times < 16.0)].mean()
                louder = lit[(times >= 16.0) & (times < 19.0)].mean()
                self.assertGreater(louder, before)


if __name__ == "__main__":
    unittest.main()
