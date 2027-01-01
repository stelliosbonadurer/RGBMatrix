"""The music moves the color map (ADR-0017): what is heard, and what it does to the colors."""

from __future__ import annotations

import random
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("color motion tests require NumPy") from exc

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_layer_analysis import _Runtime, _test_input  # noqa: E402
from tests.test_fft_shared_colors import apart  # noqa: E402
from color_steering import SteeringReport, apply_steering, parse_steering  # noqa: E402
from core.color_motion import (  # noqa: E402
    COLUMNS, HUE_SHIFT, JUMP_MAX, JUMP_MIN, MOMENT_SPACING, RETURN_SECONDS_DEFAULT, STRENGTH_SHIFT, Hearing, Moments,
)
from core.shared_colors import LOOK_NAMES, MUSIC_DEFAULTS, default_shared_colors, look_settings, preview  # noqa: E402
from structural_control import StructuralValidationError  # noqa: E402
from themes import color_map  # noqa: E402
from themes.parts import COLOR1, COLOR2, COLOR3  # noqa: E402

RATE = 44_100
STEP = 1 / 30


def music(seconds: float, gain: float = 1.0, bright: float = 0.0, start: float = 0.0) -> np.ndarray:
    """A chord, a kick on every beat at 120 BPM, and with ``bright`` more of the high partials."""
    t = start + np.arange(round(seconds * RATE)) / RATE
    slope = 1.5 - bright
    chord = sum(np.sin(2 * np.pi * note * partial * t) / partial**slope
                for note in (110.0, 138.6, 164.8) for partial in range(1, 30))
    beat = t % 0.5
    kick = np.sin(2 * np.pi * 55 * beat) * np.exp(-beat / 0.08)
    return (gain * (0.03 * chord + 0.2 * kick)).astype(np.float32)


def levels(db: float, place: float = 6.0) -> list[float]:
    """The same sound in all columns, but tilted round ``place``."""
    shape = np.exp(-0.5 * ((np.arange(COLUMNS) - place) / 2.0) ** 2)
    return (10 ** (db / 20) * shape / np.linalg.norm(shape)).tolist()


class HearingTests(unittest.TestCase):
    def hear(self, hearing, seconds, *args) -> list[tuple[float, float]]:
        return [hearing.hear(levels(*args), STEP) for _ in range(round(seconds / STEP))]

    def test_a_steady_sound_is_no_change_from_the_first_moment(self) -> None:
        heard = self.hear(Hearing(), 20, -30.0)
        np.testing.assert_allclose(heard, 0.0, atol=1e-6)

    def test_louder_shows_within_two_seconds_and_becomes_the_usual(self) -> None:
        for quiet in (-20.0, -40.0):  # whatever the volume
            hearing = Hearing()
            self.hear(hearing, 20, quiet)
            heard = self.hear(hearing, 2, quiet + 6.0)
            self.assertGreater(heard[-1][0], 4.0)
            self.assertLess(self.hear(hearing, 40, quiet + 6.0)[-1][0], 0.2)
            self.assertLess(self.hear(hearing, 2, quiet)[-1][0], -4.0)

    def test_tone_is_in_octaves_and_does_not_follow_the_volume(self) -> None:
        hearing = Hearing()
        self.hear(hearing, 20, -30.0)
        self.assertAlmostEqual(self.hear(hearing, 2, -10.0)[-1][1], 0.0, places=6)
        # Two columns up is 1.08 octaves; some of it is the usual already.
        self.assertGreater(self.hear(hearing, 2, -10.0, 8.0)[-1][1], 0.75)
        self.assertLess(self.hear(hearing, 4, -10.0, 4.0)[-1][1], -0.75)

    def test_silence_is_no_change_and_the_averages_wait(self) -> None:
        hearing = Hearing()
        self.assertEqual(hearing.hear([0.0] * COLUMNS, STEP), (0.0, 0.0))
        self.hear(hearing, 20, -30.0)
        loud = self.hear(hearing, 2, -24.0)[-1]
        self.assertEqual(hearing.hear([0.0] * COLUMNS, STEP), loud)  # a rest in the music
        self.assertEqual(self.hear(hearing, 60, -90.0)[-1], (0.0, 0.0))
        self.assertAlmostEqual(self.hear(hearing, STEP, -24.0)[-1][0], loud[0], delta=0.3)


