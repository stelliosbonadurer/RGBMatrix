"""The colors wander or jump by themselves (ADR-0022): alone, with the music, and with what the user does."""

from __future__ import annotations

import random
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the drift tests require NumPy") from exc

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_color_motion import _Playing, music  # noqa: E402
from tests.test_fft_shared_colors import apart  # noqa: E402
from color_steering import SteeringReport  # noqa: E402
from core.color_drift import JUMP_MAX, JUMP_MIN, LEAVE_SECONDS, WAIT_MIN, WHOLE, ColorDrift  # noqa: E402
from core.setting_checks import LayerSettingsError  # noqa: E402
from core.shared_colors import DRIFT_DEFAULTS, default_shared_colors, look_settings, normalize_shared_colors  # noqa: E402
from themes.parts import COLOR1, COLOR2  # noqa: E402

STEP = 1 / 60


class DriftTests(unittest.TestCase):
    def drift(self, kind: str, **settings) -> ColorDrift:
        return ColorDrift({**DRIFT_DEFAULTS, "source": "map", "drift": kind, **settings}, random.Random(4).uniform)

    def walk(self, drift: ColorDrift, seconds: float) -> np.ndarray:
        return np.array([drift.step(STEP) for _ in range(round(seconds / STEP))])

    def places(self, hues: np.ndarray) -> int:
        """How many sixths of the wheel it was in."""
        return len(set((hues % 360) // 60))

    def test_wandering_has_the_speed_that_is_set_and_turns_back_softly(self) -> None:
        for speed in (3.0, 24.0):
            hues = self.walk(self.drift("wander", drift_speed=speed), 1500)
            pace = np.diff(hues) / STEP
            self.assertLessEqual(np.abs(pace).max(), speed + 1e-6)
            self.assertAlmostEqual(np.median(np.abs(pace)), speed, delta=0.05 * speed)
            self.assertLess(np.abs(np.diff(pace)).max(), 0.1 * speed)  # no sudden turn
            self.assertEqual(self.places(hues), 6)
            self.assertLess(np.abs(hues).max(), WHOLE + 2 * speed)
            self.assertGreater(min((pace > 0).mean(), (pace < 0).mean()), 0.3)  # both ways

    def jumps(self, **settings) -> tuple[np.ndarray, np.ndarray]:
        """The seconds between two jumps, and how far each goes."""
        hues = self.walk(self.drift("jump", **settings), 1500)
        far = np.diff(hues, prepend=0.0)
        at = np.flatnonzero(far)
        self.assertEqual(self.places(hues), 6)
        return np.diff(at) * STEP, np.abs(far[at])

    def test_jumping_keeps_the_time_that_is_set(self) -> None:
        waits, far = self.jumps(drift_jump_seconds=5.0)
        np.testing.assert_allclose(waits, 5.0, atol=2 * STEP)
        self.assertGreaterEqual(far.min(), JUMP_MIN)
        self.assertLessEqual(far.max(), JUMP_MAX)

    def test_or_waits_a_random_time_up_to_it(self) -> None:
        waits, _far = self.jumps(drift_jump_seconds=9.0, drift_jump_random=True)
        self.assertGreaterEqual(waits.min(), WAIT_MIN - STEP)
        self.assertLessEqual(waits.max(), 9.0 + 2 * STEP)
        self.assertLess(waits.min(), 2.5)
        self.assertGreater(waits.max(), 7.5)
        self.assertAlmostEqual(waits.mean(), 5.0, delta=0.6)

    def test_off_it_does_nothing(self) -> None:
        drift = self.drift("off")
        self.assertFalse(drift.moves)
        self.assertEqual(set(self.walk(drift, 2)), {0.0})


class DriftingColorsTests(_Playing):
    def drifting(self, previous=None, **colors):
        return self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2), previous=previous, **{
            "music_influence": 0.0, "drift": "wander", "drift_speed": 24.0, "scheme": "triad", **colors})

    def silence(self, seconds: float) -> np.ndarray:
        return np.zeros(round(seconds * 44_100), dtype=np.float32)

    def test_without_music_all_the_colors_turn_and_the_scheme_holds(self) -> None:
        plan = self.drifting()
        first, second = self.shown(plan, 0), self.shown(plan, 1)
        between = apart(first[0], second[0])
        seen = []
        for _ in range(12):
            self.play(plan, self.silence(1))
            # Both are drawn within frames of each other, so nearly of the same moment.
            self.assertAlmostEqual(apart(self.shown(plan, 0)[0], self.shown(plan, 1)[0]), between, delta=8)
            self.assertEqual(plan.colors.map.shift[1], 0.0)  # the shade holds
            seen.append(self.shown(plan, 0)[0])
        self.assertGreater(max(apart(one, first[0]) for one in seen), 25)
        self.assertEqual(plan.colors.map.state.look.points[0][0], 177.0)  # the dot stays
        self.assertIsNone(plan.colors.motion.view)  # nothing is listened to

    def test_the_report_has_it(self) -> None:
        plan = self.drifting()
        self.play(plan, self.silence(3))
        report = SteeringReport().of(plan.colors)
        self.assertGreater(abs(report["shift"]["hue"]), 5)
        self.assertIsNotNone(report["shown"])
        self.assertIsNone(report["heard"])

    def test_freeze_holds_it(self) -> None:
        plan = self.drifting()
        self.play(plan, self.silence(3))
        self.steer(plan, do="freeze", on=True)
        self.assertEqual(len(set(self.play(plan, self.silence(3)))), 1)
        before = plan.colors.map.shift[0]
        self.steer(plan, do="freeze", on=False)
        turns = [turn for turn, _ in self.play(plan, self.silence(2))]
        self.assertLess(abs(turns[0] - before), 3)  # on from there
        self.assertGreater(abs(turns[-1] - before), 3)

    def test_a_pick_starts_from_there_without_a_jump(self) -> None:
        plan = self.drifting(drift_speed=1.0)
        plan.colors.motion._wander._angle = 120.0
        self.play(plan, self.silence(0.5))
        self.assertAlmostEqual(plan.colors.map.shift[0], 120, delta=2)
        self.steer(plan, do="home", seconds=2.0, way="around")
        turns = [turn for turn, _ in self.play(plan, self.silence(LEAVE_SECONDS + 0.5))]
        self.assertLess(np.abs(np.diff([120.0, *turns])).max(), 4)
        self.assertLess(abs(turns[-1]), 3)
        plan.colors.motion._wander._angle = 120.0
        self.play(plan, self.silence(0.5))
        self.steer(plan, do="shuffle", look=look_settings(plan.colors.map.state.look), kind="scheme", seconds=0.0, way="cut")
        self.assertLess(abs(self.play(plan, self.silence(0.1))[-1][0]), 3)  # a cut is one

    def test_an_edit_goes_on_and_off_it_goes_back(self) -> None:
        plan = self.drifting()
        self.play(plan, self.silence(3))
        before = plan.colors.map.shift[0]
        later = self.drifting(plan, bottom_dim=0.3)
        self.assertLess(abs(self.play(later, self.silence(0.1))[0][0] - before), 4)
        over = self.drifting(later, bottom_dim=0.3, drift="off")
        turns = [turn for turn, _ in self.play(over, self.silence(LEAVE_SECONDS + 0.3))]
        self.assertLess(np.abs(np.diff(turns)).max(), 5)
        self.assertEqual(over.colors.map.shift, (0.0, 0.0))

    def test_jumps_move_all_the_colors_and_an_edit_does_not_put_them_off(self) -> None:
        jumping = {"drift": "jump", "drift_jump_seconds": 2.0}
        plan = self.drifting(**jumping)
        first = self.play(plan, self.silence(1.5))
        self.assertEqual(set(first), {(0.0, 0.0)})
        plan = self.drifting(plan, bottom_dim=0.3, **jumping)
        turns = [turn for turn, _ in self.play(plan, self.silence(1.2))]
        self.assertEqual(len(set(turns)), 2)
        self.assertGreaterEqual(abs(turns[-1]), JUMP_MIN)
        self.assertAlmostEqual(apart(self.shown(plan, 0)[0], 177.0 + turns[-1]), 0, delta=3)
        self.assertAlmostEqual(apart(self.shown(plan, 1)[0], self.shown(plan, 0)[0]),
                               apart(*[color[0] for color in (self.still(0), self.still(1))]), delta=3)

    def still(self, layer: int):
        plan = self.drifting(drift="off")
        self.play(plan, self.silence(0.1))
        return self.shown(plan, layer)

    def test_with_the_music_both_add_up(self) -> None:
        plan = self.drifting(music_influence=1.0, music_tone=False)
        self.play(plan, 0.3 * music(8))
        self.play(plan, music(2, start=8))
        turn, strength = plan.colors.map.shift
        self.assertGreater(strength, 0.1)
        self.assertNotEqual(turn, 0.0)

    def test_a_theme_does_not_drift(self) -> None:
        plan = self.drifting(source="theme")
        self.play(plan, self.silence(3))
        self.assertEqual(plan.colors.map.shift, (0.0, 0.0))

    def test_settings(self) -> None:
        old = {name: value for name, value in default_shared_colors().items() if name not in DRIFT_DEFAULTS}
        self.assertEqual(normalize_shared_colors(old), default_shared_colors())
        self.assertEqual(default_shared_colors()["drift"], "off")
        for name, value in (("drift", True), ("drift", "walk"), ("drift_speed", 0.5), ("drift_speed", 61),
                            ("drift_jump_seconds", 0.5), ("drift_jump_seconds", 301), ("drift_jump_random", 1)):
            with self.assertRaises(LayerSettingsError) as caught:
                normalize_shared_colors({**default_shared_colors(), name: value})
            self.assertEqual(caught.exception.field, name)


if __name__ == "__main__":
    unittest.main()
