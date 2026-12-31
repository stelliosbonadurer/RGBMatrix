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
    ParticlePool,
    _SLOTS,
)
from core.runtime_graph import MAX_RUNTIME_LAYERS  # noqa: E402
from structural_control import (  # noqa: E402
    StructuralValidationError,
    launch_theme_fallbacks,
)
from themes import get_theme  # noqa: E402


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


def rise(particles: ParticleField, low: float, high: float) -> None:
    """A bar that waits at ``low``, then rises to ``high`` over 0.1 s."""
    run(particles, flat(low), 0.1)
    run(particles, lambda t: flat(low + (high - low) * min(t / 0.1, 1.0)), 0.125)


def drawn(particles: ParticleField) -> dict:
    canvas = RecordingCanvas()
    particles.draw(canvas, get_theme("ocean"), "white")
    return canvas.pixels


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = _Runtime().bars["settings"]

    def test_off_by_default_and_hidden_until_on(self) -> None:
        self.assertIs(self.settings["particles_enabled"], False)
        for item in PARTICLE_FIELDS[1:]:
            above = "particle_color" if item["name"] == "particle_theme" else "particles_enabled"
            self.assertEqual(item["shown_when"]["field"], above)

    def test_a_bad_value_names_its_field(self) -> None:
        for name, value in (
            ("particles_enabled", 1), ("particle_count", 0), ("particle_count", 129),
            ("particle_radius", 0), ("particle_radius", 16), ("particle_radius", 2.0),
            ("particle_count", 4.0), ("particle_count", True), ("particle_color", "mauve"),
            ("particle_color", ["bar"]), ("particle_theme", "nope"), ("particle_theme", ["warm"]), ("particle_gravity", 0.0),
            ("particle_gravity", float("nan")), ("particle_bounce", 1.0),
            ("particle_kick", "1"), ("particle_interact", 0), ("particle_fade_seconds", -1),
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
                          scatter=2.0, fade_seconds=0.2)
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
            self.assertLessEqual(particles.y.max(), 3 * SIZE)
            self.assertGreaterEqual(particles.y.min(), 0.0)
            np.testing.assert_array_equal(particles.column, particles.x.astype(int))

    def test_a_throw_goes_out_over_the_top_and_comes_back(self) -> None:
        for radius, pooled in ((1, False), (1, True), (5, False), (5, True)):
            with self.subTest(radius=radius, pooled=pooled):
                particles = field(count=2, radius=radius, kick=4.0, gravity=2.0)
                if pooled:
                    crowd(particles)
                run(particles, flat(0.0), 3.0)
                rise(particles, 0.0, 0.5)
                run(particles, flat(0.5), 0.3)
                self.assertGreater(particles.y.min(), SIZE)
                self.assertEqual(drawn(particles), {})
                run(particles, flat(0.5), 5.0)
                self.assertEqual(particles.y.min(), 32.0)
                self.assertTrue(drawn(particles))

    def test_a_long_gap_throws_nothing(self) -> None:
        particles = field(kick=4.0)
        run(particles, flat(0.0), 2.0)
        particles.step(flat(0.5), particles.last_time + 5.0)  # hidden, then shown
        self.assertEqual((particles.y[0], particles.vy[0]), (32.0, 0.0))

    def test_settled_particles_fade_out_and_the_next_rise_throws_them_from_home(self) -> None:
        particles = field(count=8, gravity=8.0, kick=0.5, fade_seconds=1.0)
        self.assertEqual(drawn(particles), {})  # nothing falls in at the start
        rise(particles, 0.0, 0.5)
        self.assertEqual(len(drawn(particles)), 8)
        self.assertGreater(particles.y.min(), 32.0)
        particles.x[:] = 60.5
        shades = []
        for _ in range(round(3 * FPS)):
            run(particles, flat(0.5), 1 / FPS)
            shades.append(max((max(color) for color in drawn(particles).values()), default=0))
        self.assertEqual(shades[-1], 0)
        self.assertTrue(any(0 < shade < 255 for shade in shades))  # dims, not just gone
        self.assertEqual(shades, sorted(shades, reverse=True))
        np.testing.assert_allclose(particles.x, np.arange(8) * 8 + 4.5)
        rise(particles, 0.5, 0.75)
        self.assertEqual({x for x, _ in drawn(particles)}, {n * 8 + 4 for n in range(8)})
        self.assertEqual({max(color) for color in drawn(particles).values()}, {255})

    def test_flicker_and_falling_bars_leave_them_hidden(self) -> None:
        particles = field(count=8, fade_seconds=1.0)
        run(particles, lambda t: flat(0.5 + (round(t * FPS) % 2) * 2 / SIZE), 3.0)
        self.assertEqual(drawn(particles), {})
        rise(particles, 0.5, 0.75)  # and the ones in view still settle on it
        self.assertEqual(len(drawn(particles)), 8)
        run(particles, lambda t: flat(0.75 + (round(t * FPS) % 2) * 2 / SIZE), 4.0)
        self.assertEqual(drawn(particles), {})
        run(particles, lambda t: flat(max(0.75 - t, 0.0)), 1.0)
        self.assertEqual(drawn(particles), {})

    def test_hidden_particles_hold_nothing_up(self) -> None:
        for pooled in (False, True):
            with self.subTest(pooled=pooled):
                particles = field(count=8, fade_seconds=1.0)
                if pooled:
                    crowd(particles)
                particles.hidden[0], particles.light[0], particles.idle[0] = False, 1.0, 0.0
                particles.awake = True
                particles.x[:], particles.home[:], particles._home_column[:] = 20.5, 20.5, 20
                particles.y[:] = 0.0
                particles.y[0] = 5.0
                run(particles, flat(0.0), 0.8)
                self.assertEqual(particles.y[0], 0.0)

    def test_with_fading_off_they_stay_where_they_settle(self) -> None:
        particles = field(count=8)
        particles.x[:] = np.arange(8) + 40.5
        run(particles, flat(0.0), 5.0)
        np.testing.assert_array_equal(particles.x, np.arange(8) + 40.5)
        self.assertEqual(len(drawn(particles)), 8)

    def test_turning_fading_off_brings_the_hidden_ones_back(self) -> None:
        particles, always = field(count=8, fade_seconds=1.0), field(count=8)
        run(particles, flat(0.0), 1.0)
        always.adopt(particles)
        run(always, flat(0.0), 1.0)
        self.assertEqual(len(drawn(always)), 8)

    def test_bars_that_stop_moving_are_soon_clear_of_particles(self) -> None:
        # Audio that stops arriving freezes the bars at their last heights.
        for count, layers, fps in ((48, 1, 80.0), (128, 1, 25.0), (64, 3, 80.0), (128, 3, 25.0)):
            with self.subTest(count=count, layers=layers, fps=fps):
                rng = np.random.default_rng(count)
                fields = [field(count=count, kick=0.6, bounce=0.1, slide=1.0, scatter=0.4,
                                gravity=3.0, fade_seconds=1.0, seed=n) for n in range(layers)]
                if layers > 1:
                    crowd(*fields)
                now, shown = 0.0, 0
                for frame in range(round(13 * fps)):
                    now += 1 / fps
                    if frame < 3 * fps:
                        bars = [rng.random(SIZE).astype(np.float32) for _ in fields]
                    for item, level in zip(fields, bars):
                        item.step(level, now)
                    shown = max(shown, sum(len(drawn(item)) for item in fields))
                self.assertGreater(shown, count / 2)
                self.assertEqual([drawn(item) for item in fields], [{}] * layers)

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
            particles = field(count=count, slide=1.0, scatter=1.0, fade_seconds=0.2)
            run(particles, bars, 0.5)
            costs.append([
                peak(lambda: particles._read_bars(bars, 0.01)),
                peak(lambda: particles._move(0.01)),
                peak(particles._stand),
                peak(particles._react),
                peak(lambda: particles._slide(0.01)),
                peak(lambda: particles._wake(0.01)),
                peak(lambda: particles._fade(0.01)),
            ])
        for few, most in zip(*costs):
            self.assertLess(most - few, 512, costs)