class MomentTests(unittest.TestCase):
    """Sounds as levels: beats twice a second, so the detector has to see over them."""

    def setUp(self) -> None:
        self.random = np.random.default_rng(3)
        self.found = Moments()
        self.now = 0.0

    def play(self, seconds: float, db: float, bass: float = 0.0, beat: float = 6.0) -> list[float]:
        """The times of the moments. ``bass`` is on top of the bass columns' own level."""
        times = []
        for _ in range(round(seconds * 60)):
            self.now += 1 / 60
            shape = np.array(levels(db, 5.0)) * 10 ** (self.random.normal(0, 1.0, COLUMNS) / 20)
            kick = beat * np.exp(-(self.now % 0.5) / 0.1)
            shape[:4] *= 10 ** ((bass + kick) / 20)
            if self.found.hear(shape.tolist(), 1 / 60):
                times.append(self.now)
        return times

    def test_a_louder_passage_is_one_moment_within_half_a_second(self) -> None:
        self.assertEqual(self.play(12, -30), [])
        times = self.play(20, -24)
        self.assertEqual(len(times), 1)
        self.assertLess(times[0] - 12, 0.5)

    def test_the_bass_coming_back_is_one_too(self) -> None:
        self.play(10, -26, bass=6)
        self.assertEqual(self.play(8, -26, bass=-20, beat=0), [])
        times = self.play(10, -26, bass=6)
        self.assertEqual(len(times), 1)
        self.assertLess(times[0] - 18, 0.6)

    def test_what_is_no_moment(self) -> None:
        self.assertEqual(self.play(30, -30), [])  # beats
        for step in range(40):  # 10 dB louder, but over 20 s
            self.assertEqual(self.play(0.5, -30 + step / 4), [], step)
        self.assertEqual(self.play(10, -32), [])  # quieter
        self.assertEqual(self.play(1.5, -32) + self.play(1, -50) + self.play(5, -32), [])  # a short rest

    def test_they_come_at_most_every_eight_seconds_at_any_volume(self) -> None:
        for quiet in (-30.0, -50.0):
            self.setUp()
            times = [time for _ in range(12) for time in self.play(5, quiet) + self.play(2, quiet + 8)]
            self.assertGreaterEqual(len(times), 4)
            self.assertGreaterEqual(min(b - a for a, b in zip(times, times[1:])), MOMENT_SPACING - 0.02)

    def test_the_first_sound_is_none(self) -> None:
        self.play(10, -200)
        self.assertEqual(self.play(3, -30), [])


class _Playing(unittest.TestCase):
    def setUp(self) -> None:
        with _test_input():
            self.runtime = _Runtime()
        self.owner = self.runtime.processor

    def layer(self, name: str, theme: str, visible: bool = True, **settings) -> dict:
        return {**self.runtime.bars, "layer_id": name, "visible": visible,
                "settings": {**self.runtime.bars["settings"], "theme": theme, **settings}}

    def commit(self, *layers, hue=177.0, strength=0.6, previous=None, **colors):
        plan = self.runtime.commit(list(layers), colors={
            **default_shared_colors(), "source": "map", "points": [{"hue": hue, "strength": strength, "light": 1.0}],
            "music_influence": 1.0, **colors})
        if previous is not None:
            plan.adopt_state_from(previous)
        return plan

    def play(self, plan, samples: np.ndarray) -> list[tuple[float, float]]:
        """The shift after each block."""
        size, shifts = self.owner.audio_settings.callback_size, []
        for start in range(0, len(samples) - size + 1, size):
            self.owner._audio_callback(samples[start:start + size].reshape(-1, 1), size, None, None)
            self.owner._process_latest_samples_once()
            self.runtime.clock.now += size / RATE
            plan.prepare_frame()
            shifts.append(plan.colors.map.shift)
        return shifts

    def shown(self, plan, layer: int = 0):
        """Hue and strength at the foot of a layer's bars."""
        return color_map.point_of(plan.layers[layer].presentation_state.visualizer.theme.get_color(0.0))[:2]

    def steer(self, plan, **command) -> None:
        apply_steering(plan.colors, parse_steering(command).steer)


