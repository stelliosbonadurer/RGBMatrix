"""The music-signals analyzer (music-automata M2, D-012 to D-016).

Signals come from the spectrum the bars already use: one capture and one FFT per
block. The detector runs only while a layer reads it. The synthetic track
(``tests/fft_music_track.py``) is the prototype's, with its ground truth.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("music signals tests require NumPy") from exc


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
    from core.analyzer_registry import (  # noqa: E402
        AnalyzerRegistry,
        AnalyzerRegistryError,
        STANDARD_ANALYZER_TYPE,
        music_signals_analyzer_definition,
    )
    from core.audio import AudioProcessor  # noqa: E402
    from core.layer_plan import (  # noqa: E402
        CURRENT_BARS,
        compile_layer_plan,
        current_bars_runtime_capabilities,
        current_bars_runtime_definition,
        current_bars_settings_from_runtime,
        runtime_capabilities,
    )
    from core.music_signals import (  # noqa: E402
        BANDS,
        EVENT,
        LEVEL,
        MUSIC_SIGNALS_ANALYZER_TYPE,
        SIGNAL_COUNT,
        SIGNAL_LAYOUT,
        MusicSignalsDetector,
    )
    from core.output import DIRECT_OUTPUT_PATH  # noqa: E402
    from core.runtime_graph import (  # noqa: E402
        RuntimeDefinition,
        compile_runtime_graph,
        runtime_capabilities_to_dict,
    )
    from structural_control import (  # noqa: E402
        StructuralValidationError,
        bin_layout_snapshot,
        structure_document_to_definition,
    )
    from tests.fft_music_track import synth  # noqa: E402
    from tests.fft_test_layer_type import (  # noqa: E402
        TEST_SIGNALS,
        TestSignalsPresentation,
        test_signals_layer,
    )
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice


WIDTH = 8
LAYER_TYPES = (CURRENT_BARS, TEST_SIGNALS)
SAMPLE_RATE = 44_100
BLOCK = 512


def _processor(settings: Settings | None = None) -> AudioProcessor:
    settings = settings or Settings()
    settings.audio.max_hop_size = BLOCK
    processor = AudioProcessor(
        audio_settings=settings.audio,
        freq_settings=settings.frequency,
        sensitivity_settings=settings.sensitivity,
        num_bins=WIDTH,
    )
    processor.setup()
    return processor


def _feed(processor: AudioProcessor, samples: np.ndarray, generations: int = 1) -> bool:
    """Publish one block as the callback would (``generations`` > 1 skips blocks)."""
    with processor._sample_lock:
        processor.latest_samples = samples.astype(np.float32)
        processor.sample_generation += generations
    return processor._process_latest_samples_once()


def _onset_times(values: np.ndarray, times: np.ndarray, band: str) -> list[float]:
    counts = values[:, SIGNAL_LAYOUT[f"{band}.onset"][0]]
    increased = np.flatnonzero(np.diff(np.concatenate(([0.0], counts))) > 0)
    return [float(times[index]) for index in increased]


def _score(detected: list[float], truth: list[float], tolerance: float = 0.07):
    """Recall and precision with one-to-one matching, as the prototype's run.py."""
    used: set[int] = set()
    hits = 0
    for moment in truth:
        candidates = [
            (abs(found - moment), index)
            for index, found in enumerate(detected)
            if index not in used and -0.005 <= found - moment <= tolerance
        ]
        if candidates:
            used.add(min(candidates)[1])
            hits += 1
    assert truth and detected, "nothing to score"
    return hits / len(truth), hits / len(detected)