def crowd(*fields: ParticleField) -> tuple[ParticleField, ...]:
    pool = ParticlePool()
    for item in fields:
        pool.add(item)
    return fields


def run_all(fields, bars, seconds: float) -> None:
    start = fields[0].last_time or 0.0
    for frame in range(1, round(seconds * FPS) + 1):
        for item, level in zip(fields, bars):
            item.step(level, start + frame / FPS)


class InteractionTests(unittest.TestCase):
    def test_two_layers_stack_on_each_other_only_when_interacting(self) -> None:
        for interacting in (False, True):
            fields = (field(count=5), field(count=5, seed=2))
            if interacting:
                crowd(*fields)
            for item in fields:
                item.x[:] = 20.5
            run_all(fields, (flat(0.25), flat(0.25)), 3.0)
            heights = sorted(np.concatenate([item.y for item in fields]).tolist())
            expected = range(10) if interacting else sorted([*range(5), *range(5)])
            np.testing.assert_allclose(heights, [16.0 + rank for rank in expected], atol=0.01)

    def test_another_layers_bars_never_hold_or_throw(self) -> None:
        low, high = crowd(field(count=4), field(count=4, seed=2))
        low.x[:], high.x[:] = np.arange(4) + 10.5, np.arange(4) + 40.5
        run_all((low, high), (flat(0.1), flat(0.8)), 3.0)
        self.assertEqual(set(low.y.tolist()), {6.0})
        self.assertEqual(set(high.y.tolist()), {51.0})
        # A throw of the other layer's bar, under these ones' columns too.
        for frame in range(1, 40):
            now = low.last_time + 1 / FPS
            low.step(flat(0.1), now)
            high.step(flat(min(0.8 + frame * 0.05, 1.0)), now)
            self.assertEqual(set(low.y.tolist()), {6.0})

    def test_a_thrown_particle_throws_the_one_resting_on_it(self) -> None:
        lower, upper = crowd(field(gravity=8.0), field(gravity=8.0, seed=2))
        lower.x[:] = upper.x[:] = 20.5
        lower.y[:], upper.y[:] = 0.0, 5.0
        run_all((lower, upper), (flat(0.0), flat(0.0)), 1.0)
        self.assertEqual((lower.y[0], upper.y[0]), (0.0, 1.0))
        start, top = lower.last_time, 0.0
        for frame in range(1, 60):
            elapsed = frame / FPS
            lower.step(flat(0.25 * min(elapsed / 0.1, 1.0)), start + elapsed)
            upper.step(flat(0.0), start + elapsed)  # its own bar stays down
            top = max(top, upper.y[0])
        self.assertGreater(top, 25.0)

    def test_particles_meeting_in_the_air_trade_speed(self) -> None:
        for axis, start, speed, seconds in (
            ("y", (20.0, 40.0), 200.0, 0.125), ("x", (20.5, 40.5), 60.0, 0.25),
        ):
            for bounce in (0.0, 0.9):
                with self.subTest(axis=axis, bounce=bounce):
                    pair = crowd(*(field(gravity=0.0001, bounce=bounce, seed=n) for n in (1, 2)))
                    for item, place, sign in zip(pair, start, (1, -1)):
                        item.x[:], item.y[:] = 20.5, 30.0
                        getattr(item, axis)[:] = place
                        item.column[:] = item.x.astype(int)
                        getattr(item, "v" + axis)[:] = sign * speed
                    run_all(pair, (flat(0.0), flat(0.0)), seconds)
                    first, second = (getattr(item, "v" + axis)[0] for item in pair)
                    self.assertAlmostEqual(first + second, 0.0, delta=0.5)  # momentum
                    self.assertLessEqual(first, 0.5)
                    self.assertAlmostEqual(second - first, 2 * speed * bounce, delta=speed * 0.3)
                    places = [getattr(item, axis)[0] for item in pair]
                    self.assertLess(places[0], places[1])  # never through each other

    def test_a_full_crowd_stays_sound(self) -> None:
        rng = np.random.default_rng(5)
        fields = crowd(*(field(count=PARTICLE_COUNT_MAX, kick=3.0, bounce=0.9, slide=2.0,
                               scatter=2.0, fade_seconds=0.2, seed=n)
                         for n in range(MAX_RUNTIME_LAYERS)))
        self.assertEqual(_SLOTS, MAX_RUNTIME_LAYERS * PARTICLE_COUNT_MAX)
        now = 0.0
        for frame in range(400):
            now += rng.choice([0.0, 0.0125, 0.05, 0.4])
            for item in fields:
                item.step((rng.random(SIZE) * 1.3).astype(np.float32), now)
            for item in fields:
                self.assertTrue(np.isfinite(item.y).all() and np.isfinite(item.vy).all())
                self.assertTrue(((item.x >= 0) & (item.x < SIZE)).all())
                self.assertTrue(((item.y >= 0) & (item.y <= 3 * SIZE)).all())

    def test_a_frame_that_ends_early_does_not_stall_the_crowd(self) -> None:
        first, second = crowd(field(), field(seed=2))
        first.step(flat(0.0), 0.0)  # and the second is never reached
        first.x[:], second.x[:] = 10.5, 30.5
        run_all((first, second), (flat(0.25), flat(0.25)), 2.0)
        self.assertEqual((first.y[0], second.y[0]), (16.0, 16.0))

    def test_the_pool_allocates_no_arrays(self) -> None:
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

        costs = []
        for count in (16, PARTICLE_COUNT_MAX):
            fields = crowd(*(field(count=count, seed=n) for n in range(4)))
            run_all(fields, [flat(0.2)] * 4, 0.2)
            pool = fields[0].pool
            costs.append([peak(pool._stand), peak(lambda: pool._meet(0.01, vertical=True)),
                          peak(lambda: pool._meet(0.01, vertical=False))])
        for few, most in zip(*costs):
            self.assertLess(most - few, 1024, costs)  # one array would add 3584


