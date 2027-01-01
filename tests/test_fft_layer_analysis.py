"""Layers' own analyses (ADR-0012): the right spectrum, shared FFTs, and lifecycles."""

from __future__ import annotations

import contextlib
import io
from dataclasses import replace
import unittest
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the layer analysis tests require NumPy") from exc

from tests.test_fft_music_automata import _Runtime  # noqa: E402  (its import setup)

from config.settings import AudioSettings, FrequencySettings, SensitivitySettings  # noqa: E402
from core.audio import AudioProcessor  # noqa: E402
from core.layer_analysis import (  # noqa: E402
    LAYER_ANALYSIS_FIELDS, LayerAnalysis, layer_analysis,
)
from core.layer_plan import (  # noqa: E402
    LayerSettingsError, current_bars_settings_from_runtime, normalize_current_bars_settings,
)
from core.output import DIRECT_OUTPUT_PATH  # noqa: E402

BLOCK = 256
CHOICES = [
    *({"analysis_method": method, "analysis_window": str(size)}
      for method in ("overlapping", "separate") for size in (512, 1024, 2048, 4096, 8192)),
    *({"analysis_method": "per_frequency", "window_cycles": cycles} for cycles in ("8", "16", "32")),
]
LAUNCHES = (
    {},
    {"block_size": 1024},
    {"block_size": 2048, "analysis_method": "separate"},
    {"block_size": 8192, "analysis_method": "per_frequency"},
)


def choice(**changes) -> dict:
    return {**{field["name"]: field["default"] for field in LAYER_ANALYSIS_FIELDS}, **changes}


@contextlib.contextmanager
def _test_input():
    """A 44.1 kHz device, and no setup prints.

    Other tests re-import core, so this patches the sounddevice this AudioProcessor holds.
    """
    device = {"name": "test input", "default_samplerate": 44_100}
    with mock.patch.object(
        AudioProcessor.setup.__globals__["sd"], "query_devices", lambda *_a, **_k: device, create=True
    ), contextlib.redirect_stdout(io.StringIO()):
        yield


def processor(aggregation: str = "mean", **audio) -> AudioProcessor:
    owner = AudioProcessor(
        AudioSettings(**{"capture_block_size": BLOCK, **audio}),
        FrequencySettings(), SensitivitySettings(noise_floor_dbfs=-120.0, aggregation=aggregation), 64,
    )
    with _test_input():
        owner.setup()
    return owner


def add(owner: AudioProcessor, chosen: dict, *, idle: bool = False):
    analysis = layer_analysis(choice(**chosen), owner.audio_settings)
    if analysis is None:
        return owner
    return owner.create_projection(
        replace(owner.analysis_candidate, block_size=analysis.block_size), analysis, idle=idle)


def push(owner: AudioProcessor, block: np.ndarray) -> bool:
    owner._audio_callback(block.reshape(-1, 1), len(block), None, None)
    return owner._process_latest_samples_once()


def bars(view) -> np.ndarray | None:
    result = view.get_fft_magnitudes()
    if result is None:
        return None
    result = result.copy()
    view.release_fft_magnitudes()
    return result


def noise(blocks: int, seed: int = 1, block: int = BLOCK) -> np.ndarray:
    samples = np.random.default_rng(seed).standard_normal((blocks, block)) * 0.1
    return samples.astype(np.float32)