class MovingTests(_Playing):
    def test_loud_is_bolder_quiet_is_softer_at_any_volume(self) -> None:
        for volume in (1.0, 0.1):
            with self.subTest(volume=volume):
                plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2), music_tone=False)
                steady = self.play(plan, music(8, 0.5 * volume))
                self.assertLess(max(abs(strength) for _turn, strength in steady[len(steady) // 2:]), 0.06)
                self.play(plan, music(2, volume, start=8))
                self.assertEqual(plan.colors.map.shift[0], 0.0)
                self.assertGreater(plan.colors.map.shift[1], 0.5 * STRENGTH_SHIFT)
                for layer in (0, 1):
                    self.assertGreater(self.shown(plan, layer)[1], 0.7)
                self.play(plan, music(2, 0.25 * volume, start=10))
                self.assertLess(self.shown(plan)[1], 0.48)

    def test_the_last_seconds_become_the_usual(self) -> None:
        plan = self.commit(self.layer("a", COLOR1))
        self.play(plan, music(6, 0.4))
        self.play(plan, music(24, 1.0))
        self.assertLess(abs(plan.colors.map.shift[1]), 0.08)

    def test_bright_leans_warm_and_dark_leans_cool_and_the_scheme_holds(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2), scheme="opposite", music_loudness=False)
        self.play(plan, music(6))
        self.play(plan, music(2, bright=0.7, start=6))
        warm = self.shown(plan)[0]
        self.assertLess(apart(warm, 55.0), 122.0 - 0.5 * HUE_SHIFT)  # from 177 by way of green
        self.assertLess(apart(self.shown(plan, 1)[0], warm + 180.0), 4.0)
        self.play(plan, music(4, bright=-0.8, start=8))
        self.assertLess(apart(self.shown(plan)[0], 245.0), 68.0 - 0.5 * HUE_SHIFT)

    def test_it_never_goes_past_orange_or_blue(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), hue=65.0)
        self.play(plan, music(4))
        turns = [turn for turn, _strength in self.play(plan, music(3, bright=0.9))]
        self.assertGreaterEqual(min(turns), -10.0)
        self.assertLess(min(turns), -7.0)

    def test_silence_brings_the_colors_back(self) -> None:
        plan = self.commit(self.layer("a", COLOR1))
        self.play(plan, music(5, 0.3))
        self.play(plan, music(2))
        self.assertNotEqual(plan.colors.map.shift, color_map.STILL)
        self.play(plan, np.zeros(5 * RATE, np.float32))
        self.assertEqual(plan.colors.map.shift, color_map.STILL)

    def test_a_white_top_stays_white(self) -> None:
        self.assertEqual(color_map.shifted((10.0, 0.0, 1.0), (20.0, 0.4)), (30.0, 0.0, 1.0))
        self.assertEqual(color_map.shifted((10.0, 0.9, 1.0), (0.0, 0.4)), (10.0, 1.0, 1.0))


class SteeringTests(_Playing):
    def moved(self, **colors):
        plan = self.commit(self.layer("a", COLOR1), **colors)
        self.play(plan, music(5, 0.3))
        self.play(plan, music(2, bright=0.5))
        self.assertNotEqual(plan.colors.map.shift, color_map.STILL)
        return plan

    def test_a_moved_dot_goes_where_it_is_put_with_the_shift_on_top(self) -> None:
        plan = self.moved()
        shift = plan.colors.map.shift
        look = {**look_settings(plan.colors.map.state.look), "points": [{"hue": 120.0, "strength": 0.5, "light": 1.0}]}
        self.steer(plan, do="go", look=look, seconds=0, way="cut")
        plan.colors.map.look(self.runtime.clock.now)
        self.assertEqual(plan.colors.map.shift, shift)
        self.assertEqual(plan.colors.map.state.look.points[0][0], 120.0)
        ((hue, strength, _light), _), *_ = plan.colors.map._now
        self.assertAlmostEqual(hue, 120.0 + shift[0])
        self.assertAlmostEqual(strength, 0.5 * (1.0 + shift[1]))

    def test_an_edit_and_another_influence_go_on_from_the_shift(self) -> None:
        plan = self.moved()
        shift = plan.colors.map.shift
        edited = self.commit(self.layer("a", COLOR1, gain=2.0), previous=plan)
        self.assertEqual(edited.colors.map.shift, shift)
        after = self.play(edited, music(0.1, bright=0.5, start=2))
        self.assertLess(max(abs(a[0] - b[0]) for a, b in zip(after, [shift, *after])), 6.0)
        off = self.commit(self.layer("a", COLOR1), previous=edited, music_influence=0.0)
        self.assertIsNone(off.colors.motion.view)
        path = self.play(off, music(3))  # it glides back
        self.assertGreater(len({one for one in path}), 4)
        self.assertEqual(path[-1], color_map.STILL)

    def test_freeze_holds_the_shift_over_sound_and_edits(self) -> None:
        plan = self.moved()
        self.steer(plan, do="freeze", on=True)
        shift = plan.colors.map.shift
        self.play(plan, music(3, 0.1))
        plan = self.commit(self.layer("a", COLOR1, gain=2.0), previous=plan)
        self.play(plan, music(1, 0.1))
        plan = self.commit(self.layer("a", COLOR1), previous=plan, music_influence=0.0)
        self.play(plan, music(1, 0.1))
        self.assertEqual(plan.colors.map.shift, shift)
        self.steer(plan, do="nudge", point="both", kind="warmer", seconds=0, way="cut")
        self.assertTrue(plan.colors.map.state.frozen)
        self.steer(plan, do="freeze", on=False)
        self.play(plan, music(4))
        self.assertEqual(plan.colors.map.shift, color_map.STILL)

    def test_the_report_has_the_colors_as_they_show(self) -> None:
        plan = self.moved()
        report = SteeringReport().of(plan.colors)
        turn, strength = plan.colors.map.shift
        self.assertEqual(report["shift"], {"hue": round(turn, 2), "strength": round(strength, 4)})
        self.assertGreater(report["heard"]["loudness"], 3.0)
        self.assertGreater(report["heard"]["tone"], 0.1)
        self.assertIs(report["frozen"], False)
        first = report["shown"]["color1"][0]["color"]
        theme = plan.layers[0].presentation_state.visualizer.theme
        np.testing.assert_allclose(first, theme.get_color(0.0), atol=1)
        self.assertEqual(report["preview"], preview(plan.colors.map.state.look))
        self.assertNotEqual(report["preview"]["color1"][0]["color"], first)
        still = SteeringReport().of(self.commit(self.layer("a", COLOR1), music_influence=0.0).colors)
        self.assertEqual((still["shown"], still["heard"], still["shift"]), (None, None, {"hue": 0.0, "strength": 0.0}))


class StayingTests(_Playing):
    def test_a_loud_passage_stays_bold_until_it_gets_quieter(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_tone=False, music_loudness_returns=False)
        self.play(plan, music(6, 0.5))
        self.assertLess(abs(plan.colors.map.shift[1]), 0.08)
        self.play(plan, music(25, 1.0))
        self.assertGreater(plan.colors.map.shift[1], 0.6 * STRENGTH_SHIFT)
        held = plan.colors.map.shift
        self.play(plan, np.zeros(4 * RATE, np.float32))  # silence changes nothing
        self.assertAlmostEqual(plan.colors.map.shift[1], held[1], delta=0.06)
        self.play(plan, music(4, 0.5))
        self.assertLess(abs(plan.colors.map.shift[1]), 0.12)

    def test_loudness_comes_back_in_the_time_that_is_set(self) -> None:
        left = {}
        for seconds in (3.0, 15.0, 60.0):
            plan = self.commit(self.layer("a", COLOR1), music_tone=False, music_return_seconds=seconds)
            self.play(plan, music(30, 0.5))  # before that, the last seconds are all of them
            most = max(strength for _, strength in self.play(plan, music(6, 1.0)))
            left[seconds] = plan.colors.map.shift[1] / STRENGTH_SHIFT
            self.assertGreater(most, 0.3 * STRENGTH_SHIFT)
        self.assertLess(left[3.0], 0.2)
        self.assertLess(left[3.0] + 0.2, left[15.0])
        self.assertLess(left[15.0] + 0.1, left[60.0])

    def test_a_far_louder_one_turns_back_as_soon_as_it_gets_quieter(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_tone=False, music_loudness_returns=False)
        self.play(plan, music(5, 0.1))
        self.play(plan, music(5, 1.0))  # 20 dB: more than the whole effect
        self.assertAlmostEqual(plan.colors.map.shift[1], STRENGTH_SHIFT, delta=0.05)
        self.play(plan, music(4, 0.5))
        self.assertLess(plan.colors.map.shift[1], 0.2)

    def test_the_tone_stays_where_it_was_and_never_starts_off_the_place(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_loudness=False, music_tone_returns=False)
        start = self.play(plan, music(4))
        self.assertLess(max(abs(turn) for turn, _ in start), 0.3 * HUE_SHIFT)
        self.play(plan, music(3, bright=0.8))
        turn = plan.colors.map.shift[0]
        self.assertLess(turn, -0.5 * HUE_SHIFT)
        self.play(plan, music(25, bright=0.8, start=3))
        self.assertAlmostEqual(plan.colors.map.shift[0], turn, delta=8.0)

    def test_picking_a_color_or_going_home_shows_just_that_color(self) -> None:
        for command in ({"do": "nudge", "point": "both", "kind": "warmer", "seconds": 0, "way": "cut"},
                        {"do": "home", "seconds": 0, "way": "cut"}):
            with self.subTest(command["do"]):
                plan = self.commit(self.layer("a", COLOR1), music_loudness_returns=False, music_tone_returns=False)
                self.play(plan, music(5, 0.3))
                self.play(plan, music(12, bright=0.5))
                self.assertGreater(plan.colors.map.shift[1], 0.1)
                self.steer(plan, **command)
                self.play(plan, music(2, bright=0.5))
                turn, strength = plan.colors.map.shift
                self.assertLess(abs(turn), 6.0)
                self.assertLess(abs(strength), 0.06)

    def test_freeze_and_a_turned_blend_are_no_pick(self) -> None:
        plan = self.commit(self.layer("a", COLOR1))
        placed = plan.colors.map.state.placed
        self.steer(plan, do="freeze", on=True)
        look = {**look_settings(plan.colors.map.state.look), "blend": [0.1, 0.5, 1.0]}
        self.steer(plan, do="go", look=look, seconds=0, way="cut")
        self.assertEqual(plan.colors.map.state.placed, placed)


class JumpTests(_Playing):
    def jumped(self, **colors):
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2),
                           **{"music_loudness": False, "music_tone": False, "music_moments": True, **colors})
        self.play(plan, music(7, 0.3))
        self.assertEqual((plan.colors.map.shift, plan.colors.motion.moments), (color_map.STILL, 0))
        self.play(plan, music(0.7, 1.0, start=7))
        self.assertEqual(plan.colors.motion.moments, 1)
        return plan

    def test_a_big_moment_jumps_and_drifts_back(self) -> None:
        plan = self.jumped()
        self.assertGreater(abs(plan.colors.map.shift[0]), JUMP_MIN - 3)
        self.assertLessEqual(abs(plan.colors.map.shift[0]), JUMP_MAX)
        self.assertEqual(plan.colors.map.state.look, plan.colors.map.state.home)
        turns = [abs(turn) for turn, _ in self.play(plan, music(RETURN_SECONDS_DEFAULT + 1, start=8))]
        self.assertTrue(all(b <= a + 1e-9 for a, b in zip(turns, turns[1:])))
        self.assertLess(max(a - b for a, b in zip(turns, turns[1:])), 4.0)
        self.assertEqual(plan.colors.map.shift, color_map.STILL)

    def test_the_time_back_is_the_one_that_is_set_also_on_the_way(self) -> None:
        plan = self.jumped(music_return_seconds=4.0)
        self.play(plan, music(2.5, start=8))
        self.assertNotEqual(plan.colors.map.shift, color_map.STILL)
        self.play(plan, music(2, start=10.5))
        self.assertEqual(plan.colors.map.shift, color_map.STILL)
        plan = self.jumped()
        before = plan.colors.map.shift
        quicker = self.commit(self.layer("a", COLOR1), previous=plan, music_loudness=False, music_tone=False,
                              music_moments=True, music_return_seconds=3.0)
        first = self.play(quicker, music(0.1, start=8))
        self.assertLess(max(abs(turn - before[0]) for turn, _ in first), 8.0)  # no step
        self.play(quicker, music(3.5, start=8.1))
        self.assertEqual(quicker.colors.map.shift, color_map.STILL)

    def test_with_stay_the_center_itself_goes_there_and_home_is_known(self) -> None:
        plan = self.jumped(music_moments_return=False)
        state = plan.colors.map.state
        self.assertGreaterEqual(apart(state.look.points[0][0], 177.0), JUMP_MIN - 0.01)
        self.assertEqual(state.home.points[0][0], 177.0)
        self.assertEqual(plan.colors.map.shift, color_map.STILL)
        first, second = self.shown(plan, 0)[0], self.shown(plan, 1)[0]
        self.assertLess(apart(first, state.look.points[0][0]), 3.0)
        self.assertLess(abs(apart(first, second) - 50.0), 4.0)  # the scheme holds
        edited = self.commit(self.layer("a", COLOR1, gain=2.0), previous=plan, music_moments=True,
                             music_loudness=False, music_tone=False, music_moments_return=False)
        self.assertEqual(edited.colors.map.state.look.points, state.look.points)
        self.steer(edited, do="home", seconds=0, way="cut")
        self.assertEqual(edited.colors.map.state.look.points[0][0], 177.0)

    def test_a_long_move_goes_on_after_the_jump(self) -> None:
        state = color_map.at_rest(color_map.Look(((10.0, 1.0, 1.0),)))
        state = color_map.go(state, 0.0, color_map.Look(((50.0, 1.0, 1.0),)), 10.0, "around")
        turned = color_map.turned_round(state, 100.0)
        for now in (0.0, 5.0, 10.0):
            self.assertAlmostEqual(turned.bottom.at(now)[0][0], state.bottom.at(now)[0][0] + 100.0)
        self.assertEqual(turned.look.points[0][0], 150.0)

    def test_the_influence_scales_the_jump_and_freeze_stops_it(self) -> None:
        plan = self.jumped(music_influence=0.2)
        self.assertGreater(abs(plan.colors.map.shift[0]), 0.2 * JUMP_MIN - 3)
        self.assertLessEqual(abs(plan.colors.map.shift[0]), 0.2 * JUMP_MAX)
        self.steer(plan, do="freeze", on=True)
        shift = plan.colors.map.shift
        self.play(plan, music(9, 0.2))
        self.play(plan, music(1, 1.0))
        self.assertEqual(plan.colors.map.shift, shift)

    def test_turned_off_it_is_gone_in_about_a_second_without_a_step(self) -> None:
        plan = self.jumped()
        off = self.commit(self.layer("a", COLOR1), previous=plan, music_influence=0.0)
        self.assertEqual(off.colors.map.shift, plan.colors.map.shift)
        turns = [plan.colors.map.shift[0], *(turn for turn, _ in self.play(off, music(2)))]
        self.assertLess(max(abs(a - b) for a, b in zip(turns, turns[1:])), 40.0)
        self.assertEqual(off.colors.map.shift, color_map.STILL)

    def test_the_report_says_how_long_ago_it_was(self) -> None:
        plan = self.jumped()
        self.play(plan, music(3, start=8))
        self.assertAlmostEqual(SteeringReport().of(plan.colors)["moment"], 3.4, delta=0.5)
        still = self.commit(self.layer("a", COLOR1))
        self.assertIsNone(SteeringReport().of(still.colors)["moment"])

    def test_a_rotation_goes_on_at_a_big_moment(self) -> None:
        rotation = {"rotation_enabled": True, "rotation_themes": ["warm"], "rotation_change": "moment", "rotation_fade_seconds": 0.0}
        shared = {"source": "theme", "theme": "forest", "music_influence": 0.0, **rotation}
        for name, layer, colors in (("shared", self.layer("a", COLOR2), shared),
                                    ("own", self.layer("a", "forest", **rotation), {"source": "theme", "music_influence": 0.0})):
            with self.subTest(name):
                self.setUp()
                plan = self.commit(layer, **colors)
                driver = plan.layers[0].presentation_state.rotation.rotation
                self.play(plan, music(8, 0.3))
                self.assertEqual(driver.index, 0)
                self.play(plan, music(5, 1.0, start=8))
                self.assertEqual(driver.index, 1)
                self.assertIsNone(plan.layers[0].presentation_state.feed.song_finder)
                self.assertEqual(plan.colors.map.shift, color_map.STILL)


