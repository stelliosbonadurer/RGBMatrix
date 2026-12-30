"""Bars drawn as native lines give the same picture as pixel by pixel."""

from __future__ import annotations

from pathlib import Path
import sys
import types
import unittest
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("bar line tests require NumPy") from exc


ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_music_automata import _Runtime  # noqa: E402
from config.settings import Settings  # noqa: E402
from themes import get_theme, list_themes  # noqa: E402
from core.matrix_app import MatrixApp  # noqa: E402
from visualizers import bars_unified, lines  # noqa: E402
from visualizers.bars_unified import BarsUnifiedVisualizer  # noqa: E402


SIZE = 64


class PixelCanvas:
    """Counts the calls, and refuses what is off the panel or not a whole number."""

    def __init__(self) -> None:
        self.pixels = np.zeros((SIZE, SIZE, 3), np.uint8)
        self.pixel_calls = self.line_calls = 0

    def Clear(self) -> None:
        self.pixels.fill(0)

    def _set(self, x, y, color) -> None:
        assert 0 <= x < SIZE and 0 <= y < SIZE, (x, y)
        self.pixels[y, x] = color

    def SetPixel(self, x, y, *color) -> None:
        self.pixel_calls += 1
        self._set(x, y, color)


def draw_line(canvas, x0, y0, x1, y1, color) -> None:
    canvas.line_calls += 1
    assert all(type(value) is int for value in (x0, y0, x1, y1, *color)), (x0, y0, x1, y1, color)
    assert (x0 == x1 and y0 <= y1) or (y0 == y1 and x0 <= x1), (x0, y0, x1, y1)
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            canvas._set(x, y, color)


def bars_visualizer(theme, gradient: bool, overflow: bool, shadow: bool = False):
    settings = Settings()
    settings.shadow.enabled = shadow
    visualizer = BarsUnifiedVisualizer(SIZE, SIZE, settings)
    visualizer.set_theme(theme)
    visualizer.gradient_mode, visualizer.overflow_mode = gradient, overflow
    return visualizer


def picture(visualizer, bars, *, as_lines: bool) -> PixelCanvas:
    canvas = PixelCanvas()
    with mock.patch.object(
        bars_unified, "line_drawer", lambda _canvas: draw_line if as_lines else None
    ):
        visualizer.draw(canvas, bars)
    return canvas


def still(name: str, brightness: float = 1.0):
    theme = get_theme(name, brightness_boost=brightness)
    if hasattr(theme, "toggle_frozen"):
        theme.reseed_start_hue(0.3)
        theme.toggle_frozen()
        theme._elapsed_offset = 0.0
    return theme


def scenes() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(6)
    edges = np.array([0.0, -0.5, np.nan, 1 / 64, 0.99, 1.0, 1.0001, 65 / 64, 2.0, 2.02, 5.5, 0.0])
    return {name: values.astype(np.float32) for name, values in {
        "silent": np.zeros(SIZE), "full": np.ones(SIZE), "one bar": np.eye(SIZE)[63] * 0.4,
        "first bar": np.eye(SIZE)[0] * 1.7, "smooth": np.hanning(SIZE) * 2.6,
        "jagged": rng.random(SIZE) * 0.9, "jagged overflow": rng.random(SIZE) * 3.5,
        "edges": np.resize(edges, SIZE),
    }.items()}