class SameAsALaunchTests(unittest.TestCase):
    def test_a_layer_reads_what_a_launch_with_its_choice_reads(self) -> None:
        """Every choice beside every launch, and the launch's own bars don't change."""
        sound = noise(70)
        for launch in LAUNCHES:
            for aggregation in ("mean", "band_energy"):
                owner, alone = processor(aggregation, **launch), processor(aggregation, **launch)
                views = [add(owner, chosen) for chosen in CHOICES]
                expected = [processor(aggregation, **{
                    "analysis_method": chosen["analysis_method"],
                    "block_size": int(chosen.get("analysis_window", 8192)),
                    "window_cycles": int(chosen.get("window_cycles", 16)),
                }) for chosen in CHOICES]
                for index, block in enumerate(sound):
                    push(owner, block)
                    push(alone, block)
                    for other in expected:
                        push(other, block)
                    np.testing.assert_array_equal(
                        bars(owner) if index >= 7 else 0, bars(alone) if index >= 7 else 0)
                    for chosen, view, other in zip(CHOICES, views, expected):
                        theirs = bars(other)
                        if theirs is None:  # its first separate window is still filling
                            continue
                        with self.subTest(launch=launch, chosen=chosen, block=index):
                            np.testing.assert_array_equal(bars(view), theirs)

    def test_a_choice_equal_to_the_launch_is_the_launch(self) -> None:
        for launch, chosen in (
            ({"block_size": 1024}, {"analysis_method": "overlapping"}),
            ({"block_size": 2048, "analysis_method": "separate"},
             {"analysis_method": "separate", "analysis_window": "2048"}),
            ({"block_size": 8192, "analysis_method": "per_frequency"}, {"analysis_method": "per_frequency"}),
        ):
            audio = AudioSettings(capture_block_size=BLOCK, **launch)
            self.assertIsNone(layer_analysis(choice(**chosen), audio))
            self.assertIsNone(layer_analysis(choice(), audio))
        # A window as long as the step is the same analysis with either method.
        audio = AudioSettings(block_size=1024, max_hop_size=512)
        made = [layer_analysis(choice(analysis_method=method, analysis_window="512"), audio)
                for method in ("overlapping", "separate")]
        self.assertEqual(made, [LayerAnalysis(512, 512)] * 2)

    def test_a_short_step_beside_long_separate_windows_wakes_the_worker(self) -> None:
        owner = processor(block_size=8192, analysis_method="separate")
        view = add(owner, {"analysis_method": "overlapping", "analysis_window": "512"})
        for block in noise(10):
            owner._analysis_wake.clear()
            owner._audio_callback(block.reshape(-1, 1), BLOCK, None, None)
            self.assertTrue(owner._analysis_wake.is_set())
            self.assertTrue(owner._process_latest_samples_once())
        self.assertEqual((view.analysis_sequence, owner.sample_generation), (10, 0))
        owner.remove_projection(view)
        owner._analysis_wake.clear()
        owner._audio_callback(noise(1)[0].reshape(-1, 1), BLOCK, None, None)
        self.assertFalse(owner._analysis_wake.is_set())

    def test_capture_blocks_longer_than_the_step(self) -> None:
        # Separate windows leave Bluetooth's 512-sample callbacks at a 256 step.
        owner = processor(block_size=2048, analysis_method="separate", capture_block_size=512)
        view = add(owner, {"analysis_method": "overlapping"})
        for block in noise(8, block=512):
            push(owner, block)
        self.assertEqual((view.analysis_sequence, owner.sample_generation), (8, 2))


class CostTests(unittest.TestCase):
    def ffts(self, owner: AudioProcessor, block: np.ndarray) -> int:
        with mock.patch("numpy.fft.rfft", wraps=np.fft.rfft) as rfft:
            push(owner, block)
        return rfft.call_count

    def test_every_choice_together_makes_one_fft_a_size(self) -> None:
        sound = noise(40)
        for launch in LAUNCHES:
            owner = processor(**launch)
            for chosen in CHOICES:
                add(owner, chosen)
            counts = [self.ffts(owner, block) for block in sound]
            with self.subTest(launch=launch):
                self.assertEqual(set(counts), {5})

    def test_layers_with_one_choice_share_it_and_none_costs_nothing(self) -> None:
        owner = processor(block_size=1024)
        self.assertEqual(self.ffts(owner, noise(1)[0]), 1)
        first = add(owner, {"analysis_method": "overlapping", "analysis_window": "512"})
        second = add(owner, {"analysis_method": "overlapping", "analysis_window": "512"})
        self.assertEqual(self.ffts(owner, noise(1)[0]), 2)
        self.assertEqual(len(owner._worker_state.layer_analyses), 1)
        owner.remove_projection(first)
        owner.remove_projection(second)
        self.assertEqual((self.ffts(owner, noise(1)[0]), owner._layer_runners), (1, {}))

    def test_an_idle_projection_runs_only_while_its_meter_is_read(self) -> None:
        owner = processor(block_size=1024)
        view = add(owner, {"analysis_method": "overlapping", "analysis_window": "4096"}, idle=True)
        self.assertEqual((self.ffts(owner, noise(1)[0]), view.analysis_sequence), (1, 0))
        view.read_levels()
        self.assertEqual((self.ffts(owner, noise(1)[0]), view.analysis_sequence), (2, 1))
        self.assertEqual(view.read_levels()["frames"], 1)

    def test_buffers_keep_their_identity(self) -> None:
        owner = processor(block_size=1024)
        add(owner, {"analysis_method": "per_frequency"})
        push(owner, noise(1)[0])
        history, windowed = owner._history_buffer, dict(owner._spectra._windowed)
        for block in noise(5):
            push(owner, block)
        self.assertIs(owner._history_buffer, history)
        self.assertTrue(all(owner._spectra._windowed[size] is windowed[size] for size in windowed))