def closest(fields) -> float:
    """The least room between two balls in view, in pixels; below 0 they overlap."""
    balls = [(x, y + item.radius, item.radius) for item in fields
             for x, y, hidden in zip(item.column.tolist(), item.y.tolist(), item.hidden) if not hidden]
    return min(np.hypot(a[0] - b[0], a[1] - b[1]) - (a[2] + b[2] - 1)
               for index, a in enumerate(balls) for b in balls[:index])


class BallTests(unittest.TestCase):
    """particle_radius above 1."""

    def test_each_radius_draws_a_round_ball(self) -> None:
        for radius, rows in ((1, [1]), (2, [1, 3, 1]), (3, [3, 5, 5, 5, 3]), (4, [3, 5, 7, 7, 7, 5, 3])):
            ball = field(radius=radius)
            ball.x[:], ball.y[:] = 20.5, 10.0
            ball.column[:] = 20
            pixels = drawn(ball)
            widths = [sum(y == row for _, y in pixels) for row in sorted({y for _, y in pixels})]
            self.assertEqual(widths, rows)
            self.assertEqual(max(y for _, y in pixels), SIZE - 1 - 10)

    def test_a_ball_rests_across_the_bars_without_touching_them(self) -> None:
        rng = np.random.default_rng(2)
        for radius in (2, 3, 4, 9, 15):
            for _ in range(20):
                bars = rng.integers(0, 40, SIZE).astype(np.float32) / SIZE
                ball = field(radius=radius)
                ball.x[:] = rng.integers(radius - 1, SIZE - radius + 1) + 0.5
                run(ball, bars, 3.0)
                gaps = [SIZE - 1 - y - round(bars[x] * SIZE) for x, y in drawn(ball)]
                self.assertEqual(min(gaps), 0)

    def test_balls_pile_up_without_overlapping(self) -> None:
        for radius in (2, 3, 4, 9, 15):
            with self.subTest(radius=radius):
                balls = field(count=24 if radius < 9 else 5, radius=radius, slide=1.0, gravity=3.0)
                run(balls, flat(0.1), 8.0)
                self.assertGreater(closest([balls]), -0.75)
                self.assertGreaterEqual(balls.y.min(), 6.0)

    def test_a_tower_topples_and_a_lone_ball_stays(self) -> None:
        balls = field(count=6, radius=3, slide=1.0)
        balls.x[:] = 32.5
        run(balls, flat(0.0), 5.0)
        self.assertLess(balls.y.max(), 10.0)
        lone = field(radius=3, slide=1.0)
        start = lone.x[0]
        run(lone, flat(0.3), 3.0)
        self.assertEqual(lone.x[0], start)

    def test_a_ball_falls_only_into_a_hole_it_fits(self) -> None:
        for radius in (3, 6, 15):
            across = 2 * radius - 1
            for hole in (across - 1, across):
                with self.subTest(radius=radius, hole=hole):
                    bars = flat(0.5)
                    bars[32 - hole // 2:32 - hole // 2 + hole] = 0.0
                    ball = field(radius=radius, slide=1.0)
                    ball.x[:] = 32 - hole // 2 + radius - 0.5
                    run(ball, bars, 4.0)
                    if hole == across:
                        self.assertEqual(ball.y[0], 0.0)
                    else:
                        self.assertGreater(ball.y[0], 32.0 - radius)

    def test_a_ball_held_by_two_bars_stays_though_it_is_lower_farther_on(self) -> None:
        bars = flat(0.1)
        bars[[29, 35]] = 0.5
        ball = field(radius=5, slide=4.0)
        ball.x[:] = 32.5
        run(ball, bars, 5.0)
        self.assertEqual(ball.column[0], 32)
        self.assertGreater(ball.y[0], 28.0)
        bars[35] = 0.1  # with one of them gone there is nothing on that side
        run(ball, bars, 3.0)
        self.assertLess(ball.y[0], 10.0)

    def test_a_rising_bar_throws_the_pile(self) -> None:
        balls = field(count=2, radius=3, gravity=8.0)
        balls.x[:] = 32.5
        run(balls, flat(0.0), 2.0)
        np.testing.assert_allclose(sorted(balls.y), [0.0, 5.0], atol=0.01)
        rise(balls, 0.0, 0.25)
        self.assertGreater(balls.y.min(), 18.0)

    def test_interacting_layers_of_two_radii_pile_and_collide(self) -> None:
        small, large = crowd(field(count=10, slide=1.0), field(count=10, radius=4, slide=1.0, seed=2))
        run_all((small, large), (flat(0.1), flat(0.1)), 8.0)
        self.assertGreater(closest([small, large]), -0.75)
        pair = crowd(*(field(gravity=0.0001, bounce=0.9, radius=3, seed=n) for n in (1, 2)))
        for ball, place, sign in zip(pair, (15.5, 45.5), (1, -1)):
            ball.x[:], ball.y[:], ball.column[:], ball.vx[:] = place, 30.0, int(place), sign * 50.0
        run_all(pair, (flat(0.0), flat(0.0)), 0.6)
        self.assertLess(pair[0].vx[0], -20.0)
        self.assertGreater(pair[1].vx[0], 20.0)

    def test_everything_stays_whole_on_the_panel(self) -> None:
        rng = np.random.default_rng(7)
        for pooled in (False, True):
            fields = [field(count=40, radius=n, kick=4.0, bounce=0.95, slide=4.0, scatter=2.0,
                            fade_seconds=0.2, seed=n) for n in (1, 2, 4, 15)]
            if pooled:
                crowd(*fields)
            now = 0.0
            for frame in range(300):
                now += rng.choice([0.0, 0.0125, 0.05, 0.4])
                for item in fields:
                    item.step((rng.random(SIZE) * 1.3).astype(np.float32), now)
                for item in fields:
                    edge = item.radius - 1
                    self.assertTrue((item.column >= edge).all() and (item.column < SIZE - edge).all())
                    self.assertTrue((item.y >= 0).all() and (item.y <= 3 * SIZE).all())
                    self.assertTrue(np.isfinite(item.vy).all() and np.isfinite(item.vx).all())

    def test_a_new_radius_keeps_the_balls_on_the_panel(self) -> None:
        old = field(count=20, fade_seconds=0.0)
        run(old, flat(0.2), 2.0)
        old.x[:2] = 0.1, 63.9
        new = field(count=20, radius=4)
        new.adopt(old)
        self.assertTrue((new.column >= 3).all() and (new.column <= 60).all())
        run(new, flat(0.2), 0.5)
        self.assertGreaterEqual(new.y.min(), 12.0)


class UnusedPhysicsTests(unittest.TestCase):
    """Physics nobody would see is not run."""

    def calls(self, fields, bars, pool=None) -> list[str]:
        """The stages one more step of ``fields`` runs."""
        ran = []
        for owner, names in [*((item, ("_move", "_stand", "_react", "_settle")) for item in fields),
                             *([(pool, ("_stand", "_meet"))] if pool else [])]:
            for name in names:
                def spy(*args, _real=getattr(owner, name), _name=name, _pool=owner is pool, **kw):
                    ran.append(("pool" if _pool else "") + _name)
                    return _real(*args, **kw)
                setattr(owner, name, spy)
        run_all(fields, [bars] * len(fields), 1 / FPS)
        for owner in (*fields, *([pool] if pool else [])):
            for name in ("_move", "_stand", "_react", "_settle", "_meet"):
                vars(owner).pop(name, None)
        return ran

    def test_a_layer_with_all_its_particles_hidden_moves_nothing_until_a_bar_rises(self) -> None:
        for pooled in (False, True):
            with self.subTest(pooled=pooled):
                fields = tuple(field(count=8, fade_seconds=1.0, seed=n) for n in range(2))
                pool = crowd(*fields)[0].pool if pooled else None
                run_all(fields, [flat(0.2)] * 2, 1.0)
                self.assertEqual(self.calls(fields, flat(0.2), pool), [])
                self.assertIn("_move", self.calls(fields, flat(0.6), pool))
                self.assertEqual([len(drawn(item)) for item in fields], [8, 8])

    def test_a_hidden_layer_costs_the_ones_it_interacts_with_nothing(self) -> None:
        fields = tuple(field(count=8, fade_seconds=fade, seed=1) for fade in (1.0, 0.0))
        pool = crowd(*fields)[0].pool
        alone = field(count=8, seed=1)
        run_all(fields, [flat(0.0)] * 2, 0.5)
        run(alone, flat(0.0), 0.5)
        np.testing.assert_allclose(fields[1].y, alone.y)
        self.assertEqual(self.calls(fields, flat(0.0), pool).count("_react"), 1)

    def test_a_lone_particle_never_looks_for_one_to_meet(self) -> None:
        only = crowd(field())
        run_all(only, [flat(0.0)], 0.1)
        self.assertNotIn("pool_meet", self.calls(only, flat(0.0), only[0].pool))


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.runtime.bars["settings"]["overflow"] = False
        time = np.arange(512) / 44_100
        self.tone = 0.5 * np.sin(2 * np.pi * 440 * time)

    def layer(self, layer_id: str = "particles", **changes) -> dict:
        settings = {**self.runtime.bars["settings"], "particles_enabled": True,
                    "particle_fade_seconds": 0.0, **changes}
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
        self.assertFalse(particles.hidden.any())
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

    def test_particles_take_their_own_theme_by_height(self) -> None:
        for color, expected in (("theme", "warm"), ("bar", "ocean")):
            plan = self.runtime.commit([self.layer(
                bars=False, particle_color=color, particle_theme="warm", brightness=0.5)])
            self.play(plan)
            canvas = RecordingCanvas()
            plan.draw_frame(canvas)
            theme = get_theme(expected, brightness_boost=0.5)
            self.assertTrue(canvas.pixels)
            for (x, y), pixel in canvas.pixels.items():
                self.assertEqual(pixel, theme.get_color((SIZE - 1 - y) / SIZE, x / SIZE))

    def test_an_unregistered_custom_particle_theme_falls_back_at_launch(self) -> None:
        layer = self.layer(theme="my_gone", particle_theme="my_lost")
        fixed, notes = launch_theme_fallbacks({"output_backend": "direct", "layers": [layer]})
        self.assertEqual([(note["path"], note["theme"]) for note in notes], [
            ("structure.layers[0].settings.theme", "my_gone"),
            ("structure.layers[0].settings.particle_theme", "my_lost"),
        ])
        settings = fixed["layers"][0]["settings"]
        self.assertEqual((settings["theme"], settings["particle_theme"]), ("ocean", "ocean"))
        self.assertEqual(layer["settings"]["particle_theme"], "my_lost")
        self.runtime.document(fixed["layers"])

    def test_only_visible_layers_with_the_option_share_a_pool(self) -> None:
        layers = [
            self.layer("a", particle_interact=True), self.layer("b", particle_interact=True),
            self.layer("c"),
            {**self.layer("d", particle_interact=True), "visible": False},
            self.layer("e", particle_interact=True, particles_enabled=False),
        ]
        plan = self.runtime.commit(layers)
        a, b, c, d, _e = (item.presentation_state.particles for item in plan.layers)
        self.assertEqual(a.pool.members, (a, b))
        self.assertIs(b.pool, a.pool)
        self.assertIsNone(c.pool)
        self.assertIsNone(d.pool)
        before = a.y.copy()
        self.play(plan)
        self.assertFalse(np.array_equal(a.y, before))
        self.assertIsNot(self.runtime.commit(layers).layers[0].presentation_state.particles.pool,
                         a.pool)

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
