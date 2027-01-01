"""The color map: how its points move, what layers show of them, and steering a run."""

from __future__ import annotations

import json
from pathlib import Path
import random
import threading
import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("color map tests require NumPy") from exc

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_shared_colors import apart, grid, hue_of  # noqa: E402
from tests.test_fft_layer_analysis import _Runtime  # noqa: E402
from color_steering import COMMANDS, SteeringReport, apply_steering, parse_steering  # noqa: E402
from core.layer_plan import ActiveLayerPlan  # noqa: E402
from core.shared_colors import LOOK_NAMES, check_look, default_shared_colors, look_of, look_settings, preview  # noqa: E402
from matrix_controller.runtime_transport import FrameBoundaryRuntimeBridge, RuntimeControlError  # noqa: E402
from structural_control import StructuralRuntimeCoordinator, StructuralValidationError  # noqa: E402
from themes import color_map, harmony, oklab  # noqa: E402
from themes.color_map import AROUND, BOTH, BOTTOM, CUT, DIP, TOP, ColorMap, Look  # noqa: E402
from themes.harmony import FREE, NEIGHBORS, OPPOSITE, SCHEMES, TETRAD, TOPS, TRIAD, WHITE, Harmony  # noqa: E402
from themes.parts import COLOR1, COLOR2, COLOR3, COLOR4, PART_NAMES, turned  # noqa: E402

VECTORS = Path(__file__).resolve().parent / "fixtures" / "color_map_vectors.json"
BLUE, ORANGE = (250.0, 1.0, 1.0), (55.0, 1.0, 1.0)


def one(point, **look) -> Look:
    return Look((point,), **look)


def two(bottom, top) -> Look:
    return Look((bottom, top), FREE)


def vectors() -> dict:
    """What tests/js/color_map.test.mjs holds the page's own copy of the map to."""
    places = [(hue, strength, light) for hue in range(0, 360, 15) for strength in (0.0, 0.5, 1.0)
              for light in (0.4, 1.0)]
    move = color_map.Move((10.0, 0.2, 0.5), (190.0, 1.0, 1.0), 0.0, 4.0, AROUND)
    chosen = Harmony(angles=(-120.0, 20.0, 95.0))
    shown = [(255, 46, 136), (200, 160, 0), (20, 60, 30), (250, 250, 250), (0, 0, 255), (0, 0, 0), (90, 90, 90)]
    return {
        "points": [[list(rgb), [round(value, 4) for value in color_map.point_of(rgb)]] for rgb in shown],
        "colors": [[*place, list(oklab.to_rgb([value * place[2] for value in color_map.color_at(*place[:2])]))]
                   for place in places],
        "moves": [[way, now, [round(value, 6) for part in move._replace(way=way).at(now)
                              for value in (part if isinstance(part, tuple) else (part,))]]
                  for way in color_map.WAYS for now in (0.0, 1.0, 1.9, 2.0, 3.0, 4.0, 9.0)],
        "schemes": [[scheme, distance, complement, list(chosen.angles),
                     list(harmony.turns_of(Harmony(scheme, distance, complement, chosen.angles)))]
                    for scheme in SCHEMES for distance in (30.0, -60.0) for complement in (False, True)],
        "tops": [[top, distance, harmony.top_angle(top, distance)]
                 for top in TOPS if top != FREE for distance in (30.0, -60.0)],
        "previews": [[look_settings(look), list(preview(look).values())] for look in (
            one(BLUE), two((177.0, 1.0, 0.74), (40.0, 0.6, 1.0)),
            Look(((177.0, 1.0, 0.74),), WHITE, 50.0, chosen, 0.33, (0.464, 0.732, 1.0)),
            Look(((177.0, 1.0, 0.74),), WHITE, top_white=0.4),
            one(BLUE, top=WHITE, blend=(0.1, 0.4, 0.9), own_blends=(None, (0.0, 0.2, 0.3), None, (0.5, 0.5, 1.0))),
            Look(((20.0, 0.8, 0.9),), NEIGHBORS, -40.0, Harmony(TRIAD, 30.0, True), 0.0, (0.1, 0.3, 0.8)))],
        "shifted": [[list(point), list(shift), [round(value, 6) for value in color_map.shifted(point, shift)]]
                    for point in ((250.0, 0.5, 0.8), (20.0, 0.0, 1.0), (300.0, 0.9, 1.0))
                    for shift in (color_map.STILL, (25.5, 0.4), (-40.0, -0.4))],
        "turned": [[list(rgb), turn, list(turned(rgb, turn))] for rgb in shown for turn in (0.0, 50.0, -130.0)],
    }