class LiveChangeTests(unittest.TestCase):
    def test_a_new_analysis_has_a_result_at_the_next_block_from_sound_already_heard(self) -> None:
        sound = noise(45)
        owner = processor(block_size=1024)
        for block in sound[:-1]:
            push(owner, block)
        view = add(owner, {"analysis_method": "separate", "analysis_window": "8192"})
        self.assertIsNone(bars(view))
        push(owner, sound[-1])
        expected = np.zeros(64, dtype=np.float32)
        plan = owner._projection_record(view._token).plan
        owner._analyze_into(sound.reshape(-1)[-8192:], plan, expected)
        np.testing.assert_array_equal(bars(view), expected)
        # A second reader of the running analysis doesn't wait 186 ms for the next window.
        second = add(owner, {"analysis_method": "separate", "analysis_window": "8192"})
        push(owner, sound[0])
        self.assertIsNotNone(bars(second))

    def test_layers_choose_through_a_structure_update(self) -> None:
        with _test_input():
            runtime = _Runtime()
        registry, owner = runtime.registry, runtime.processor
        own = {"analysis_method": "per_frequency", "window_cycles": "8"}

        def layer(name: str, visible: bool = True, **changes) -> dict:
            return {**runtime.bars, "layer_id": name, "visible": visible,
                    "settings": {**runtime.bars["settings"], **changes}}

        runtime.commit([layer("plain"), layer("fast", **own), layer("also", **own)])
        self.assertEqual(registry.projection_count, 2)
        (analysis,) = owner._worker_state.layer_analyses
        self.assertEqual(analysis.runner.analysis, LayerAnalysis(8192, 512, 8))
        self.assertFalse(analysis.projections[0].idle)
        runtime.commit([layer("plain"), layer("fast", visible=False, **own)])
        (analysis,) = owner._worker_state.layer_analyses
        self.assertTrue(analysis.projections[0].idle)
        runtime.commit([layer("plain")])
        self.assertEqual((owner._worker_state.layer_analyses, registry.projection_count), ((), 1))

    def test_the_launch_analysis_fills_only_what_is_shown(self) -> None:
        with _test_input():
            runtime = _Runtime()
        owner, sound = runtime.processor, noise(44, block=512)

        def layer(name: str, visible: bool = True, **changes) -> dict:
            return {**runtime.bars, "layer_id": name, "visible": visible,
                    "settings": {**runtime.bars["settings"], **changes}}

        own = {"analysis_method": "overlapping", "analysis_window": "2048"}
        runtime.commit([layer("plain")])
        for block in sound[:8]:
            push(owner, block)
        before = bars(owner)
        self.assertFalse(owner.primary_idle)
        # Only a layer with its own analysis is visible: nothing else runs, and the count goes on.
        plan = runtime.commit([layer("own", **own), layer("a", False), layer("b", False, min_freq=300.0)])
        self.assertTrue(owner.primary_idle)
        filled, seen = owner.analysis_sequence, owner.published_analyses
        for block in sound[8:40]:
            push(owner, block)
        self.assertEqual(owner.analysis_sequence, filled)
        self.assertEqual(owner.published_analyses - seen, 32)
        self.assertEqual(owner.skipped_generation_count, 0)
        hidden = plan.layers[2].analyzer
        self.assertIsNone(bars(hidden))
        # The page reads a hidden layer's level.
        hidden.read_levels()
        for block in sound[40:44]:
            push(owner, block)
        self.assertEqual(hidden.read_levels()["frames"], 4)
        # Shown again: its first result comes without new sound, and isn't the one from before.
        plan = runtime.commit([layer("a"), layer("b", min_freq=300.0)])
        self.assertIsNone(bars(owner))
        skipped = owner.skipped_generation_count
        self.assertTrue(owner._process_latest_samples_once())
        self.assertFalse(np.array_equal(bars(owner), before))
        self.assertTrue(all(bars(one.analyzer) is not None for one in plan.layers))
        self.assertFalse(owner._process_latest_samples_once())
        self.assertEqual(owner.skipped_generation_count, skipped)

    def test_a_refused_change_leaves_the_idle_views_idle(self) -> None:
        with _test_input():
            runtime = _Runtime()
        owner, registry = runtime.processor, runtime.registry
        for idle in (False, True):
            owner.set_primary_idle(idle)
            prepared = registry.begin_projection_prepare()
            registry.show_primary(True)
            self.assertFalse(owner.primary_idle)
            prepared.rollback()
            self.assertEqual(owner.primary_idle, idle)

    def test_settings_are_checked(self) -> None:
        defaults = current_bars_settings_from_runtime(_settings())
        self.assertEqual(defaults["analysis_method"], "shared")
        for name, value in (("analysis_method", "fast"), ("analysis_window", 1024),
                            ("analysis_window", "300"), ("window_cycles", ["8"])):
            with self.subTest(name=name, value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_current_bars_settings({**defaults, name: value}, DIRECT_OUTPUT_PATH)
                self.assertEqual(caught.exception.field, name)

    def test_a_projection_must_match_its_analysis(self) -> None:
        owner = processor(block_size=1024)
        with self.assertRaisesRegex(ValueError, "share its analysis"):
            owner.create_projection(owner.analysis_candidate, LayerAnalysis(2048, 256))


def _settings():
    from config.settings import Settings

    return Settings()


if __name__ == "__main__":
    unittest.main()
