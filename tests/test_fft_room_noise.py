"""The room's level across the whole range (ADR-0030), which new layers' floors are made from."""

from __future__ import annotations

import math
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the room noise tests require NumPy") from exc

from tests.test_fft_layer_analysis import BLOCK, processor
from tests.test_fft_music_automata import _Runtime

from structural_control import StructuralRuntimeCoordinator
from runtime_control import FftRuntimeController
from core.layer_plan import ActiveLayerPlan
from matrix_controller.runtime_transport import FrameBoundaryRuntimeBridge, RuntimeControlError

RATE = 44_100
SIGMA = 0.001
# White noise, in 1 Hz, against a full-scale sine.
DENSITY_DB = 10 * math.log10(SIGMA ** 2 / 0.5 / (RATE / 2))


def play(owner, blocks: int, seed: int = 2) -> None:
    for block in np.random.default_rng(seed).standard_normal((blocks, BLOCK, 1)).astype(np.float32) * SIGMA:
        owner._audio_callback(block, BLOCK, None, None)
        owner._process_latest_samples_once()


class ReadRoomTests(unittest.TestCase):
    def test_it_reads_the_same_noise_the_same_with_every_analysis(self) -> None:
        for launch in ({}, {"block_size": 2048}, {"block_size": 8192, "analysis_method": "per_frequency"}):
            with self.subTest(launch=launch):
                owner = processor(**launch)
                play(owner, 40)
                self.assertEqual(owner.read_room(), [])  # this read starts the meter
                play(owner, 340)
                room = owner.read_room()
                hertz = [hz for hz, _level in room]
                self.assertEqual(hertz, sorted(set(hertz)))
                self.assertLess(hertz[0], 60)
                self.assertGreater(hertz[-1], 18_000)
                for hz, level in room:
                    if hz > 300:
                        self.assertAlmostEqual(level, DENSITY_DB, delta=1.5, msg=f"{hz} Hz")

    def test_nothing_is_filled_for_it_while_nobody_reads(self) -> None:
        owner = processor()
        owner.read_room()
        token = owner._room._token
        play(owner, 4)
        transport = owner._projection_record(token).transport
        self.assertGreater(transport.published_sequence, 0)
        meter = owner._projection_record(token).meter
        meter._deadline = 0.0  # as two seconds later
        play(owner, 1)
        seen = transport.published_sequence
        play(owner, 8)
        self.assertEqual(transport.published_sequence, seen)
        owner.read_room()
        self.assertIs(owner._room._token, token)  # no second one


class NoiseOperationTests(unittest.TestCase):
    def coordinator(self, runtime, plan, **options) -> StructuralRuntimeCoordinator:
        return StructuralRuntimeCoordinator(
            controller=FftRuntimeController(run_id="1"), active_plan=ActiveLayerPlan(plan),
            initial_definition=runtime.document([runtime.bars]), capabilities=runtime.capabilities,
            compile_definition=lambda _definition: plan, bridge=FrameBoundaryRuntimeBridge(), **options)

    def test_one_read_has_the_room_and_every_layer_hidden_ones_too(self) -> None:
        runtime = _Runtime()
        bars = runtime.bars
        plan = runtime.commit([
            {**bars, "layer_id": "one"}, {**bars, "layer_id": "same"},
            {**bars, "layer_id": "hidden", "visible": False, "settings": {**bars["settings"], "min_freq": 300.0}},
        ])
        coordinator = self.coordinator(runtime, plan, audio=runtime.processor)
        coordinator.handle_runtime_operation("noise", {})
        sound = np.random.default_rng(1).standard_normal((40, 512)) * SIGMA
        for block in sound:
            runtime.feed(block)
        reply = coordinator.handle_runtime_operation("noise", {})
        self.assertEqual(set(reply["layers"]), {"one", "same", "hidden"})
        # They share a meter, which a second read would have found empty.
        self.assertEqual(reply["layers"]["one"], reply["layers"]["same"])
        for levels in reply["layers"].values():
            self.assertEqual(len(levels), 64)
            self.assertTrue(any(level is not None for level in levels))
        self.assertGreater(len(reply["room"]), 40)

    def test_without_a_processor_that_hears_the_room_it_is_unsupported(self) -> None:
        runtime = _Runtime()
        coordinator = self.coordinator(runtime, runtime.commit([runtime.bars]))
        with self.assertRaises(RuntimeControlError) as caught:
            coordinator.handle_runtime_operation("noise", {})
        self.assertEqual(caught.exception.code, "unsupported")


if __name__ == "__main__":
    unittest.main()