class PointTests(unittest.TestCase):
    def test_the_page_is_held_to_these_vectors(self) -> None:
        self.assertEqual(json.loads(VECTORS.read_text()), vectors(),
                         "run: .venv/bin/python -m tests.test_fft_color_map --write")

    def test_the_rim_is_strong_and_has_no_step(self) -> None:
        colors = np.array([color_map.color_at(hue, 1.0) for hue in range(361)])
        self.assertLess(np.linalg.norm(np.diff(colors, axis=0), axis=1).max(), 0.03)
        self.assertGreater(np.hypot(colors[:, 1], colors[:, 2]).min(), 0.13)
        self.assertGreater(colors[:, 0].min(), 0.51)
        for hue in range(0, 360, 10):  # nothing has to be cut off to be shown
            shown = oklab.to_lab(oklab.to_rgb(color_map.color_at(hue, 1.0)))
            self.assertLess(apart(oklab.hue(shown), hue), 3.0)

    def test_a_move_around_takes_the_shortest_way_and_arrives(self) -> None:
        look = one((20.0, 0.5, 0.8))
        state = color_map.go(color_map.at_rest(one((350.0, 1.0, 1.0))), 10.0, look, 4.0, AROUND)
        hues = [state.bottom.at(now)[0][0] for now in np.linspace(10.0, 14.0, 9)]
        self.assertEqual(hues[0], 350.0)
        self.assertEqual(hues, sorted(hues))
        self.assertEqual(state.bottom.at(14.0), ((380.0, 0.5, 0.8), 1.0))
        self.assertEqual(state.look, look)
        self.assertEqual(state.top, state.bottom)  # one color for the whole bars

    def test_a_dip_changes_the_color_only_in_the_dark(self) -> None:
        move = color_map.go(color_map.at_rest(one(BLUE)), 0.0, one(ORANGE), 2.0, DIP).bottom
        self.assertEqual([round(move.at(now)[1], 3) for now in (0.0, 0.5, 1.0, 1.5, 2.0)], [1, 0.5, 0, 0.5, 1])
        self.assertEqual([move.at(now)[0][0] % 360 for now in (0.9, 1.1)], [250.0, 55.0])

    def test_a_new_command_goes_on_from_where_the_point_is(self) -> None:
        state = color_map.go(color_map.at_rest(one(BLUE)), 0.0, one((200.0, 1.0, 1.0)), 4.0, AROUND)
        between = state.bottom.at(2.0)
        state = color_map.go(state, 2.0, one((300.0, 1.0, 1.0)), 4.0, AROUND)
        self.assertEqual(state.bottom.at(2.0), between)

    def test_only_what_differs_moves(self) -> None:
        state = color_map.go(color_map.at_rest(two(BLUE, BLUE)), 0.0, two((300.0, 1.0, 1.0), BLUE), 10.0, AROUND)
        slow = state.bottom
        state = color_map.go(state, 1.0, two((300.0, 1.0, 1.0), ORANGE), 2.0, DIP)
        self.assertEqual(state.bottom, slow)
        turns = state.turns
        self.assertEqual(turns.began, 0.0)
        state = color_map.go(state, 2.0, state.look._replace(harmony=Harmony(TRIAD)), 2.0, AROUND)
        self.assertEqual((state.bottom, state.top.began, state.turns.began), (slow, 1.0, 2.0))

    def test_the_colors_between_two_points_never_go_nearly_all_the_way_round(self) -> None:
        rng = np.random.default_rng(3)
        state = color_map.at_rest(one(BLUE))
        for now in range(600):
            way = color_map.WAYS[now % 3]
            top = TOPS[int(rng.integers(len(TOPS)))]
            old = state.look.points
            fresh = [(float(rng.uniform(0, 360)), 1.0, 1.0) for _ in range(2)]
            points = [old[i] if i < len(old) and rng.random() < 0.4 else fresh[i] for i in range(2)]
            look = Look(tuple(points if top == FREE else points[:1]), top, float(rng.uniform(-90, 90)),
                        Harmony(SCHEMES[int(rng.integers(len(SCHEMES)))]), 0.0, tuple(sorted(rng.random(3))))
            state = color_map.go(state, float(now), look, float(rng.uniform(0, 3)), way)
            span = state.top.end[0] - state.bottom.end[0]
            self.assertLessEqual(abs(span), 270.0)
            self.assertLess(apart(state.bottom.end[0], points[0][0]), 0.1)
            wanted = points[1][0] - points[0][0] if top == FREE else harmony.top_angle(top, look.top_distance)
            self.assertLess(apart(span, wanted), 0.1)
            for end, turn in zip(state.turns.end, harmony.turns_of(look.harmony)):
                self.assertLess(apart(end, turn), 0.1)
            # Nothing jumps when a command comes, but for a cut.
            np.testing.assert_allclose(state.blend.end, look.blends, atol=1e-3)
            for move in state.moves:
                if move.began == now and way != CUT:
                    self.assertEqual(move.at(float(now))[0], move.start)

    def test_the_top_follows_the_bottom_in_its_scheme(self) -> None:
        state = color_map.at_rest(one(BLUE, top=NEIGHBORS, top_distance=-40.0))
        self.assertEqual(state.top.end[0] - 250.0, -40.0)
        state = color_map.go(state, 0.0, state.look._replace(points=((300.0, 0.5, 0.7),)), 4.0, AROUND)
        for now in np.linspace(0.0, 4.0, 9):  # together all the way, not only at the end
            (bottom, _), (top, _) = state.bottom.at(now), state.top.at(now)
            self.assertAlmostEqual(top[0] - bottom[0], -40.0)
            self.assertEqual(top[1:], bottom[1:])
        # On the side that a preview, and the next start, have it too.
        self.assertEqual(color_map.go(state, 9.0, state.look._replace(top=OPPOSITE), 1.0, AROUND).top.end[0],
                         state.bottom.end[0] + 180.0)

    def test_nudges(self) -> None:
        def after(kind, point, times=1, pick=None):
            state = color_map.at_rest(one((*point, 0.8)))
            for _ in range(times):
                state = color_map.nudged(state, 0.0, BOTH, kind, 5.0, AROUND, *([pick] if pick else []))
            self.assertEqual(state.look.points[0][2], 0.8)
            return state.look.points[0][:2]
        # Presses add up while the point is still on its way.
        self.assertEqual(after("warmer", (150.0, 1.0), 2), (100.0, 1.0))
        self.assertEqual(after("warmer", (150.0, 1.0), 20), (55.0, 1.0))
        self.assertEqual(after("cooler", (330.0, 1.0), 20), (245.0, 1.0))
        self.assertEqual(after("cooler", (200.0, 0.0)), (225.0, 0.3))
        self.assertEqual(after("softer", (250.0, 1.0), 9), (250.0, 0.0))
        self.assertEqual(after("bolder", (250.0, 0.5)), (250.0, 0.7))
        for pick in (min, max):
            hue, strength = after("surprise", (250.0, 1.0), pick=pick)
            self.assertGreaterEqual(apart(hue, 250.0), 89.9)
            self.assertGreaterEqual(strength, 0.6)
        free = color_map.at_rest(two(BLUE, ORANGE))
        for which, bottom, top in ((BOTTOM, 245.0, 55.0), (TOP, 250.0, 30.0), (BOTH, 245.0, 30.0)):
            points = color_map.nudged(free, 0.0, which, "cooler", 0.0, CUT).look.points
            self.assertEqual([point[0] for point in points], [bottom, top])

    def test_shuffled_colors_fit_the_scheme_or_go_anywhere(self) -> None:
        pick = random.Random(5).uniform
        hues, shades = set(), []
        for scheme in SCHEMES:
            look = one(BLUE, harmony=Harmony(scheme, 25.0, True), top=WHITE, bottom_dim=0.2)
            for _ in range(60):
                fits = color_map.shuffled(look, "scheme", pick)
                hue, strength, light = fits.points[0]
                self.assertTrue(strength >= 0.5 and 0.6 <= light <= 1.0)
                if scheme == FREE:
                    self.assertNotEqual(fits.harmony.angles, look.harmony.angles)
                    self.assertEqual(fits.harmony._replace(angles=look.harmony.angles), look.harmony)
                else:
                    self.assertGreaterEqual(apart(hue, 250.0), 59.9)
                    self.assertEqual(fits, look._replace(points=fits.points))
                any_ = color_map.shuffled(look, "random", pick)
                self.assertEqual((any_.harmony.scheme, any_.top, any_.bottom_dim), (FREE, WHITE, 0.2))
                hues.update((any_.points[0][0], *(angle + 1000 for angle in any_.harmony.angles)))
                shades.append(any_.points[0][1:])
                check_look(look_settings(any_))
        self.assertGreater(len(hues), 1300)
        self.assertLess(min(strength for strength, _ in shades), 0.1)  # nothing is kept out
        self.assertLess(min(light for _, light in shades), 0.45)
        both = color_map.shuffled(two(BLUE, ORANGE), "random", pick)
        self.assertNotIn(ORANGE, both.points)
        self.assertEqual(len(both.points), 2)

    def test_reset_hurries_what_is_on_a_longer_way_home(self) -> None:
        home = one(BLUE)
        slow = color_map.switched(color_map.at_rest(home), 0.0, one(ORANGE, harmony=Harmony(TETRAD)), 60.0)
        self.assertEqual(slow.look, home)
        sent = color_map.sent_home(slow, 10.0, 2.0, AROUND)
        for before, after in zip(slow.moves, sent.moves):
            np.testing.assert_allclose(before.at(10.0)[0], after.at(10.0)[0])  # without a step
            np.testing.assert_allclose(after.at(12.0)[0], before.end)
        self.assertEqual(color_map.sent_home(slow, 59.5, 2.0, AROUND).bottom, slow.bottom)  # it is there sooner
        self.assertEqual(color_map.sent_home(slow, 10.0, 2.0, CUT).bottom.at(10.0)[0][0] % 360.0, 250.0)

    def test_where_the_colors_are_is_a_look_of_its_own(self) -> None:
        there = one(ORANGE, harmony=Harmony(TETRAD), top=WHITE, bottom_dim=0.4)
        state = color_map.switched(color_map.at_rest(one(BLUE)), 0.0, there, 10.0)
        for now in (0.0, 4.0, 9.0):
            live = ColorMap(state.home, lambda: now)
            live.state = state
            live.look(now)
            shown = preview(color_map.here(state, now))
            for part in range(4):
                for stop in shown[f"color{part + 1}"]:
                    at = [place for place, _ in live.stops(part)[0]]
                    near = min(range(len(at)), key=lambda index: abs(at[index] - stop["position"]))
                    if abs(at[near] - stop["position"]) < 1e-6:
                        np.testing.assert_allclose(stop["color"], live.stops(part)[0][near][1], atol=2)

    def test_an_edit_keeps_what_was_steered_unless_it_picks_another(self) -> None:
        def over(home, now=1.0):
            return color_map.carried_over(home, steered, now)
        home = one(BLUE)
        going = one(ORANGE, top=NEIGHBORS, harmony=Harmony(TRIAD))
        steered = color_map.go(color_map.at_rest(home), 0.0, going, 10.0, AROUND)
        self.assertEqual(over(home), steered)
        kept = over(going)  # saved where it was going
        self.assertEqual((kept[:4], kept.home), (steered[:4], going))
        # A new scheme leaves the points.
        other = over(one(BLUE, harmony=Harmony(TETRAD)))
        self.assertEqual((other.bottom, other.top, other.look.harmony), (steered.bottom, steered.top, Harmony(TETRAD)))
        np.testing.assert_allclose(other.turns.at(1.0)[0], harmony.turns_of(Harmony(TETRAD)))
        green = one((120.0, 1.0, 1.0))
        other = over(green)
        self.assertEqual((other.bottom.at(1.0)[0][0] % 360, other.look), (120.0, green))  # with its scheme
        np.testing.assert_allclose(other.turns.at(1.0)[0], harmony.turns_of(green.harmony))
        self.assertEqual(color_map.sent_home(kept, 20.0, 0.0, CUT).look, going)
        solid = home._replace(blend=(0.2, 0.5, 0.8))
        self.assertEqual(over(solid).look, solid)