class SwitchTests(_Playing):
    """A big moment that goes to other colors, not only round the wheel (ADR-0020)."""

    def mood(self, name: str, hue: float, scheme: str = "triad") -> dict:
        look = {field: default_shared_colors()[field] for field in LOOK_NAMES}
        return {**look, "name": name, "scheme": scheme, "points": [{"hue": hue, "strength": 0.9, "light": 0.8}]}

    def start(self, to: str, **colors):
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2), **{
            "music_loudness": False, "music_tone": False, "music_moments": True, "music_moments_to": to, **colors})
        self.now = 0.0
        self.play(plan, music(7, 0.3))
        return plan

    def moment(self, plan, wait: float = 10.0):
        """A quiet time and a loud one: one more big moment."""
        count = plan.colors.motion.moments
        self.play(plan, music(wait, 0.1))
        self.play(plan, music(0.7, 1.0))
        self.assertEqual(plan.colors.motion.moments, count + 1)
        return plan.colors.map.state

    def test_it_goes_to_another_mood_each_time_and_stays(self) -> None:
        random.seed(1)  # eight picks by chance leave one of the three out now and then
        moods = [self.mood("Cold", 250.0), self.mood("Warm", 40.0, "tetrad"), self.mood("Green", 140.0)]
        plan = self.start("moods", music_moods=moods, music_moments_return=False)
        seen = []
        for _ in range(8):
            state = self.moment(plan)
            name = plan.colors.motion.last_mood
            wanted = next(mood for mood in moods if mood["name"] == name)
            self.assertEqual((state.look.points[0][0], state.look.harmony.scheme), (wanted["points"][0]["hue"], wanted["scheme"]))
            self.assertLess(apart(self.shown(plan)[0], state.look.points[0][0]), 3.0)
            self.assertEqual(SteeringReport().of(plan.colors)["mood"], name)
            self.assertEqual(state.home.points[0][0], 177.0)
            seen.append(name)
        self.assertTrue(all(one != other for one, other in zip(seen, seen[1:])), seen)
        self.assertEqual(set(seen), {"Cold", "Warm", "Green"})

    def test_what_someone_picked_is_known_wherever_the_music_goes(self) -> None:
        picked = lambda: SteeringReport().of(plan.colors)["picked"]  # noqa: E731
        for to, returns in (("turn", False), ("scheme", False), ("moods", False), ("moods", True)):
            with self.subTest(to=to, returns=returns):
                plan = self.start(to, music_moods=[self.mood("Warm", 40.0)], music_moments_return=returns)
                start = SteeringReport().of(plan.colors)
                self.assertEqual(start["picked"], start["home"])
                state = self.moment(plan)
                self.assertEqual(state.look == state.home, returns)
                self.assertEqual(picked(), start["home"])
                plan = self.commit(self.layer("a", COLOR1, gain=2.0), previous=plan)
                self.assertEqual(picked(), start["home"])  # an edit of a layer picks no color
                chosen = {**start["home"], "points": [{"hue": 300.0, "strength": 0.5, "light": 0.5}]}
                self.steer(plan, do="go", look=chosen, seconds=5.0, way="around")
                self.assertEqual(picked(), chosen)
                self.steer(plan, do="home", seconds=0, way="cut")
                self.assertEqual(picked(), start["home"])

    def test_with_come_back_it_glides_home_in_the_time_that_is_set(self) -> None:
        plan = self.start("moods", music_moods=[self.mood("Warm", 40.0)], music_return_seconds=6.0)
        for _ in range(2):  # the only mood can come each time
            state = self.moment(plan)
            self.assertEqual((state.look, plan.colors.motion.last_mood), (state.home, "Warm"))
            self.assertLess(apart(self.shown(plan)[0], 40.0), 8.0)
            report = SteeringReport().of(plan.colors)
            np.testing.assert_allclose(report["shown"]["color1"][0]["color"],
                                       plan.layers[0].presentation_state.visualizer.theme.get_color(0.0), atol=3)
            self.play(plan, music(3, 1.0))
            self.assertGreater(apart(self.shown(plan)[0], 40.0), 20.0)
            self.assertGreater(apart(self.shown(plan)[0], 177.0), 20.0)
            self.play(plan, music(3.5, 1.0))
            self.assertLess(apart(self.shown(plan)[0], 177.0), 2.0)
            self.assertIsNone(SteeringReport().of(plan.colors)["shown"])

    def test_one_mood_with_stay_goes_to_and_fro(self) -> None:
        plan = self.start("moods", music_moods=[self.mood("Warm", 40.0)], music_moments_return=False)
        self.assertEqual([self.moment(plan).look.points[0][0] for _ in range(4)], [40.0, 177.0, 40.0, 177.0])

    def test_without_moods_it_turns_the_colors(self) -> None:
        plan = self.start("moods", music_moments_return=False)
        self.assertGreaterEqual(apart(self.moment(plan).look.points[0][0], 177.0), JUMP_MIN - 0.01)

    def test_a_shuffle_fits_the_scheme_and_a_random_one_is_free(self) -> None:
        plan = self.start("scheme", music_moments_return=False, scheme="tetrad", top="white")
        before = plan.colors.map.state.look
        look = self.moment(plan).look
        self.assertGreaterEqual(apart(look.points[0][0], 177.0), 59.0)
        self.assertEqual((look.harmony, look.top), (before.harmony, "white"))
        plan = self.start("random", music_moments_return=False, scheme="tetrad")
        looks = {self.moment(plan).look for _ in range(3)}
        self.assertEqual((len(looks), {look.harmony.scheme for look in looks}), (3, {"free"}))
        plan = self.start("random", scheme="tetrad")
        self.assertEqual(self.moment(plan).look, plan.colors.map.state.home)  # it comes back, the scheme too

    def test_with_the_free_scheme_each_color_jumps_by_itself(self) -> None:
        for returns in (False, True):
            with self.subTest(returns=returns):
                plan = self.start("turn", music_moments_return=returns, scheme="free", angles=[70.0, 130.0, -180.0])
                before = color_map.here(plan.colors.map.state, 0.0)
                after = color_map.here(self.moment(plan), self.runtime.clock.now - 0.5)
                turns = [(b - a) % 360.0 for a, b in zip(before.harmony.angles, after.harmony.angles)]
                self.assertTrue(all(80.0 < turn < 280.0 for turn in turns), turns)
                self.assertEqual(len({round(turn, 2) for turn in turns}), 3)
                self.assertGreater(apart(after.points[0][0], 177.0), 80.0)

    def test_freeze_holds_the_way_back_and_an_edit_does_not_step(self) -> None:
        plan = self.start("moods", music_moods=[self.mood("Warm", 40.0)], music_return_seconds=10.0)
        self.moment(plan)
        self.play(plan, music(3))
        self.steer(plan, do="freeze", on=True)
        held = self.shown(plan)[0]
        self.play(plan, music(4))
        self.assertLess(apart(self.shown(plan)[0], held), 1.5)
        tables = plan.colors.map.tables(0, 1.0)
        self.play(plan, music(1))
        self.assertIs(plan.colors.map.tables(0, 1.0), tables)  # it costs nothing
        self.assertIsNotNone(SteeringReport().of(plan.colors)["shown"])  # so Save as theme has them
        edited = self.commit(self.layer("a", COLOR1, gain=2.0), previous=plan, music_loudness=False, music_tone=False,
                             music_moments=True, music_moments_to="moods", music_moods=[self.mood("Warm", 40.0)], music_return_seconds=10.0)
        self.play(edited, music(1))
        self.assertLess(apart(self.shown(edited)[0], held), 1.5)
        self.steer(edited, do="freeze", on=False)
        self.play(edited, music(8))
        self.assertLess(apart(self.shown(edited)[0], 177.0), 2.0)

    def test_a_pick_on_the_way_back_wins(self) -> None:
        plan = self.start("moods", music_moods=[self.mood("Warm", 40.0)], music_return_seconds=30.0)
        self.moment(plan)
        look = look_settings(plan.colors.map.state.look)
        self.steer(plan, do="go", look={**look, "points": [{"hue": 300.0, "strength": 1.0, "light": 1.0}]}, seconds=0, way="cut")
        self.play(plan, music(1))
        self.assertLess(apart(self.shown(plan)[0], 300.0), 2.0)

    def test_bad_moods_are_refused(self) -> None:
        good = self.mood("Warm", 40.0)
        for value in ("Warm", [good, good], [{**good, "name": ""}], [{**good, "name": "a" * 65}], [{**good, "more": 1}],
                      [{**good, "top": "up"}], [{key: good[key] for key in good if key != "points"}],
                      [self.mood(str(number), 1.0) for number in range(9)]):
            with self.subTest(value=str(value)[:60]), self.assertRaises(StructuralValidationError) as caught:
                self.commit(self.layer("a", COLOR1), music_moods=value)
            self.assertIn("music_moods", str(caught.exception.path))