class CatalogTests(unittest.TestCase):
    def test_capabilities_list_the_analyzer_and_its_seven_signals(self) -> None:
        published = runtime_capabilities_to_dict(current_bars_runtime_capabilities())
        by_type = {item["analyzer_type"]: item for item in published["analyzer_types"]}
        self.assertEqual(list(by_type), [STANDARD_ANALYZER_TYPE, MUSIC_SIGNALS_ANALYZER_TYPE])
        self.assertNotIn("signals", by_type[STANDARD_ANALYZER_TYPE])
        signals = by_type[MUSIC_SIGNALS_ANALYZER_TYPE]["signals"]
        self.assertEqual(
            [(item["name"], item["kind"]) for item in signals],
            [
                ("bass.level", LEVEL), ("bass.onset", EVENT),
                ("mid.level", LEVEL), ("mid.onset", EVENT),
                ("treble.level", LEVEL), ("treble.onset", EVENT),
                ("loudness", LEVEL),
            ],
        )
        self.assertTrue(all(item["help"] for item in signals))
        self.assertEqual(list(SIGNAL_LAYOUT), [item["name"] for item in signals])

    def test_layout_is_one_fixed_vector(self) -> None:
        indices = [index for value in SIGNAL_LAYOUT.values() for index in value]
        self.assertEqual(sorted(indices), list(range(SIGNAL_COUNT)))
        self.assertEqual(SIGNAL_COUNT, 10)
        for name, value in SIGNAL_LAYOUT.items():
            self.assertEqual(len(value), 2 if name.endswith(".onset") else 1)

    def test_every_launch_offers_the_signals_analyzer_after_main_audio(self) -> None:
        settings = Settings()
        definition = current_bars_runtime_definition(
            audio_settings=settings.audio,
            frequency_settings=settings.frequency,
            sensitivity_settings=settings.sensitivity,
            num_bins=WIDTH,
            output_backend=DIRECT_OUTPUT_PATH,
            layer_settings=current_bars_settings_from_runtime(settings),
        )
        self.assertEqual(
            [(item.analyzer_id, item.analyzer_type) for item in definition.analyzers],
            [("main-audio", STANDARD_ANALYZER_TYPE), ("music-signals", MUSIC_SIGNALS_ANALYZER_TYPE)],
        )
        self.assertEqual(bin_layout_snapshot(definition)["analyzer_id"], "main-audio")
        # Even listed first, the signals analyzer never describes the bars.
        reordered = replace(definition, analyzers=tuple(reversed(definition.analyzers)))
        self.assertEqual(bin_layout_snapshot(reordered)["analyzer_id"], "main-audio")


class SyntheticTrackTests(unittest.TestCase):
    """Criterion 4, through the worker's own path with a bars projection too."""

    @classmethod
    def setUpClass(cls) -> None:
        audio, truth = synth()
        cls.truth = truth
        processor = _processor()
        processor.set_signals_active(True)
        view = processor.signals_view()
        rows = []
        for start in range(0, len(audio) - BLOCK + 1, BLOCK):
            _feed(processor, audio[start:start + BLOCK])
            result = view.get_fft_magnitudes()
            rows.append(result.copy())
            view.release_fft_magnitudes()
        cls.values = np.array(rows)
        # Block i is analyzed at generation i + 1, the prototype's clock.
        cls.times = (np.arange(len(rows)) + 1) * BLOCK / SAMPLE_RATE

    def _mean(self, name: str, start: float, stop: float) -> float:
        mask = (self.times >= start) & (self.times < stop)
        return float(np.mean(self.values[mask, SIGNAL_LAYOUT[name][0]]))

    def test_bass_onsets_match_the_prototype_criterion(self) -> None:
        truth = [moment for moment, band in self.truth if band == "bass"]
        recall, precision = _score(_onset_times(self.values, self.times, "bass"), truth)
        self.assertGreaterEqual(recall, 0.95)
        self.assertGreaterEqual(precision, 0.85)

    def test_silence_reads_as_silence_within_three_seconds(self) -> None:
        late = (self.times >= 27.0) & (self.times < 29.0)
        for name in ("bass.level", "mid.level", "treble.level", "loudness"):
            self.assertLessEqual(
                float(np.max(self.values[late, SIGNAL_LAYOUT[name][0]])), 0.01, name
            )
        quiet = (self.times >= 24.5) & (self.times < 29.0)
        for band, _low, _high in BANDS:
            counts = self.values[quiet, SIGNAL_LAYOUT[f"{band}.onset"][0]]
            self.assertEqual(counts[0], counts[-1], band)

    def test_a_section_six_db_louder_reads_louder_at_first(self) -> None:
        for name in ("bass.level", "loudness"):
            self.assertGreater(
                self._mean(name, 16.0, 18.0), self._mean(name, 14.0, 16.0), name
            )

    def test_event_totals_only_grow(self) -> None:
        for band, _low, _high in BANDS:
            count, strength = SIGNAL_LAYOUT[f"{band}.onset"]
            self.assertTrue(np.all(np.diff(self.values[:, count]) >= 0))
            self.assertTrue(np.all(np.diff(self.values[:, strength]) >= 0))


