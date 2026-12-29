"""The clock layer type: settings, text, placement, per-frame cost, and layering."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest import mock

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("clock layer tests require NumPy") from exc


ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

from matrix_controller.definitions import NETWORK_TIME_ZONE  # noqa: E402

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_music_automata import RecordingCanvas, _Runtime, automata_layer  # noqa: E402
from core import clock_layer  # noqa: E402
from core.clock_layer import (  # noqa: E402
    CLOCK_LAYER_TYPE,
    GLYPHS,
    TIME_ZONES,
    ClockPresentation,
    default_clock_settings,
    normalize_clock_settings,
)
from core.layer_plan import LayerPlanCompilationError, LayerSettingsError  # noqa: E402
from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
from structural_control import StructuralValidationError  # noqa: E402


def at(hour: int, minute: int = 0, second: int = 0, day: int = 29) -> float:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=timezone.utc).timestamp()


def clock(when: float, **changes) -> ClockPresentation:
    settings = normalize_clock_settings(
        {**default_clock_settings(), **changes}, DIRECT_OUTPUT_PATH
    )
    layer = ClockPresentation(settings, zone=timezone.utc, now=lambda: when)
    layer.prepare(None)
    return layer


def lit(layer: ClockPresentation) -> set[tuple[int, int]]:
    return {(x, y) for x, y, *color in layer.pixels if any(color)}


def box(layer: ClockPresentation) -> tuple[int, int, int, int]:
    xs, ys = zip(*lit(layer))
    return min(xs), min(ys), max(xs), max(ys)


def clock_layer_document(layer_id: str = "clock", **changes) -> dict:
    return {
        "layer_id": layer_id, "layer_type": CLOCK_LAYER_TYPE,
        "analyzer_id": "main-audio", "visible": True,
        "settings": {**default_clock_settings(), **changes},
    }


class SettingsTests(unittest.TestCase):
    def test_defaults_are_valid_and_the_zones_match_the_controller(self) -> None:
        defaults = default_clock_settings()
        self.assertEqual(normalize_clock_settings(defaults, DIRECT_OUTPUT_PATH), defaults)
        self.assertEqual(TIME_ZONES, NETWORK_TIME_ZONE.choices)
        self.assertEqual(defaults["time_zone"], NETWORK_TIME_ZONE.default)

    def test_a_bad_value_names_its_field(self) -> None:
        for field, value in (
            ("time_format", "13-hour"), ("time_format", ["12-hour"]),
            ("show_seconds", 1), ("time_zone", "Mars/Base"), ("size", "huge"),
            ("brightness", 0.0), ("brightness", float("nan")), ("brightness", True),
            ("offset_x", 64), ("offset_y", 1.5),
        ):
            with self.subTest(field=field, value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_clock_settings(
                        {**default_clock_settings(), field: value}, DIRECT_OUTPUT_PATH
                    )
                self.assertEqual(caught.exception.field, field)

    def test_missing_or_unknown_fields_are_refused(self) -> None:
        settings = default_clock_settings()
        with self.assertRaisesRegex(LayerSettingsError, "unknown"):
            normalize_clock_settings({**settings, "glow": 1}, DIRECT_OUTPUT_PATH)
        settings.pop("size")
        with self.assertRaisesRegex(LayerSettingsError, "missing"):
            normalize_clock_settings(settings, DIRECT_OUTPUT_PATH)


class TextTests(unittest.TestCase):
    def shown(self, when: float, **changes) -> tuple:
        return clock(when, **changes)._shown[:3]

    def test_12_and_24_hour(self) -> None:
        for hour, twelve, twenty_four in (
            (0, ("12:05", "AM"), "00:05"), (9, ("9:05", "AM"), "09:05"),
            (12, ("12:05", "PM"), "12:05"), (21, ("9:05", "PM"), "21:05"),
        ):
            with self.subTest(hour=hour):
                self.assertEqual(self.shown(at(hour, 5))[:2], twelve)
                self.assertEqual(
                    self.shown(at(hour, 5), time_format="24-hour"), (twenty_four, "", "")
                )
        self.assertEqual(self.shown(at(9, 5), show_am_pm=False), ("9:05", "", ""))

    def test_seconds_and_date(self) -> None:
        self.assertEqual(
            self.shown(at(21, 5, 7), show_seconds=True, show_date=True),
            ("9:05:07", "PM", "TUE DEC 29"),
        )

    def test_the_time_zone_applies(self) -> None:
        runtime = _Runtime()
        for zone, expected in (("America/Denver", "19:00"), ("UTC", "02:00")):
            plan = runtime.commit([
                clock_layer_document(time_zone=zone, time_format="24-hour")])
            layer = plan.layers[0].presentation_state
            layer._now = lambda: at(2)
            layer.prepare(None)
            self.assertEqual(layer._shown[0], expected)

    def test_every_character_it_can_show_has_a_five_row_glyph(self) -> None:
        needed = set("0123456789: AMPM").union(*clock_layer._WEEKDAYS, *clock_layer._MONTHS)
        self.assertLessEqual(needed, set(GLYPHS))
        for character, rows in clock_layer._GLYPH_ROWS.items():
            split = rows.split()
            self.assertEqual(len(split), 5, character)
            self.assertEqual(len({len(row) for row in split}), 1, character)

    def test_the_colon_blinks_without_moving_the_digits(self) -> None:
        on = lit(clock(at(12, 0, 0), blink_colon=True))
        off = lit(clock(at(12, 0, 1), blink_colon=True))
        self.assertLess(off, on)
        self.assertEqual(len(on - off), 8)  # two 2x2 dots
        self.assertEqual(lit(clock(at(12, 0, 1))), on)


class PlacementTests(unittest.TestCase):
    def test_every_combination_fits_the_panel(self) -> None:
        for size in clock_layer.SIZES:
            for horizontal in clock_layer.HORIZONTALS:
                for vertical in clock_layer.VERTICALS:
                    for seconds in (False, True):
                        with self.subTest(size=size, h=horizontal, v=vertical, s=seconds):
                            options = dict(size=size, horizontal=horizontal, vertical=vertical,
                                           show_seconds=seconds, show_date=True)
                            layer = clock(at(22, 48, 58), **options)
                            # On a panel with room to spare, the same count is lit.
                            settings = {**default_clock_settings(), **options}
                            roomy = ClockPresentation(settings, width=200, height=200,
                                                      zone=timezone.utc, now=lambda: at(22, 48, 58))
                            roomy._scale = layer._scale
                            roomy.prepare(None)
                            self.assertEqual(len(lit(layer)), len(lit(roomy)))

    def test_corners_and_center(self) -> None:
        options = dict(time_format="24-hour", size="medium")  # 34 x 10
        when = at(20, 48)
        self.assertEqual(box(clock(when, **options, horizontal="left", vertical="top")),
                         (1, 1, 34, 10))
        self.assertEqual(box(clock(when, **options, horizontal="right", vertical="bottom")),
                         (29, 53, 62, 62))
        self.assertEqual(box(clock(when, **options, horizontal="center", vertical="middle")),
                         (15, 27, 48, 36))

    def test_nudges_move_it_and_cut_at_the_edge(self) -> None:
        options = dict(time_format="24-hour", horizontal="left", vertical="top")
        base = lit(clock(at(20, 48), **options))
        moved = lit(clock(at(20, 48), **options, offset_x=5, offset_y=-3))
        self.assertEqual(moved, {(x + 5, y - 3) for x, y in base if y >= 3})
        self.assertEqual(clock(at(20, 48), **options, offset_x=63, offset_y=63).pixels[1:], [])

    def test_a_size_that_does_not_fit_steps_down_and_holds_all_day(self) -> None:
        for hour in (9, 10):
            self.assertEqual(clock(at(hour), size="large")._scale, 3)
            self.assertEqual(clock(at(hour), size="large", show_seconds=True)._scale, 2)

    def test_backdrops_and_brightness(self) -> None:
        counts = {name: len(clock(at(9), backdrop=name).pixels) for name in clock_layer.BACKDROPS}
        self.assertEqual(counts["none"], len(lit(clock(at(9)))))
        self.assertLess(counts["none"], counts["outline"])
        self.assertLess(counts["outline"], counts["box"])
        layer = clock(at(9), backdrop="none", color="white", brightness=0.5)
        self.assertEqual({tuple(color) for _x, _y, *color in layer.pixels}, {(128, 128, 128)})


class LayerTests(unittest.TestCase):
    def test_the_layout_is_kept_until_the_text_changes(self) -> None:
        layer = clock(at(9, 5, 0))
        pixels = layer.pixels
        for when in (at(9, 5, 0) + 0.9, at(9, 5, 59)):
            layer._now = lambda when=when: when
            layer.prepare(None)
            self.assertIs(layer.pixels, pixels)
        layer._now = lambda: at(9, 6)
        layer.prepare(None)
        self.assertIsNot(layer.pixels, pixels)

    def test_order_decides_what_is_on_top(self) -> None:
        runtime = _Runtime()
        runtime.feed(np.zeros(512))
        document = clock_layer_document(size="large", backdrop="none")
        names = {}
        for layers in ([runtime.bars, document], [document, runtime.bars]):
            plan = runtime.commit(layers)
            bars = next(item for item in plan.layers if item.layer_id == "bars")
            plan.prepare_frame()
            bars.presentation_state.smoothed_bars()[:] = 1.0  # bars fill the panel
            canvas = RecordingCanvas()
            plan.draw_frame(canvas)
            cell = next(item.presentation_state for item in plan.layers
                        if item.layer_id == "clock").pixels[0]
            names[layers[-1]["layer_id"]] = canvas.pixels[cell[:2]] == cell[2:]
        self.assertEqual(names, {"clock": True, "bars": False})

    def test_it_runs_alone_and_does_not_start_the_signals_detector(self) -> None:
        runtime = _Runtime()
        plan = runtime.commit([clock_layer_document()])
        self.assertFalse(runtime.processor.signals_active)
        runtime.feed(np.zeros(512))
        self.assertEqual(plan.prepare_frame().shape, (0,))
        canvas = RecordingCanvas()
        plan.draw_frame(canvas)
        self.assertTrue(canvas.pixels)
        runtime.commit([runtime.bars, automata_layer(), clock_layer_document()])

    def test_structure_errors(self) -> None:
        runtime = _Runtime()
        with self.assertRaises(StructuralValidationError) as caught:
            runtime.document([clock_layer_document(size="huge")])
        self.assertEqual(caught.exception.path, "structure.layers[0].settings.size")
        with self.assertRaises(StructuralValidationError):
            runtime.document([clock_layer_document()], backend=PILLOW_BULK_OUTPUT_PATH)
        with mock.patch.object(clock_layer, "ZoneInfo", side_effect=KeyError("x")):
            with self.assertRaisesRegex(LayerPlanCompilationError, "time zone") as failed:
                runtime.commit([clock_layer_document()])
        self.assertEqual(failed.exception.layer_id, "clock")


if __name__ == "__main__":
    unittest.main()
