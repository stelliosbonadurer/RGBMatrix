"""A bars layer's particles: settings, physics, per-frame cost, and layering."""

from __future__ import annotations

from pathlib import Path
import sys
import tracemalloc
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("particle tests require NumPy") from exc


ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_music_automata import RecordingCanvas, _Runtime  # noqa: E402
from core.layer_plan import (  # noqa: E402
    ActiveLayerPlan,
    LayerSettingsError,
    normalize_current_bars_settings,
)
from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
from core.particles import (  # noqa: E402
    PARTICLE_COUNT_MAX,
    PARTICLE_FIELDS,
    ParticleField,
)
from structural_control import StructuralValidationError  # noqa: E402


SIZE = 64
FPS = 80.0


def field(**changes) -> ParticleField:
    options = dict(count=1, gravity=4.0, kick=1.0, bounce=0.0, slide=0.0, scatter=0.0, seed=1)
    return ParticleField(**{**options, **changes})


def run(particles: ParticleField, bars, seconds: float, fps: float = FPS) -> None:
    """Step over ``bars`` (an array, or a function of the time since the start)."""
    start = particles.last_time or 0.0
    for frame in range(1, round(seconds * fps) + 1):
        elapsed = frame / fps
        particles.step(bars(elapsed) if callable(bars) else bars, start + elapsed)