class DetectorClockTests(unittest.TestCase):
    def _detector(self) -> MusicSignalsDetector:
        return MusicSignalsDetector(
            sample_rate=SAMPLE_RATE, block_size=BLOCK, fft_size=8192,
            window=np.hanning(BLOCK),
        )

    def test_skipped_blocks_count_as_elapsed_time(self) -> None:
        tone = 0.5 * np.sin(2 * np.pi * 100 * np.arange(BLOCK) / SAMPLE_RATE)
        loud = np.abs(np.fft.rfft(tone * np.hanning(BLOCK), n=8192))
        silent = np.zeros_like(loud)
        level = SIGNAL_LAYOUT["bass.level"][0]

        stepped = self._detector()
        for generation in range(1, 41):
            stepped.process(loud, generation)
        for generation in range(41, 61):
            stepped.process(silent, generation)

        skipping = self._detector()
        for generation in range(1, 41):
            skipping.process(loud, generation)
        skipping.process(silent, 60)  # nineteen blocks skipped

        self.assertGreater(stepped.values[level], 0.0)
        self.assertAlmostEqual(skipping.values[level], stepped.values[level], places=9)

    def test_a_new_detector_continues_the_event_totals(self) -> None:
        start = np.zeros(SIGNAL_COUNT)
        count, strength = SIGNAL_LAYOUT["mid.onset"]
        start[count], start[strength] = 7.0, 3.5
        start[SIGNAL_LAYOUT["mid.level"][0]] = 0.9
        detector = MusicSignalsDetector(
            sample_rate=SAMPLE_RATE, block_size=BLOCK, fft_size=8192,
            window=np.hanning(BLOCK), initial_values=start,
        )
        self.assertEqual((detector.values[count], detector.values[strength]), (7.0, 3.5))
        self.assertEqual(detector.values[SIGNAL_LAYOUT["mid.level"][0]], 0.0)


class WorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        rng = np.random.default_rng(4)
        self.blocks = [rng.standard_normal(BLOCK).astype(np.float32) * 0.1 for _ in range(4)]

    def test_inactive_signals_run_the_bars_path_unchanged(self) -> None:
        processor = _processor()
        with mock.patch.object(
            MusicSignalsDetector, "process", side_effect=AssertionError("ran")
        ), mock.patch.object(
            AudioProcessor, "_analyze_into", wraps=AudioProcessor._analyze_into
        ) as analyze:
            self.assertTrue(_feed(processor, self.blocks[0]))
        self.assertEqual(analyze.call_count, 1)
        self.assertIsNone(processor._signals_detector)
        self.assertIsNone(processor.signals_view().get_fft_magnitudes())

    def test_bars_and_signals_share_one_rfft_and_bars_stay_bit_identical(self) -> None:
        plain = _processor()
        shared = _processor()
        shared.set_signals_active(True)
        real_rfft = np.fft.rfft
        for block in self.blocks:
            _feed(plain, block)
            with mock.patch.object(np.fft, "rfft", side_effect=real_rfft) as rfft:
                _feed(shared, block)
            self.assertEqual(rfft.call_count, 1)
            expected = plain.get_fft_magnitudes().copy()
            plain.release_fft_magnitudes()
            got = shared.get_fft_magnitudes().copy()
            shared.release_fft_magnitudes()
            np.testing.assert_array_equal(got, expected)
            signals = shared.signals_view().get_fft_magnitudes()
            self.assertEqual(signals.dtype, np.float64)
            self.assertEqual(signals.shape, (SIGNAL_COUNT,))
            shared.signals_view().release_fft_magnitudes()

    def test_signals_still_run_when_every_bar_slot_is_busy(self) -> None:
        processor = _processor()
        processor.set_signals_active(True)
        _feed(processor, self.blocks[0])
        processor.get_fft_magnitudes()  # lease one bar slot ...
        _feed(processor, self.blocks[1])  # ... and publish the other
        bars_before = processor.analysis_sequence
        signals_before = processor.signals_view().analysis_sequence
        with mock.patch.object(
            MusicSignalsDetector, "process", autospec=True,
            side_effect=lambda detector, spectrum, generation: detector.values,
        ) as process:
            _feed(processor, self.blocks[2], generations=3)
        processor.release_fft_magnitudes()
        self.assertEqual(processor.analysis_sequence, bars_before)
        self.assertEqual(processor.signals_view().analysis_sequence, signals_before + 1)
        self.assertEqual(process.call_args.args[2], processor.sample_generation)
        # The bar counters still mean bar starvation (review finding 1).
        self.assertEqual(processor.skipped_generation_count, 3)  # 2 gap + 1 no slot
        self.assertLess(processor.last_analyzed_generation, processor.sample_generation)

    def test_reactivation_never_serves_the_vector_from_before(self) -> None:
        processor = _processor()
        processor.set_signals_active(True)
        _feed(processor, self.blocks[0])
        view = processor.signals_view()
        self.assertIsNotNone(view.get_fft_magnitudes())
        view.release_fft_magnitudes()
        processor.set_signals_active(False)
        processor.set_signals_active(True)
        self.assertIsNone(view.get_fft_magnitudes())
        _feed(processor, self.blocks[1])
        self.assertIsNotNone(view.get_fft_magnitudes())
        view.release_fft_magnitudes()

    def test_activation_before_setup_starts_at_setup_with_a_new_epoch(self) -> None:
        settings = Settings()
        settings.audio.max_hop_size = BLOCK
        processor = AudioProcessor(
            audio_settings=settings.audio,
            freq_settings=settings.frequency,
            sensitivity_settings=settings.sensitivity,
            num_bins=WIDTH,
        )
        processor.set_signals_active(True)
        self.assertIsNone(processor._signals_detector)
        epoch = processor._signals_epoch
        processor.setup()
        self.assertIsNotNone(processor._worker_state.signals)
        self.assertGreater(processor._signals_epoch, epoch)
        self.assertTrue(_feed(processor, self.blocks[0]))
        self.assertIsNotNone(processor.signals_view().get_fft_magnitudes())

    def test_turning_off_rejects_results_from_the_old_state(self) -> None:
        processor = _processor()
        processor.set_signals_active(True)
        state = processor._worker_state
        processor.set_signals_active(False)
        self.assertIsNone(processor._worker_state.signals)
        slot = state.signals.transport.claim_write()
        self.assertFalse(state.signals.transport.publish_claimed(state.signals.epoch))
        self.assertIsNotNone(slot)