_POINT = {"hue": 10.0, "strength": 1.0, "light": 1.0}
BAD_LOOKS = (
    *(({"points": points}, "points") for points in (
        [], [_POINT] * 2, "x", [1], [{"hue": 10}], [{**_POINT, "hue": 361}], [{**_POINT, "strength": True}],
        [{**_POINT, "light": 0.3}], [{**_POINT, "light": float("nan")}])),
    ({"top": FREE}, "points"), ({"top": FREE, "points": [_POINT] * 3}, "points"),
    ({"top": "family"}, "top"), ({"top": []}, "top"), ({"top_distance": 91}, "top_distance"),
    ({"bottom_dim": 0.7}, "bottom_dim"), ({"bottom_dim": True}, "bottom_dim"),
    *(({"top_white": white}, "top_white") for white in (1.1, -0.1, None, True)),
    *(({"blend": blend}, "blend") for blend in (None, [], [0, 1], [0, 0.5, 1.1], [0.6, 0.5, 1], [0, "a", 1], 0.5)),
    *(({"own_blends": own}, "own_blends") for own in (
        None, [], [None] * 3, [[0, 0.5, 1]] * 5, [None, None, None, [0, 1]], [[0.6, 0.5, 1], None, None, None], [None, 0, None, None])),
    ({"scheme": "same"}, "scheme"), ({"distance": "9"}, "distance"), ({"complement": 1}, "complement"),
    ({"angles": [0, 0]}, "angles"), ({"angles": [0, 0, 181]}, "angles"), ({"angles": None}, "angles"),
)