class NoteHueTests(_Playing):
    def tone(self, seconds: float, hz: float) -> np.ndarray:
        t = np.arange(round(seconds * RATE)) / RATE
        return (0.2 * np.sin(2 * np.pi * hz * t)).astype(np.float32)

    def test_the_hue_leans_toward_the_note_and_comes_back_in_silence(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_loudness=False, music_hue="notes")
        self.play(plan, self.tone(2, 440.0))  # A: yellow-green, about 125 degrees
        self.assertAlmostEqual(plan.colors.map.shift[0], -HUE_SHIFT, delta=2.0)
        self.play(plan, self.tone(2, 554.4))  # C sharp: blue, about 255
        self.assertAlmostEqual(plan.colors.map.shift[0], HUE_SHIFT, delta=2.0)
        self.play(plan, np.zeros(5 * RATE, np.float32))
        self.assertEqual(plan.colors.map.shift, color_map.STILL)

    def test_with_stay_it_walks_to_the_note_and_stays_there(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_loudness=False, music_hue="notes", music_tone_returns=False)
        turns = [turn for turn, _ in self.play(plan, self.tone(6, 261.6))]  # C: red, about 29
        self.assertLess(max(abs(a - b) for a, b in zip(turns, turns[1:])), 3.0)
        self.assertLess(apart(self.shown(plan)[0], 29.0), 4.0)
        self.play(plan, np.zeros(5 * RATE, np.float32))
        self.assertLess(apart(self.shown(plan)[0], 29.0), 4.0)

    def test_a_walk_round_the_wheel_comes_back_the_short_way(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_loudness=False)
        plan.colors.motion._turn = 350.0
        turns = [turn for turn, _ in self.play(plan, music(3))]
        self.assertLess(max(abs(turn) for turn in turns), 11.0)


