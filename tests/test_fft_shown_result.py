"""The frame counters and telemetry follow the result a frame shows, whatever its range."""

from __future__ import annotations

from pathlib import Path
import unittest

import numpy as np

from tests.test_fft_music_automata import _Runtime, automata_layer
from core.frame_rate import FrameRateCounter

MAIN = Path(__file__).resolve().parents[1] / "my_programs/fft_program/main.py"


class ShownResultTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.noise = np.random.default_rng(3).normal(0, 0.1, 512)

    def bars(self, name: str, **settings):
        layer = dict(self.runtime.bars, layer_id=name)
        layer["settings"] = {**layer["settings"], **settings}
        return layer

    def capture(self, samples) -> None:
        """As the microphone brings them, which an analysis of a layer's own needs."""
        size = self.runtime.settings.audio.callback_size
        for start in range(0, len(samples), size):
            block = samples[start:start + size].astype(np.float32).reshape(-1, 1)
            self.runtime.processor._audio_callback(block, size, None, None)
            self.runtime.processor._process_latest_samples_once()

    def fresh_frames(self, layers, feed=None) -> int:
        """Two frames per block over ten blocks: ten of the twenty are fresh."""
        plan = self.runtime.commit(layers)
        counter = FrameRateCounter()
        for _ in range(10):
            (feed or self.runtime.feed)(self.noise)
            for _ in range(2):
                self.assertIsNotNone(plan.prepare_frame())
                counter.record_swap(plan.shown_analysis_sequence)
                self.assertGreater(plan.shown_analysis_publish_time_ns, 0)
        return counter.unique_content_frames

    def test_fresh_frames_are_counted_for_every_kind_of_scene(self) -> None:
        own = {"noise_floor_dbfs": -61.0}
        other = {"noise_floor_dbfs": -57.0}
        for name, layers in (
            ("default range", [self.bars("a")]),
            ("own range", [self.bars("a", **own)]),
            ("two own ranges", [self.bars("a", **own), self.bars("b", **other)]),
            ("automata under own range", [automata_layer("m"), self.bars("a", **own)]),
        ):
            with self.subTest(name):
                self.assertEqual(self.fresh_frames(layers), 10)

    def test_fresh_frames_are_counted_for_a_layer_with_its_own_window(self) -> None:
        for name, layer in (
            ("bars", self.bars("a", analysis_method="overlapping", analysis_window="4096")),
            ("automata", automata_layer("m")),
        ):
            with self.subTest(name):
                self.assertEqual(self.fresh_frames([layer], self.capture), 10)

    def test_the_result_age_is_the_shown_ranges_not_the_default_ones(self) -> None:
        plan = self.runtime.commit([self.bars("a", noise_floor_dbfs=-61.0)])
        self.runtime.feed(self.noise)
        plan.prepare_frame()
        projection = plan.primary_analyzer
        self.assertIsNot(projection, self.runtime.processor)
        self.assertEqual(plan.shown_analysis_publish_time_ns,
                         projection.latest_analysis_publish_time_ns)
        # Nobody leases the default range here, which is what the counters read before.
        self.assertEqual(self.runtime.processor.last_acquired_analysis_sequence, 0)

    def test_a_scene_with_nothing_visible_shows_no_result(self) -> None:
        plan = self.runtime.commit([dict(self.bars("a"), visible=False)])
        self.runtime.feed(self.noise)
        plan.prepare_frame()
        self.assertEqual(plan.shown_analysis_sequence, 0)
        self.assertEqual(plan.shown_analysis_publish_time_ns, 0)

    def test_the_main_loop_reads_the_frames_result(self) -> None:
        source = MAIN.read_text(encoding="utf-8")
        self.assertIn("record_swap(frame_plan.shown_analysis_sequence)", source)
        self.assertNotIn("audio.last_acquired_analysis", source)


if __name__ == "__main__":
    unittest.main()