def look(hue=250, **changes) -> dict:
    settings = {name: default_shared_colors()[name] for name in LOOK_NAMES}
    return {**settings, "points": [{"hue": hue, "strength": 1, "light": 1}], **changes}


class LayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()

    def layer(self, name: str, theme: str, **settings) -> dict:
        return {**self.runtime.bars, "layer_id": name, "visible": True,
                "settings": {**self.runtime.bars["settings"], "theme": theme, **settings}}

    def commit(self, *layers, points=(BLUE,), **colors):
        return self.runtime.commit(list(layers), colors={
            **default_shared_colors(), "source": "map", "top": FREE if len(points) == 2 else "same", **colors,
            "points": [dict(zip(("hue", "strength", "light"), point)) for point in points]})

    def frame(self, plan, now: float):
        self.runtime.clock.now = now
        self.runtime.feed(np.zeros(512))
        plan.prepare_frame()
        return [grid(layer.presentation_state.visualizer.theme) for layer in plan.layers]

    def steer(self, plan, seconds, way, **changes) -> None:
        apply_steering(plan.colors, parse_steering({"do": "go", "look": look(**changes), "seconds": seconds, "way": way}).steer)

    def test_the_parts_come_from_the_point_and_follow_it(self) -> None:
        plan = self.commit(*(self.layer(part, part) for part in PART_NAMES), scheme="opposite")
        first, second, third, _fourth = self.frame(plan, 0.0)
        self.assertLess(apart(hue_of(first), 250), 5)
        for other in (second, third):
            self.assertLess(apart(hue_of(other), 70), 5)
        self.steer(plan, 2, "around", hue=55, scheme="opposite")
        hues = []
        for now in np.arange(0.0, 2.4, 0.1):
            first, _second, third, _fourth = self.frame(plan, float(now))
            hues.append(hue_of(first))
            self.assertGreater(apart(hue_of(third), hue_of(first)), 160)
        self.assertLess(max(apart(a, b) for a, b in zip(hues, hues[1:])), 25)
        self.assertLess(apart(hues[-1], 55), 5)

    def test_a_color_is_what_the_wheel_shows_all_the_way_up(self) -> None:
        plan = self.commit(*(self.layer(part, part) for part in PART_NAMES), scheme=TETRAD, distance=60.0,
                           points=((1.0, 0.94, 1.0),))
        self.frame(plan, 0.0)
        for layer, turn in zip(plan.layers, (0, 60, 180, 240)):
            lab = [value for value in color_map.color_at(1.0 + turn, 0.94)]
            for place in (0.0, 0.5, 1.0):
                np.testing.assert_allclose(layer.presentation_state.visualizer.theme.get_color(place), oklab.to_rgb(lab), atol=1)

    def test_only_the_setting_darkens_the_bottom_and_it_glides(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR3))
        full = self.frame(plan, 0.0)
        self.steer(plan, 2, "around", bottom_dim=0.4)
        half, done = self.frame(plan, 1.0), self.frame(plan, 2.0)
        for one, middle, last in zip(full, half, done):
            self.assertAlmostEqual(middle[0, 0, 0] / one[0, 0, 0], 0.8, 1)
            self.assertAlmostEqual(last[0, 0, 0] / one[0, 0, 0], 0.6, 1)
            np.testing.assert_allclose(last[-1], one[-1], atol=0.01)

    def test_a_white_top_goes_only_as_far_as_asked_and_glides(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), top=WHITE)
        theme = plan.layers[0].presentation_state.visualizer.theme
        self.frame(plan, 0.0)
        bottom, white = theme.get_color(0.0), theme.get_color(1.0)
        self.assertEqual(white, (255, 255, 255))
        self.steer(plan, 2, "around", top="white", top_white=0.5)
        strengths = []
        for now in (0.0, 1.0, 2.0):
            self.frame(plan, now)
            strengths.append(color_map.point_of(theme.get_color(1.0))[1])
        self.assertEqual(strengths, sorted(strengths))
        np.testing.assert_allclose(strengths[1:], (0.25, 0.5), atol=0.04)  # the color table's steps
        self.assertEqual(theme.get_color(0.0), bottom)
        # A home with another share of white is a change that someone made there.
        home = one(BLUE, top=WHITE, top_white=0.5)
        state = color_map.at_rest(home)
        self.assertEqual(color_map.carried_over(home._replace(top_white=0.8), state, 1.0).look.top_white, 0.8)

    def test_the_blend_leaves_both_ends_solid_and_crosses_over_at_its_middle(self) -> None:
        plan = self.commit(*(self.layer(part, part) for part in PART_NAMES), top=WHITE, scheme=TETRAD)
        self.frame(plan, 0.0)
        themes = [layer.presentation_state.visualizer.theme for layer in plan.layers]
        even = [[theme.get_color(place) for place in (0.0, 0.5, 1.0)] for theme in themes]
        self.steer(plan, 2, "around", top="white", scheme=TETRAD, blend=[0.2, 0.6, 0.7])
        self.frame(plan, 1.0)  # halfway there
        self.assertEqual([place for place, _rgb in themes[0].source.stops(0)[0]], [0.0, 0.1, 0.55, 0.85, 1.0])
        self.frame(plan, 2.0)
        for theme, (bottom, half, top) in zip(themes, even):
            for place, color in ((0.0, bottom), (0.1, bottom), (0.195, bottom), (0.6, half), (0.71, top), (0.9, top), (1.0, top)):
                np.testing.assert_allclose(theme.get_color(place), color, atol=4, err_msg=f"{theme.name} {place}")
        self.steer(plan, 0, "cut", top="white", scheme=TETRAD)
        self.frame(plan, 3.0)
        self.assertEqual([[theme.get_color(place) for place in (0.0, 0.5, 1.0)] for theme in themes], even)

    def test_a_color_that_is_not_linked_has_a_blend_of_its_own(self) -> None:
        plan = self.commit(*(self.layer(part, part) for part in PART_NAMES), top=WHITE, scheme=TETRAD)
        self.frame(plan, 0.0)
        source = plan.layers[0].presentation_state.visualizer.theme.source
        places = lambda: [[place for place, _rgb in source.stops(part)[0]] for part in range(4)]  # noqa: E731
        before = [source.stops(part) for part in range(4)]
        self.steer(plan, 2, "around", top="white", scheme=TETRAD, own_blends=[None, [0.0, 0.5, 1.0], None, None])
        self.frame(plan, 1.0)
        self.assertEqual([source.stops(part) for part in range(4)], before)  # its own, and still the same
        self.steer(plan, 2, "around", top="white", scheme=TETRAD, blend=[0.0, 0.7, 1.0],
                   own_blends=[None, [0.0, 0.2, 1.0], None, None])
        self.frame(plan, 2.0)  # both on their way
        self.assertEqual(places(), [[0.0, 0.6, 1.0], [0.0, 0.35, 1.0], [0.0, 0.6, 1.0], [0.0, 0.6, 1.0]])
        self.frame(plan, 3.0)
        self.assertEqual(places(), [[0.0, 0.7, 1.0], [0.0, 0.2, 1.0], [0.0, 0.7, 1.0], [0.0, 0.7, 1.0]])
        self.steer(plan, 0, "cut", top="white", scheme=TETRAD, blend=[0.0, 0.7, 1.0])  # linked again
        self.frame(plan, 4.0)
        self.assertEqual(places(), [[0.0, 0.7, 1.0]] * 4)
        home = one(BLUE)
        own = home._replace(own_blends=(None, None, (0.1, 0.2, 0.3), None))
        self.assertEqual(color_map.carried_over(own, color_map.at_rest(home), 1.0).look, own)

    def test_a_blend_with_no_length_is_a_hard_edge(self) -> None:
        for at in (0.0, 0.5, 1.0):
            plan = self.commit(self.layer("a", COLOR1), points=(BLUE, ORANGE), blend=[at] * 3)
            self.frame(plan, 0.0)
            theme = plan.layers[0].presentation_state.visualizer.theme
            hues = [round(color_map.point_of(theme.get_color(place))[0]) for place in np.linspace(0.01, 0.99, 50)]
            self.assertLessEqual(len(set(hues)), 2)
            self.assertLess(apart(theme.source.state.bottom.end[0], 250), 0.1)

    def test_solid_ends_still_darken_evenly_toward_the_bottom(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), blend=[0.5, 0.5, 0.5], bottom_dim=0.4)
        lab, = self.frame(plan, 0.0)
        steps = np.diff(lab[:, 0, 0])
        self.assertLess(steps.max() - steps.min(), 0.02)
        self.assertGreater(steps.min(), 0.0)

    def test_every_part_goes_dark_in_a_dip(self) -> None:
        plan = self.commit(*(self.layer(part, part) for part in PART_NAMES))
        self.frame(plan, 0.0)
        self.steer(plan, 2, "dip", hue=55)
        for lab in self.frame(plan, 1.0):
            self.assertLess(lab[..., 0].max(), 0.05)

    def test_bars_run_from_the_bottom_point_to_the_top_one(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), points=(BLUE, ORANGE))
        main, = self.frame(plan, 0.0)
        self.assertLess(apart(hue_of(main[:1]), 250), 6)
        self.assertLess(apart(hue_of(main[-1:]), 55), 6)

    def test_a_scheme_glides_and_puts_every_part_at_its_hue(self) -> None:
        plan = self.commit(*(self.layer(part, part) for part in PART_NAMES))
        self.frame(plan, 0.0)
        self.steer(plan, 2, "around", scheme=TETRAD, distance=60)
        before = None
        for now in np.arange(0.0, 2.2, 0.1):
            hues = [hue_of(lab) for lab in self.frame(plan, float(now))]
            self.assertLess(apart(hues[0], 250), 5)  # Main has nothing to do with it
            self.assertLess(max(map(apart, hues, before or hues)), 25)
            before = hues
        for hue, turn in zip(hues, (0, 60, 180, 240)):
            self.assertLess(apart(hue, 250 + turn), 8)
        self.steer(plan, 2, "dip", scheme="opposite", distance=60)
        main, *parts = self.frame(plan, 3.1)
        self.assertGreater(main[..., 0].max(), 0.5)  # only what changes goes dark
        self.assertLess(max(part[..., 0].max() for part in parts), 0.1)

    def test_a_white_top_fades_from_each_colors_own(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR3), scheme="opposite",
                           points=((250.0, 1.0, 0.5),), top=WHITE)
        for lab, hue in zip(self.frame(plan, 0.0), (250, 70)):
            self.assertGreater(lab[-1, 0, 0], 0.98)
            self.assertLess(np.hypot(*lab[-1, 0, 1:]), 0.01)
            self.assertLess(apart(hue_of(lab[:4]), hue), 6)
            self.assertGreater(np.diff(lab[:, 0, 0]).min(), 0.0)  # brighter all the way up

    def test_every_color_has_the_firsts_strength_and_light(self) -> None:
        for strength, light in ((0.0, 1.0), (0.5, 1.0), (1.0, 0.5)):
            plan = self.commit(*(self.layer(part, part) for part in PART_NAMES), points=((250.0, strength, light),))
            self.frame(plan, 0.0)
            for layer in plan.layers:
                point = color_map.point_of(layer.presentation_state.visualizer.theme.get_color(0.5))
                np.testing.assert_allclose(point[1:], (strength, light), atol=0.05)

    def test_the_scheme_turns_both_points(self) -> None:
        for top in TOPS:
            changes = {"points": (BLUE, (110.0, 1.0, 1.0))} if top == FREE else {"top": top}
            plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR3), self.layer("c", COLOR4),
                               scheme="opposite", **changes)
            first, third, fourth = self.frame(plan, 0.0)
            for row in (0, -1) if top != WHITE else (0,):
                self.assertGreater(apart(hue_of(first[row]), hue_of(third[row])), 170)
            np.testing.assert_array_equal(third, fourth)  # two colors: the same one

    def test_layers_share_the_tables_and_a_still_point_costs_nothing(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), self.layer("b", COLOR1), self.layer("c", COLOR2))
        self.frame(plan, 0.0)
        a, b, c = (layer.presentation_state.visualizer.theme for layer in plan.layers)
        shown = a._shown, c._shown
        self.assertIs(b._shown, shown[0])
        self.frame(plan, 100.0)
        self.assertIs(a._shown, shown[0])
        self.assertIs(c._shown, shown[1])

    def test_an_edit_keeps_the_steered_color_even_with_no_layer_left(self) -> None:
        active = ActiveLayerPlan(self.commit(self.layer("a", COLOR1)))
        self.steer(active.active, 0, "cut", hue=55)
        active.stage(self.commit())
        active.begin_frame()
        # Going to a theme and back keeps it too.
        active.stage(self.commit(self.layer("new", COLOR1), source="theme"))
        active.begin_frame()
        active.stage(self.commit(self.layer("new", COLOR1)))
        main, = self.frame(active.begin_frame(), 5.0)
        self.assertLess(apart(hue_of(main), 55), 5)

    def test_the_map_asks_for_no_song_whatever_theme_is_set(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), theme="album", rotation_enabled=True,
                           rotation_themes=["warm"], rotation_change="song")
        self.assertIsNone(self.runtime.processor.song_finder)
        self.assertIsNone(plan.layers[0].presentation_state.rotation)

    def test_bad_looks_and_sources_name_their_path(self) -> None:
        good = default_shared_colors()
        for change, path in (({"source": "sun"}, "source"), ({"source": None}, "source"), *BAD_LOOKS):
            with self.subTest(change=change), self.assertRaises(StructuralValidationError) as caught:
                self.runtime.document([], colors={**good, **change})
            self.assertEqual(caught.exception.path, f"structure.colors.{path}")