class CostTests(_Playing):
    def test_only_what_needs_the_reading_asks_for_it_and_once(self) -> None:
        def views(*layers, **colors) -> int:
            self.commit(*layers, **colors)
            return sum(not record.idle for record in self.owner._projection_records.values())
        both = (self.layer("a", COLOR1), self.layer("b", COLOR2))
        none = views(*both, music_influence=0.0)
        self.assertEqual(views(*both), none + 1)
        for name, layers, colors in (
            ("no switch", both, {"music_loudness": False, "music_tone": False}),
            ("a theme", both, {"source": "theme"}),
            ("hidden", (self.layer("a", COLOR1, False), self.layer("b", "ocean")), {}),
            ("no layer with a color", (self.layer("a", "ocean"),), {}),
        ):
            with self.subTest(name):
                self.assertEqual(views(*layers, **colors), none)
        self.assertFalse(self.owner.signals_active)

    def test_without_influence_the_colors_are_never_worked_out_again(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_influence=0.0)
        self.play(plan, music(0.2))
        tables = plan.colors.map.tables(0, 1.0)
        self.play(plan, music(1, 0.1))
        self.assertIs(plan.colors.map.tables(0, 1.0), tables)

    def test_colors_that_follow_the_music_change_one_a_frame(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2), self.layer("c", COLOR3))
        source = plan.colors.map
        themes = [layer.presentation_state.visualizer.theme for layer in plan.layers]
        self.play(plan, music(0.2))
        for _ in range(4):  # whatever still follows
            self.runtime.clock.now += 0.0075
            plan.prepare_frame()
        plan.colors.motion.update = lambda now: None
        before = [theme._shown for theme in themes]
        source.shift = (30.0, -0.2)
        changed = []
        for _ in range(4):
            self.runtime.clock.now += 0.0075
            plan.prepare_frame()
            changed.append(sum(theme._shown is not old for theme, old in zip(themes, before)))
        self.assertEqual(changed, [1, 2, 3, 3])
        fresh = color_map.ColorMap(source.state.look, lambda: 0.0)
        fresh.shift = source.shift
        fresh.look(0.0)
        for part, theme in enumerate(themes):
            self.assertEqual(theme._shown[0], fresh.tables(part, theme.brightness_boost)[0])

    def test_a_command_changes_every_color_at_once(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR2), self.layer("c", COLOR3))
        self.play(plan, music(0.2))
        themes = [layer.presentation_state.visualizer.theme for layer in plan.layers]
        before = [theme._shown for theme in themes]
        source = plan.colors.map
        look = source.state.look
        source.shift = (30.0, -0.2)  # with the music's change on its way
        source.state = color_map.go(source.state, self.runtime.clock.now,
                                    look._replace(points=((20.0, 1.0, 1.0),)), 0.0, color_map.CUT)
        plan.prepare_frame()
        self.assertTrue(all(theme._shown is not old for theme, old in zip(themes, before)))

    def test_overflow_colors_are_made_when_a_bar_first_overflows(self) -> None:
        source = self.commit(self.layer("a", COLOR1)).colors.map
        source.shift = (10.0, 0.0)
        source.look(source.clock() + 1.0)
        tables = source.tables(0, 1.0)
        self.assertEqual(len(tables), 0)
        self.assertEqual(len(tables[2]), 64)
        self.assertEqual(list(tables), [2])
        self.assertIs(tables[2], source.tables(0, 1.0)[2])

    def test_steady_music_seldom_needs_new_colors(self) -> None:
        plan = self.commit(self.layer("a", COLOR1))
        self.play(plan, music(4))
        shifts = self.play(plan, music(4, start=4))
        self.assertLess(sum(a is not b for a, b in zip(shifts, shifts[1:])), 4 * 5)


class DocumentTests(_Playing):
    def test_older_colors_get_no_influence(self) -> None:
        old = {name: value for name, value in default_shared_colors().items() if name not in MUSIC_DEFAULTS}
        colors = self.runtime.document([self.runtime.bars], colors=old).colors
        self.assertEqual({name: colors[name] for name in MUSIC_DEFAULTS}, MUSIC_DEFAULTS)
        self.assertEqual(colors["music_influence"], 0.0)

    def test_bad_settings_name_their_path(self) -> None:
        for name, value in (("music_influence", 1.1), ("music_influence", True), ("music_influence", -0.1),
                            ("music_loudness", 1), ("music_tone", None), ("music_moments", 1),
                            ("music_hue", "beat"), ("music_moments_to", "up"), ("music_moments_to", None), ("music_hue", True), ("music_return_seconds", 2.9), ("music_return_seconds", 61), ("music_return_seconds", True),
                            ("music_tone_returns", "yes")):
            with self.subTest(name=name, value=value), self.assertRaises(StructuralValidationError) as caught:
                self.commit(self.layer("a", COLOR1), **{name: value})
            self.assertIn(name, str(caught.exception.path))


if __name__ == "__main__":
    unittest.main()