class SamePictureTests(unittest.TestCase):
    def test_every_theme_and_mode_draws_the_same_pixels(self) -> None:
        for name in list_themes():
            for gradient in (False, True):
                for overflow in (False, True):
                    visualizer = bars_visualizer(still(name, 0.7), gradient, overflow)
                    for scene, bars in scenes().items():
                        with self.subTest(
                            theme=name, gradient=gradient, overflow=overflow, scene=scene
                        ):
                            expected = picture(visualizer, bars, as_lines=False)
                            actual = picture(visualizer, bars, as_lines=True)
                            np.testing.assert_array_equal(actual.pixels, expected.pixels)
                            if not (gradient and visualizer.theme.gradient_axis is None):
                                self.assertEqual(actual.pixel_calls, 0)

    def test_a_theme_is_as_even_along_its_other_way_as_it_says(self) -> None:
        ratios = [n / 13 for n in range(14)]
        both = set()
        for name in list_themes():
            theme = still(name)
            with self.subTest(theme=name):
                self.assertIn(theme.gradient_axis, ("height", "column", None))
                for layer in range(4):
                    if theme.gradient_axis == "height":
                        for height in ratios:
                            self.assertEqual(len({
                                theme.get_overflow_color(layer, height, column) for column in ratios
                            }), 1)
                            self.assertEqual(
                                len({theme.get_color(height, column) for column in ratios}), 1)
                    elif theme.gradient_axis == "column":
                        for column in ratios:
                            self.assertEqual(len({
                                theme.get_overflow_color(layer, height, column) for height in ratios
                            }), 1)
                            self.assertEqual(
                                len({theme.get_color(height, column) for height in ratios}), 1)
                    else:
                        both.add(name)
        self.assertEqual(both, {"dynamic_lateral_gradient"})  # the only one left on pixels

    def test_lines_take_far_fewer_calls(self) -> None:
        for name, gradient, most in (("ocean", False, 64), ("ocean", True, 300), ("rainbow", True, 128)):
            with self.subTest(theme=name, gradient=gradient):
                visualizer = bars_visualizer(still(name), gradient, True)
                bars = scenes()["smooth"]
                self.assertGreater(picture(visualizer, bars, as_lines=False).pixel_calls, 2000)
                self.assertLessEqual(picture(visualizer, bars, as_lines=True).line_calls, most)

    def test_shadows_keep_the_pixel_path(self) -> None:
        visualizer = bars_visualizer(still("ocean"), True, True, shadow=True)
        canvas = picture(visualizer, scenes()["smooth"], as_lines=True)
        self.assertEqual(canvas.line_calls, 0)
        self.assertGreater(visualizer.shadow_buffer.max(), 0.0)

    def test_a_compiled_layer_draws_with_them(self) -> None:
        runtime = _Runtime()
        runtime.bars["settings"].update(gradient=True, auto_level=True)
        plan = runtime.commit([runtime.bars])
        tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(512) / 44_100)
        for _ in range(30):
            runtime.clock.now += 1 / 60
            runtime.feed(tone)
            plan.prepare_frame()
        canvas = PixelCanvas()
        with mock.patch.object(bars_unified, "line_drawer", lambda _canvas: draw_line):
            plan.draw_frame(canvas)
        self.assertGreater(canvas.line_calls, 0)
        self.assertEqual(canvas.pixel_calls, 0)


class LineDrawerTests(unittest.TestCase):
    def test_only_the_panels_own_canvas_takes_lines(self) -> None:
        class FrameCanvas:
            pass

        calls = []
        graphics = types.SimpleNamespace(
            Color=lambda *color: ("color", *color), DrawLine=lambda *args: calls.append(args))
        with mock.patch.multiple(lines, _canvas_type=None, _graphics=None):
            lines.use_native_lines(FrameCanvas, graphics)
            self.assertIsNone(lines.line_drawer(PixelCanvas()))
            canvas = FrameCanvas()
            lines.line_drawer(canvas)(canvas, 1, 2, 1, 9, (10, 20, 30))
        self.assertEqual(calls, [(canvas, 1, 2, 1, 9, ("color", 10, 20, 30))])

    def test_the_app_hands_the_panel_library_over(self) -> None:
        class FrameCanvas:
            pass

        class Matrix:
            def __init__(self, options) -> None:
                pass

            def CreateFrameCanvas(self):
                return FrameCanvas()

        library = types.ModuleType("rgbmatrix")
        library.RGBMatrix, library.FrameCanvas = Matrix, FrameCanvas
        library.RGBMatrixOptions = types.SimpleNamespace
        library.graphics = types.SimpleNamespace()
        with mock.patch.dict(sys.modules, {"rgbmatrix": library}), \
                mock.patch.multiple(lines, _canvas_type=None, _graphics=None), \
                mock.patch.object(sys, "argv", ["fft"]):
            app = MatrixApp()
            self.assertTrue(app.initialize_matrix())
            self.assertIsNotNone(lines.line_drawer(app.canvas))

    def test_without_the_panel_library_there_are_none(self) -> None:
        with mock.patch.multiple(lines, _canvas_type=None, _graphics=None):
            self.assertIsNone(lines.line_drawer(PixelCanvas()))


if __name__ == "__main__":
    unittest.main()