class OldDocumentTests(unittest.TestCase):
    def test_colors_from_before_the_newer_settings_still_load(self) -> None:
        old = {name: value for name, value in default_shared_colors().items() if name not in ("bottom_dim", "blend", "own_blends", "top_white")}
        self.assertEqual(_Runtime().document([], colors=old).colors, default_shared_colors())


class _Controller:
    run_id, revision = "7", 3

    def bind_structure_snapshot(self, _provider) -> None:
        pass


class SteeringTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.active = ActiveLayerPlan(self.plan())
        self.coordinator = StructuralRuntimeCoordinator(
            controller=_Controller(), active_plan=self.active, initial_definition=self.runtime.document([]),
            capabilities=self.runtime.capabilities, compile_definition=lambda _definition: None,
            bridge=FrameBoundaryRuntimeBridge())

    def plan(self, **colors):
        return self.runtime.commit([], colors={**default_shared_colors(), "source": "map", **colors})

    def send(self, command) -> dict:
        """The listener's call, with a render loop beside it."""
        done = threading.Event()

        def render() -> None:
            while not done.wait(0.001):
                self.coordinator.process_pending()
        thread = threading.Thread(target=render)
        thread.start()
        try:
            return self.coordinator.handle_runtime_operation("colors", {"command": command})
        finally:
            done.set()
            thread.join()

    def test_a_command_moves_the_map_and_the_report_says_how(self) -> None:
        chosen = look(55, scheme="triad", distance=30, top="neighbors")
        report = self.send({"do": "go", "look": chosen, "seconds": 4, "way": "around"})
        self.assertEqual((report["source"], report["run_id"], report["revision"]), ("map", "7", 3))
        self.assertEqual((report["look"], report["home"]), (chosen, look()))
        point = {"strength": 1.0, "light": 1.0}
        self.assertEqual(report["bottom"], {"from": {"hue": 250.0, **point}, "to": {"hue": 415.0, **point},
                                            "way": "around", "seconds": 4.0, "elapsed": 0.0})
        self.assertEqual(report["top"]["to"]["hue"], 465.0)
        self.assertEqual((report["turns"]["from"], report["turns"]["to"]), ([-50.0, 50.0, 50.0], [-150.0, 150.0, 150.0]))
        self.assertEqual(report["preview"], preview(look_of(chosen)))
        self.assertEqual((report["blend"]["to"], report["dim"]["to"]), ([0.0, 0.5, 1.0] * 4, [0.0]))
        self.assertEqual([stop["position"] for stop in report["preview"]["color1"]][::4], [0.0, 0.5, 1.0])
        self.runtime.clock.now += 1.5
        # Reading needs no frame, and neither does a preview: nothing answers the bridge here.
        read = self.coordinator.handle_runtime_operation
        self.assertEqual(read("colors", {"command": None})["top"]["elapsed"], 1.5)
        shown = read("colors", {"command": {"do": "preview", "look": look(120)}})
        self.assertEqual((shown["preview"], shown["look"]), (preview(look_of(look(120))), chosen))
        self.assertEqual(self.send({"do": "home", "seconds": 0, "way": "cut"})["look"], look())

    def test_with_a_theme_there_is_nothing_to_steer(self) -> None:
        self.active.stage(self.plan(source="theme"))
        self.active.begin_frame()
        self.assertEqual(self.coordinator.handle_runtime_operation("colors", {})["source"], "theme")
        with self.assertRaisesRegex(RuntimeControlError, "come from a theme"):
            self.send({"do": "home", "seconds": 0, "way": "cut"})

    def test_the_scheme_that_showed_with_a_theme_is_there_on_the_wheel(self) -> None:
        # Steered to a tetrad, then a mood with a theme has the scheme of the start.
        self.send({"do": "go", "look": look(55, scheme=TETRAD), "seconds": 0, "way": "cut"})
        for source in ("theme", "map"):
            self.active.stage(self.plan(source=source))
            self.active.begin_frame()
        shown = self.coordinator.handle_runtime_operation("colors", {})["look"]
        self.assertEqual((shown["scheme"], shown["points"]), (look()["scheme"], look(55)["points"]))

    def test_bad_commands_are_refused_before_the_render_thread(self) -> None:
        go = {"do": "go", "look": look(), "seconds": 1, "way": "dip"}
        nudge = {"do": "nudge", "point": "both", "kind": "warmer", "seconds": 1, "way": "dip"}
        for command, path in (
            ([], "command"), ({}, "command.do"), ({"do": "spin"}, "command.do"), ({"do": []}, "command.do"),
            ({**go, "more": 1}, "command"), ({"do": "go"}, "command"), ({**go, "way": []}, "command.way"),
            ({**go, "seconds": 601}, "command.seconds"), ({**go, "seconds": float("nan")}, "command.seconds"),
            ({"do": "freeze"}, "command"), ({"do": "freeze", "on": 1}, "command.on"),
            ({**nudge, "kind": "louder"}, "command.kind"), ({**nudge, "point": "left"}, "command.point"),
            ({**go, "look": 1}, "command.look"), ({**go, "look": {}}, "command.look"),
            *(({**go, "look": {**look(), **change}}, f"command.look.{field}") for change, field in BAD_LOOKS),
        ):
            with self.subTest(command=command), self.assertRaises(RuntimeControlError) as caught:
                parse_steering(command)
            self.assertEqual((caught.exception.code, caught.exception.path), ("invalid_value", path))
        self.assertEqual(set(COMMANDS), {"go", "nudge", "home", "preview", "freeze", "shuffle", "beat"})

    def test_the_preview_is_worked_out_once_per_look(self) -> None:
        report, colors = SteeringReport(), self.active.active.colors
        self.assertIs(report.of(colors)["preview"], report.of(colors)["preview"])


if __name__ == "__main__":
    import sys

    if "--write" in sys.argv:
        VECTORS.write_text(json.dumps(vectors()) + "\n")
    else:
        unittest.main()
