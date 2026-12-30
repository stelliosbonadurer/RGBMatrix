"""The adaptive pause, against a simulated panel that refreshes every 7.3 ms."""

from __future__ import annotations

import math
import unittest

from tests import test_fft_music_automata as _paths  # noqa: F401  (stand-ins and sys.path)
from core.pacing import (
    ADAPTIVE_PACING,
    FASTER_FRAMES,
    FIXED_PACING,
    MIN_PAUSE_SECONDS,
    AdaptivePacer,
    PacingError,
    resolve_pacing,
)

REFRESH = 0.0073
FIXED = 0.005


class Panel:
    """A clock that work, pauses and swaps move; a swap returns at the next refresh."""

    def __init__(self, refresh: float = REFRESH) -> None:
        self.now = 0.0
        self.refresh = refresh
        self.ticks = 0
        self.pauses: list[float] = []
        self.pacer = AdaptivePacer(FIXED, clock=lambda: self.now, sleep=self.sleep)

    def sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.now += seconds

    def swap(self) -> None:
        self.ticks = math.floor(self.now / self.refresh + 1e-6) + 1
        self.now = self.ticks * self.refresh

    def frame(self, work: float) -> int:
        """Run one frame; how many refreshes it took."""
        before = self.ticks
        self.now += work
        self.pacer.drawn()
        self.swap()
        self.pacer.swapped()
        self.pacer.pause()
        return self.ticks - before

    def frames(self, work: float, count: int) -> list[int]:
        return [self.frame(work) for _ in range(count)]


def measured(refresh: float = REFRESH) -> Panel:
    panel = Panel(refresh)
    panel.pacer.measure(panel.swap)
    return panel


class AdaptivePacerTests(unittest.TestCase):
    def test_it_finds_the_refresh(self):
        self.assertAlmostEqual(measured().pacer.refresh, REFRESH, places=6)

    def test_a_frame_that_just_missed_with_the_fixed_pause_makes_its_refresh(self):
        work = 0.0026
        self.assertGreater(work + FIXED, REFRESH)
        panel = measured()
        self.assertEqual(set(panel.frames(work, 200)[2:]), {1})
        # All the time left but the 1 ms margin goes to the audio threads.
        self.assertAlmostEqual(panel.pauses[-1], REFRESH - work - 0.001, places=5)

    def test_a_slow_frame_takes_two_refreshes_and_pauses_for_the_rest(self):
        panel = measured()
        self.assertEqual(set(panel.frames(0.0070, 200)[20:]), {2})
        self.assertAlmostEqual(panel.pauses[-1], 2 * REFRESH - 0.0070 - 0.001, places=5)

    def test_the_audio_threads_always_get_the_least_pause(self):
        for work in (0.0001, 0.0052, 0.0054, 0.0072, 0.013, 0.05):
            with self.subTest(work=work):
                panel = measured()
                panel.frames(work, 100)
                self.assertGreaterEqual(min(panel.pauses), MIN_PAUSE_SECONDS)

    def test_one_long_frame_does_not_slow_the_next_ones(self):
        panel = measured()
        panel.frames(0.0026, 100)
        self.assertGreater(panel.frame(0.015), 1)
        self.assertEqual(set(panel.frames(0.0026, 60)), {1})

    def test_a_cluster_of_long_frames_costs_only_those_frames(self):
        # Ten frames of 9 ms and up in a scene of 7.9 ms, some waking 4 ms late: on the
        # Pi, clusters like this held f83f5b9 at three refreshes for up to 87 frames.
        panel = measured()
        self.assertEqual(set(panel.frames(0.0079, 100)[20:]), {2})
        panel.frames(0.0135, 10)
        self.assertEqual(set(panel.frames(0.0079, 60)), {2})

    def test_work_that_stays_long_takes_another_refresh(self):
        panel = measured()
        panel.frames(0.0079, 100)
        self.assertEqual(set(panel.frames(0.0140, 100)[20:]), {3})

    def test_it_speeds_up_again_only_after_a_run_of_roomy_frames(self):
        panel = measured()
        panel.frames(0.0070, 60)
        taken = panel.frames(0.0026, FASTER_FRAMES + 60)
        self.assertEqual(set(taken[:FASTER_FRAMES]), {2})
        self.assertEqual(set(taken[-20:]), {1})
        self.assertEqual(sum(a != b for a, b in zip(taken, taken[1:])), 1)

    def test_a_refresh_that_drifts_is_followed(self):
        panel = measured()
        panel.frames(0.0026, 50)
        panel.now = 0.0
        panel.ticks = 0
        panel.refresh = REFRESH * 1.03
        panel.pacer._tick = 0.0
        panel.frames(0.0026, 300)
        self.assertAlmostEqual(panel.pacer.refresh, REFRESH * 1.03, places=5)

    def test_without_a_steady_refresh_it_keeps_the_fixed_pause(self):
        for refresh in (0.0002, 0.1):
            with self.subTest(refresh=refresh):
                panel = measured(refresh)
                self.assertEqual(panel.pacer.refresh, 0.0)
                panel.frames(0.0026, 20)
                self.assertEqual(set(panel.pauses), {FIXED})


class ResolvePacingTests(unittest.TestCase):
    def test_adaptive_is_the_default(self):
        self.assertEqual(resolve_pacing(None), ADAPTIVE_PACING)
        self.assertEqual(resolve_pacing(""), ADAPTIVE_PACING)
        self.assertEqual(resolve_pacing("fixed"), FIXED_PACING)

    def test_an_unknown_name_is_an_error(self):
        with self.assertRaisesRegex(PacingError, "fixed, adaptive"):
            resolve_pacing("quick")


if __name__ == "__main__":
    unittest.main()