def flat(level: float) -> np.ndarray:
    return np.full(SIZE, level, dtype=np.float32)


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = _Runtime().bars["settings"]

    def test_off_by_default_and_hidden_until_on(self) -> None:
        self.assertIs(self.settings["particles_enabled"], False)
        for item in PARTICLE_FIELDS[1:]:
            self.assertEqual(
                item["shown_when"], {"field": "particles_enabled", "values": [True]})

    def test_a_bad_value_names_its_field(self) -> None:
        for name, value in (
            ("particles_enabled", 1), ("particle_count", 0), ("particle_count", 129),
            ("particle_count", 4.0), ("particle_count", True), ("particle_color", "mauve"),
            ("particle_color", ["bar"]), ("particle_gravity", 0.0),
            ("particle_gravity", float("nan")), ("particle_bounce", 1.0),
            ("particle_kick", "1"), ("particle_respawn_seconds", -1),
        ):
            with self.subTest(name=name, value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_current_bars_settings(
                        {**self.settings, name: value}, DIRECT_OUTPUT_PATH)
                self.assertEqual(caught.exception.field, name)


class PhysicsTests(unittest.TestCase):
    def test_a_particle_falls_at_gravity_and_rests_on_the_bar(self) -> None:
        particles = field(gravity=1.0)
        particles.y[:] = 60.0
        run(particles, flat(0.0), 0.5)
        # 64 px/s² for 0.5 s is 8 px; the first step only starts the clock.
        self.assertAlmostEqual(60.0 - particles.y[0], 8.0, delta=0.5)
        run(particles, flat(0.25), 3.0)
        self.assertEqual(particles.y[0], 16.0)

    def test_the_fall_is_the_same_at_any_frame_rate(self) -> None:
        heights = []
        for fps in (40.0, 160.0):
            particles = field(gravity=1.0)
            particles.y[:] = 60.0
            run(particles, flat(0.0), 1.0, fps)
            heights.append(particles.y[0])
        self.assertAlmostEqual(*heights, delta=1.5)

    def test_a_rising_bar_throws_and_kick_sets_how_far(self) -> None:
        peaks = {}
        for kick in (0.0, 1.0, 1.5):
            particles = field(kick=kick, gravity=8.0)
            run(particles, flat(0.0), 2.0)
            self.assertEqual(particles.y[0], 0.0)
            start, top = particles.last_time, 0.0
            for frame in range(1, 81):
                # A bar that rises to 16 px over 0.1 s, then holds.
                elapsed = frame / FPS
                particles.step(flat(0.25 * min(elapsed / 0.1, 1.0)), start + elapsed)
                top = max(top, particles.y[0])
            peaks[kick] = top
        self.assertAlmostEqual(peaks[0.0], 16.0, delta=0.1)
        self.assertAlmostEqual(peaks[1.0], 16 + 160 ** 2 / (2 * 8 * 64), delta=4.0)
        self.assertGreater(peaks[1.5], peaks[1.0])

    def test_a_falling_bar_drops_its_particles_without_throwing(self) -> None:
        particles = field(count=20, scatter=2.0)
        run(particles, flat(0.5), 2.0)
        self.assertGreaterEqual(particles.y.min(), 32.0)
        before = particles.y.max()
        run(particles, lambda t: flat(0.5 - min(t, 0.5)), 2.0)
        self.assertLessEqual(particles.y.max(), before)
        self.assertEqual(particles.y.min(), 0.0)

    def test_bounce_keeps_some_speed(self) -> None:
        tops = []
        for bounce in (0.0, 0.8):
            particles = field(bounce=bounce)
            particles.y[:] = 60.0
            landed = top = 0.0
            for frame in range(1, 120):
                particles.step(flat(0.0), frame / FPS)
                landed = landed or particles.y[0] == 0.0
                if landed:
                    top = max(top, particles.y[0])
            tops.append(top)
        self.assertEqual(tops[0], 0.0)
        self.assertAlmostEqual(tops[1], 60 * 0.8 ** 2, delta=6.0)

    def test_particles_stack_one_to_a_pixel(self) -> None:
        particles = field(count=10)
        particles.x[:] = 20.5
        run(particles, flat(0.25), 3.0)
        self.assertEqual(sorted(particles.y.tolist()), [16.0 + rank for rank in range(10)])

    def test_slide_runs_downhill_and_levels_a_heap(self) -> None:
        # Two pixels a column from column 34 up; one-pixel steps would hold.
        slope = np.clip((np.arange(SIZE) - 34) / 32, 0.0, 1.0).astype(np.float32)
        for bars, slide in ((slope, 0.0), (slope, 1.0)):
            particles = field(count=8, slide=slide)
            particles.x[:] = 50.5
            run(particles, bars, 6.0)
            if slide:
                self.assertLess(particles.x.max(), 40.0)
            else:
                self.assertEqual(set(particles.x.tolist()), {50.5})
        heap = field(count=40, slide=1.0)
        heap.x[:] = 32.5
        run(heap, flat(0.0), 6.0)
        columns = heap.column
        self.assertLess(columns.min(), 28)
        self.assertGreater(columns.max(), 36)
        self.assertLess(np.bincount(columns).max(), 8)

    def test_a_tall_bar_is_a_wall(self) -> None:
        bars = flat(0.0)
        bars[30] = 0.9
        particles = field(bounce=0.5)
        particles.x[:], particles.y[:] = 20.5, 0.0
        for frame in range(1, 200):
            particles.vx[:] = np.abs(particles.vx) + 1.0
            particles.step(bars, frame / FPS)
            self.assertLess(particles.x[0], 30.0)

    def test_everything_stays_on_the_panel_above_the_bars(self) -> None:
        rng = np.random.default_rng(3)
        particles = field(count=PARTICLE_COUNT_MAX, kick=4.0, bounce=0.95, slide=4.0,
                          scatter=2.0, respawn_seconds=0.5)
        now = 0.0
        for frame in range(1500):
            now += rng.choice([0.0, 0.005, 0.0125, 0.05, 0.4])
            bars = (rng.random(SIZE) * 1.6).astype(np.float32)
            if frame % 50 == 0:
                bars[5] = np.nan
            particles.step(bars, now)
            self.assertTrue(np.isfinite(particles.y).all() and np.isfinite(particles.x).all())
            self.assertGreaterEqual(particles.x.min(), 0.0)
            self.assertLess(particles.x.max(), SIZE)
            self.assertLessEqual(particles.y.max(), SIZE - 1)
            self.assertGreaterEqual(particles.y.min(), 0.0)
            np.testing.assert_array_equal(particles.column, particles.x.astype(int))

    def test_a_long_gap_throws_nothing(self) -> None:
        particles = field(kick=4.0)
        run(particles, flat(0.0), 2.0)
        particles.step(flat(0.5), particles.last_time + 5.0)  # hidden, then shown
        self.assertEqual((particles.y[0], particles.vy[0]), (32.0, 0.0))

    def test_respawn_drops_the_still_ones_over_a_bar_that_is_up(self) -> None:
        bars = flat(0.0)
        bars[10:14] = 0.5
        for seconds, moved in ((0.0, False), (1.0, True)):
            particles = field(count=8, respawn_seconds=seconds)
            particles.x[:] = np.arange(8) + 40.5
            run(particles, bars, 4.0)
            above = (particles.column >= 10) & (particles.column < 14)
            self.assertEqual(bool(above.all()), moved)
        quiet = field(count=8, respawn_seconds=1.0)
        run(quiet, flat(0.0), 6.0)
        settled = quiet.y.copy()
        run(quiet, flat(0.0), 2.0)
        np.testing.assert_array_equal(quiet.y, settled)

    def test_a_step_allocates_no_arrays(self) -> None:
        # NumPy's own fixed call overhead shows up in any trace, so compare 16
        # particles with 128, stage by stage: one array of them would add 896 bytes.
        def peak(call) -> int:
            call()
            tracemalloc.start()
            try:
                call()
                before = tracemalloc.get_traced_memory()[0]
                tracemalloc.reset_peak()
                call()
                return tracemalloc.get_traced_memory()[1] - before
            finally:
                tracemalloc.stop()

        bars = np.random.default_rng(1).random(SIZE).astype(np.float32)
        costs = []
        for count in (16, PARTICLE_COUNT_MAX):
            particles = field(count=count, slide=1.0, scatter=1.0, respawn_seconds=0.1)
            run(particles, bars, 0.5)
            costs.append([
                peak(lambda: particles._read_bars(bars, 0.01)),
                peak(lambda: particles._move(0.01)),
                peak(particles._rank_columns),
                peak(particles._land),
                peak(lambda: particles._slide(0.01)),
                peak(lambda: particles._respawn(0.01)),
            ])
        for few, most in zip(*costs):
            self.assertLess(most - few, 512, costs)


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.runtime.bars["settings"]["overflow"] = False
        time = np.arange(512) / 44_100
        self.tone = 0.5 * np.sin(2 * np.pi * 440 * time)

    def layer(self, layer_id: str = "particles", **changes) -> dict:
        settings = {**self.runtime.bars["settings"], "particles_enabled": True, **changes}
        return {**self.runtime.bars, "layer_id": layer_id, "settings": settings}

    def play(self, plan, frames: int = 40) -> None:
        for _ in range(frames):
            self.runtime.clock.now += 1 / FPS
            self.runtime.feed(self.tone)
            plan.prepare_frame()

    def test_particles_draw_over_unchanged_bars_and_share_the_projection(self) -> None:
        plan = self.runtime.commit([self.runtime.bars, self.layer()])
        first, second = plan.layers
        self.assertIsNone(first.presentation_state.particles)
        self.assertIs(first.analyzer, second.analyzer)
        self.play(plan)
        np.testing.assert_array_equal(first.smoothed_bars(), second.smoothed_bars())
        self.assertGreater(second.smoothed_bars().max(), 0.1)
        expected, canvas = RecordingCanvas(), RecordingCanvas()
        first.draw(expected)
        second.draw(canvas)
        particles = second.presentation_state.particles
        cells = {(x, SIZE - 1 - int(y)) for x, y in zip(particles.column.tolist(), particles.y)}
        self.assertEqual({canvas.pixels[cell] for cell in cells}, {(255, 255, 255)})
        self.assertEqual(
            {cell: color for cell, color in canvas.pixels.items() if cell not in cells},
            {cell: color for cell, color in expected.pixels.items() if cell not in cells},
        )

    def test_bars_off_leaves_only_the_particles(self) -> None:
        plan = self.runtime.commit([self.layer(bars=False, particle_count=5, brightness=0.5)])
        self.play(plan)
        canvas = RecordingCanvas()
        plan.draw_frame(canvas)
        self.assertLessEqual(len(canvas.pixels), 5)
        self.assertEqual(set(canvas.pixels.values()), {(127, 127, 127)})

    def test_an_update_keeps_the_particles(self) -> None:
        plan = self.runtime.commit([self.layer(particle_count=20)])
        active = ActiveLayerPlan(plan)
        self.play(plan)
        old = plan.layers[0].presentation_state.particles
        for count in (30, 10):
            changed = self.runtime.commit([self.layer(particle_count=count, theme="warm")])
            active.stage(changed)
            active.begin_frame()
            new = changed.layers[0].presentation_state
            shared = min(count, 20)
            np.testing.assert_array_equal(new.particles.x[:shared], old.x[:shared])
            np.testing.assert_array_equal(new.particles.vy[:shared], old.vy[:shared])
            np.testing.assert_array_equal(new.smoothed_bars(), plan.layers[0].smoothed_bars())
            active = ActiveLayerPlan(plan)

    def test_structure_errors(self) -> None:
        with self.assertRaises(StructuralValidationError) as caught:
            self.runtime.document([self.layer(particle_kick=9)])
        self.assertEqual(caught.exception.path, "structure.layers[0].settings.particle_kick")
        with self.assertRaises(StructuralValidationError) as caught:
            allowed = {"theme": "ocean", "gradient": False, "overflow": True}
            self.runtime.document([self.layer(**allowed)], backend=PILLOW_BULK_OUTPUT_PATH)
        self.assertEqual(
            caught.exception.path, "structure.layers[0].settings.particles_enabled")


if __name__ == "__main__":
    unittest.main()