class _Runtime:
    """The default launch with a real AudioProcessor and the test signals type."""

    def __init__(self) -> None:
        self.settings = Settings()
        self.settings.audio.max_hop_size = BLOCK
        self.settings.shadow.enabled = False
        self.settings.peak.enabled = False
        self.definition = current_bars_runtime_definition(
            audio_settings=self.settings.audio,
            frequency_settings=self.settings.frequency,
            sensitivity_settings=self.settings.sensitivity,
            num_bins=WIDTH,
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
        self.capabilities = runtime_capabilities(LAYER_TYPES)
        graph = compile_runtime_graph(self.definition, self.capabilities)
        self.processor = AudioProcessor(
            audio_settings=self.settings.audio,
            freq_settings=self.settings.frequency,
            sensitivity_settings=self.settings.sensitivity,
            num_bins=WIDTH,
        )
        self.registry = AnalyzerRegistry(
            graph, {STANDARD_ANALYZER_TYPE: lambda _definition: self.processor}
        )
        self.registry.setup()
        self.plan = compile_layer_plan(
            graph, self.registry, LAYER_TYPES,
            settings=self.settings, width=WIDTH, height=WIDTH,
        )

    def prepare(self, layers):
        definition = structure_document_to_definition(
            self.definition,
            {"output_backend": DIRECT_OUTPUT_PATH, "layers": layers},
            self.capabilities,
        )
        graph = compile_runtime_graph(definition, self.capabilities)
        prepared = self.registry.begin_projection_prepare()
        try:
            plan = compile_layer_plan(
                graph, self.registry, LAYER_TYPES,
                settings=self.settings, width=WIDTH, height=WIDTH,
            )
        except BaseException:
            prepared.rollback()
            raise
        return plan, prepared


class RegistryAndStructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.processor = self.runtime.processor

    def test_both_analyzers_resolve_onto_one_processor(self) -> None:
        graph = compile_runtime_graph(self.runtime.definition, self.runtime.capabilities)
        bars, signals = graph.analyzers
        self.assertIs(self.runtime.registry.resolve(bars), self.processor)
        self.assertIs(self.runtime.registry.resolve(signals)._owner, self.processor)
        self.assertTrue(self.processor.signals_active)

    def test_signals_listed_first_still_share_the_standard_owner(self) -> None:
        reordered = replace(
            self.runtime.definition,
            analyzers=tuple(reversed(self.runtime.definition.analyzers)),
        )
        graph = compile_runtime_graph(reordered, self.runtime.capabilities)
        built = []
        registry = AnalyzerRegistry(
            graph, {STANDARD_ANALYZER_TYPE: lambda definition: built.append(definition) or self.processor}
        )
        self.assertEqual([item.analyzer_id for item in built], ["main-audio"])
        self.assertIs(registry.resolve(graph.analyzers[0])._owner, self.processor)

    def test_without_a_signals_analyzer_a_signals_reference_is_refused(self) -> None:
        bars_only = replace(
            self.runtime.definition, analyzers=self.runtime.definition.analyzers[:1]
        )
        registry = AnalyzerRegistry(
            compile_runtime_graph(bars_only, self.runtime.capabilities),
            {STANDARD_ANALYZER_TYPE: lambda _definition: self.processor},
        )
        signals = compile_runtime_graph(
            self.runtime.definition, self.runtime.capabilities
        ).analyzers[1]
        with self.assertRaisesRegex(AnalyzerRegistryError, "not owned"):
            registry.resolve(signals)
        self.assertFalse(self.processor.signals_active)

    def _graph_with_signals(self, **audio_changes) -> object:
        audio = replace(self.runtime.settings.audio, **audio_changes)
        signals = music_signals_analyzer_definition(audio_settings=audio)
        definition = RuntimeDefinition(
            analyzers=(self.runtime.definition.analyzers[0], signals),
            layers=(),
            output_backend=DIRECT_OUTPUT_PATH,
        )
        return compile_runtime_graph(definition, self.runtime.capabilities)

    def test_signals_on_another_capture_or_transform_are_refused(self) -> None:
        factory = mock.Mock(side_effect=AssertionError("factory ran"))
        for changes, message in (
            ({"fft_size": 4096}, "fft_size"),
            ({"channel": 1}, "capture source"),
        ):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(AnalyzerRegistryError, message):
                    AnalyzerRegistry(
                        self._graph_with_signals(**changes),
                        {STANDARD_ANALYZER_TYPE: factory},
                    )
        factory.assert_not_called()

    def test_adding_a_signals_layer_turns_signals_on_and_reads_the_vector(self) -> None:
        plan, prepared = self.runtime.prepare(
            [test_signals_layer(signal="loudness"), self.runtime.bars]
        )
        self.assertTrue(self.processor.signals_active)
        prepared.commit()
        self.assertTrue(self.processor.signals_active)
        tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(BLOCK) / SAMPLE_RATE)
        for _ in range(3):
            _feed(self.processor, tone)
        self.assertIsNotNone(plan.prepare_frame())
        signals_layer = plan.layers[0].presentation_state
        self.assertIsInstance(signals_layer, TestSignalsPresentation)
        self.assertEqual(signals_layer.result_length, SIGNAL_COUNT)
        self.assertGreater(signals_layer.value, 0.0)
        # One lease per analyzer: both are released after the frame.
        self.assertIsNone(self.processor._signals_transport._leased_index)
        self.assertIsNone(self.processor._analysis_transport._leased_index)

    def test_removing_it_turns_signals_off_and_rollback_restores(self) -> None:
        _plan, prepared = self.runtime.prepare([test_signals_layer()])
        prepared.commit()
        self.assertTrue(self.processor.signals_active)

        _plan, prepared = self.runtime.prepare([self.runtime.bars])
        self.assertTrue(self.processor.signals_active)  # until commit
        prepared.rollback()
        self.assertTrue(self.processor.signals_active)

        _plan, prepared = self.runtime.prepare([self.runtime.bars])
        prepared.commit()
        self.assertFalse(self.processor.signals_active)

        _plan, prepared = self.runtime.prepare([test_signals_layer()])
        self.assertTrue(self.processor.signals_active)
        prepared.rollback()
        self.assertFalse(self.processor.signals_active)

    def test_a_layer_must_read_an_analyzer_its_type_accepts(self) -> None:
        bars_on_signals = dict(self.runtime.bars, analyzer_id="music-signals")
        for index, layers in (
            (1, [test_signals_layer(), bars_on_signals]),
            (0, [test_signals_layer(analyzer_id="main-audio")]),
        ):
            with self.subTest(index=index):
                with self.assertRaises(StructuralValidationError) as caught:
                    structure_document_to_definition(
                        self.runtime.definition,
                        {"output_backend": DIRECT_OUTPUT_PATH, "layers": layers},
                        self.runtime.capabilities,
                    )
                self.assertEqual(
                    caught.exception.path, f"structure.layers[{index}].analyzer_id"
                )


if __name__ == "__main__":
    unittest.main()
