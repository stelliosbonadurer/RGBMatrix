"""The album-art layer: settings, drawing, when it looks a song up, and the helper."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import math
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
    from PIL import Image
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("album art tests require NumPy and Pillow") from exc

ROOT = Path(__file__).resolve().parent.parent
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_music_automata import RecordingCanvas, _Runtime  # noqa: E402
from core import song_helper  # noqa: E402
from core.album_art_layer import (  # noqa: E402
    ALBUM_ART_LAYER_TYPE,
    AlbumArtPresentation,
    default_album_art_settings,
    normalize_album_art_settings,
)
from core.layer_plan import LayerSettingsError  # noqa: E402
from core.output import DIRECT_OUTPUT_PATH, PILLOW_BULK_OUTPUT_PATH  # noqa: E402
from core.song_finder import (  # noqa: E402
    FOUND, LISTENING, NOT_ALLOWED, OFF, UNAVAILABLE, Cover, LookupSchedule, SongFinder,
    SongHelper, level_db,
)
from structural_control import StructuralValidationError  # noqa: E402

LOUD, SILENT = -20.0, -math.inf
RED = bytes((200, 40, 0)) * 64 * 64


def document(layer_id: str = "art", **changes) -> dict:
    return {
        "layer_id": layer_id, "layer_type": ALBUM_ART_LAYER_TYPE,
        "analyzer_id": "main-audio", "visible": True,
        "settings": {**default_album_art_settings(), **changes},
    }


class Canvas(RecordingCanvas):
    def __init__(self) -> None:
        super().__init__()
        self.images: list[tuple] = []

    def SetImage(self, image, x: int = 0, y: int = 0) -> None:
        self.images.append((image, x, y))


class FakeFinder:
    def __init__(self, cover: Cover | None = None, state: str = LISTENING) -> None:
        self.cover, self.state, self.wants, self.now = cover, state, 0, 0.0

    def want(self) -> float:
        self.wants += 1
        return self.now


class FakeHelper:
    def __init__(self, *replies: dict) -> None:
        self.replies, self.asked = list(replies), []
        self.closed, self.there = 0, True

    def installed(self) -> bool:
        return self.there

    def ask(self, pcm: bytes, rate: int) -> dict:
        self.asked.append((len(pcm) // 2, rate))
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def close(self) -> None:
        self.closed += 1


def match(key: str = "1", rgb: bytes = RED) -> dict:
    return {"status": "match", "key": key, "title": "T", "artist": "A",
            "art": base64.b64encode(rgb).decode()}


def shown(cover=None, state=LISTENING, **changes):
    settings = normalize_album_art_settings(
        {**default_album_art_settings(), **changes}, DIRECT_OUTPUT_PATH)
    finder = FakeFinder(cover, state)
    layer = AlbumArtPresentation(settings, finder)
    layer.prepare(None)
    canvas = Canvas()
    layer.draw(canvas)
    return layer, finder, canvas


class SettingsTests(unittest.TestCase):
    def test_defaults_are_valid_and_a_bad_value_names_its_field(self) -> None:
        defaults = default_album_art_settings()
        self.assertEqual(normalize_album_art_settings(defaults, DIRECT_OUTPUT_PATH), defaults)
        for field, value in (("size", "huge"), ("size", ["full"]), ("brightness", 0.0),
                             ("brightness", float("nan")), ("brightness", True),
                             ("show_listening", 1), ("vertical", "left"), ("new_only", 1),
                             ("new_seconds", 0.5), ("new_seconds", 301)):
            with self.subTest(field=field, value=value):
                with self.assertRaises(LayerSettingsError) as caught:
                    normalize_album_art_settings({**defaults, field: value}, DIRECT_OUTPUT_PATH)
                self.assertEqual(caught.exception.field, field)
        with self.assertRaisesRegex(LayerSettingsError, "unknown"):
            normalize_album_art_settings({**defaults, "glow": 1}, DIRECT_OUTPUT_PATH)
        with self.assertRaisesRegex(LayerSettingsError, "missing"):
            normalize_album_art_settings({"size": "full"}, DIRECT_OUTPUT_PATH)


class DrawingTests(unittest.TestCase):
    def test_a_cover_is_one_image_in_its_place(self) -> None:
        cover = Cover("1", "T", "A", RED)
        for changes, size, place in (
            ({}, 64, (0, 0)),
            ({"size": "small", "horizontal": "right", "vertical": "bottom"}, 24, (40, 40)),
            ({"size": "medium", "horizontal": "left", "vertical": "top"}, 32, (0, 0)),
            ({"size": "large"}, 48, (8, 8)),
        ):
            with self.subTest(changes=changes):
                _layer, _finder, canvas = shown(cover, FOUND, **changes)
                (image, x, y), = canvas.images
                self.assertEqual((image.mode, image.size, (x, y)), ("RGB", (size, size), place))
                self.assertFalse(canvas.pixels)

    def test_brightness_dims_it(self) -> None:
        _layer, _finder, canvas = shown(Cover("1", "T", "A", RED), FOUND, brightness=0.5)
        self.assertEqual(canvas.images[0][0].getpixel((30, 30)), (100, 20, 0))

    def test_the_image_is_made_once_per_cover(self) -> None:
        layer, finder, _canvas = shown(Cover("1", "T", "A", RED), FOUND)
        image = layer._image
        layer.prepare(None)
        self.assertIs(layer._image, image)
        self.assertEqual(finder.wants, 2)
        finder.cover = Cover("2", "T", "A", RED)
        layer.prepare(None)
        self.assertIsNot(layer._image, image)

    def test_only_a_new_album_shows_and_only_for_its_seconds(self) -> None:
        cover = Cover("1", "T", "A", RED, album_at=100.0)

        def images(layer, finder, age):
            finder.now = 100.0 + age
            layer.prepare(None)
            canvas = Canvas()
            layer.draw(canvas)
            self.assertFalse(canvas.pixels)  # no listening note in the cover's place
            return len(canvas.images)

        layer, finder, _canvas = shown(cover, FOUND, new_only=True, new_seconds=15.0)
        self.assertEqual([images(layer, finder, age) for age in (0, 14.9, 15, 600)], [1, 1, 0, 0])
        finder.cover = Cover("2", "T", "A", RED[::-1], album_at=700.0)
        self.assertEqual(images(layer, finder, 600), 1)
        layer, finder, _canvas = shown(cover, FOUND)  # off, the default: always
        self.assertEqual(images(layer, finder, 600), 1)

    def test_the_note_follows_the_state(self) -> None:
        listening = set(shown()[2].pixels)
        missing = shown(state=UNAVAILABLE)[2].pixels
        self.assertTrue(listening)
        self.assertLess(listening, set(missing))
        self.assertIn((150, 0, 0), missing.values())
        self.assertEqual(shown(state=NOT_ALLOWED)[2].pixels, missing)
        self.assertFalse(shown(state=OFF)[2].pixels)
        self.assertFalse(shown(show_listening=False)[2].pixels)
        self.assertFalse(shown(Cover("1", "T", "A", None), FOUND)[2].pixels)


class ScheduleTests(unittest.TestCase):
    """A quarter-second at a time; ``run`` returns when each lookup happened."""

    def setUp(self) -> None:
        self.schedule, self.now, self.cleared = LookupSchedule(), 1000.0, False

    def run_for(self, seconds: float, level: float, status: str = "match") -> list[tuple]:
        start, asked = self.now, []
        while self.now < start + seconds:
            self.cleared = self.schedule.level(self.now, level)
            sample = self.schedule.sample_seconds(self.now)
            if sample is not None:
                asked.append((self.now - start, sample))
                self.cleared = self.schedule.answered(self.now, status)
            self.now += 0.25
        return asked

    def test_a_song_is_looked_up_after_six_seconds_then_once_a_minute(self) -> None:
        self.assertEqual(self.run_for(130, LOUD), [(6.0, 6.0), (66.0, 12.0), (126.0, 12.0)])

    def test_silence_asks_nothing_and_clears_the_cover(self) -> None:
        self.assertEqual(self.run_for(300, SILENT), [])
        self.run_for(10, LOUD)
        self.assertEqual(self.run_for(9, SILENT), [])
        self.assertFalse(self.cleared)
        self.run_for(2, SILENT)
        self.assertTrue(self.cleared)

    def test_a_gap_looks_up_the_next_song_from_its_own_sound(self) -> None:
        self.run_for(40, LOUD)
        self.run_for(1, SILENT)
        self.assertEqual(self.run_for(20, LOUD), [(6.0, 6.0)])

    def test_gaps_right_after_a_lookup_wait_their_turn(self) -> None:
        asked = []
        for _ in range(60):  # speech: two seconds, then a breath
            asked += self.run_for(2, LOUD, "none")
            self.run_for(0.75, -60.0)
        self.assertLessEqual(len(asked), 6)  # in 165 s

    def test_misses_back_off_and_three_clear_the_cover(self) -> None:
        self.run_for(7, LOUD, "none")
        times = [round(when) for when, _ in self.run_for(1200, LOUD, "none")]
        self.assertEqual(times, [7, 27, 87, 207, 507, 807, 1107])
        schedule = LookupSchedule()
        self.assertFalse(schedule.answered(0.0, "none"))
        self.assertFalse(schedule.answered(4.0, "none"))
        self.assertTrue(schedule.answered(8.0, "none"))

    def test_music_over_room_noise_is_noticed_after_misses(self) -> None:
        self.run_for(900, -60.0, "none")
        asked = self.run_for(30, -35.0)
        self.assertEqual(asked[0], (6.0, 6.0))

    def test_a_refusal_waits_through_gaps_and_keeps_the_cover(self) -> None:
        self.run_for(7, LOUD, "limited")
        self.assertFalse(self.cleared)
        self.run_for(1, SILENT)
        asked = self.run_for(480, LOUD, "limited")
        self.assertGreater(asked[0][0], 10)
        waits = [round(b[0] - a[0]) for a, b in zip(asked, asked[1:])]
        self.assertEqual(waits, [30, 60, 120])


class FinderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = _Runtime()
        self.audio = self.runtime.processor
        self.now = 1000.0

    def finder(self, *replies: dict) -> SongFinder:
        finder = SongFinder(self.audio, helper=FakeHelper(*replies), clock=lambda: self.now)
        finder._thread = object()  # want() starts no thread; the test calls step()
        finder.allow(True)
        return finder

    def play(self, finder: SongFinder, seconds: float, level: float = 0.3, want=True) -> None:
        rate, block = self.audio.sample_rate, self.audio.audio_settings.callback_size
        samples = np.full((block, 1), level, dtype=np.float32)
        owed = 0.0
        for _ in range(int(seconds / 0.25)):
            owed += 0.25 * rate / block
            while owed >= 1:
                self.audio._audio_callback(samples, block, None, None)
                owed -= 1
            if want:
                finder.want()
            finder.step()
            self.now += 0.25

    def test_it_finds_keeps_and_drops_a_cover(self) -> None:
        finder = self.finder(match("1"))
        self.play(finder, 5)
        self.assertEqual((finder.state, finder.cover), (LISTENING, None))
        self.play(finder, 3)
        cover = finder.cover
        self.assertEqual((finder.state, cover.rgb), (FOUND, RED))
        self.play(finder, 60)
        self.assertEqual(len(finder._helper.asked), 2)
        self.assertIs(finder.cover, cover)  # same song: not drawn again
        rate = self.audio.sample_rate
        for (count, asked_rate), seconds in zip(finder._helper.asked, (6, 12)):
            self.assertEqual(asked_rate, rate)
            self.assertAlmostEqual(count / rate, seconds, delta=0.3)
        self.play(finder, 11, level=0.0)
        self.assertEqual((finder.state, finder.cover), (LISTENING, None))

    def test_a_hidden_layer_stops_listening_and_frees_the_sound(self) -> None:
        finder = self.finder(match())
        self.play(finder, 8)
        self.play(finder, 6, want=False)
        self.assertEqual((finder.state, finder.cover, finder._helper.closed), (OFF, None, 1))
        self.assertIsNone(self.audio._recent)
        self.play(finder, 60, want=False)
        self.assertEqual(len(finder._helper.asked), 1)

    def test_without_shazamio_it_says_so_until_it_is_installed(self) -> None:
        finder = self.finder(match())
        finder._helper.there = False
        self.play(finder, 2)
        self.assertEqual((finder.state, self.audio._recent), (UNAVAILABLE, None))
        finder._helper.there = True
        self.play(finder, 8)
        self.assertEqual(finder.state, FOUND)

    def test_nothing_is_heard_or_sent_unless_the_switch_is_on(self) -> None:
        finder = SongFinder(self.audio, helper=FakeHelper(match()), clock=lambda: self.now)
        self.play(finder, 60)
        self.assertIsNone(finder._thread)
        self.assertEqual((finder.state, finder.status()), (NOT_ALLOWED, OFF))
        self.assertEqual((self.audio._recent, finder._helper.asked), (None, []))

        finder._thread = object()
        finder.allow(True)
        self.assertEqual(finder.status(), LISTENING)
        self.play(finder, 8)
        self.assertEqual((finder.state, finder.status()), (FOUND, FOUND))
        finder.allow(False)
        self.play(finder, 0.25)
        self.assertEqual((finder.state, finder.status(), finder.cover), (NOT_ALLOWED, OFF, None))
        self.assertEqual((self.audio._recent, finder._helper.closed), (None, 1))
        self.play(finder, 120)
        self.assertEqual(len(finder._helper.asked), 1)
        finder.allow(True)  # nothing shows it now
        self.now += 60
        self.assertEqual(finder.status(), OFF)

    def test_turned_off_during_a_lookup_its_answer_is_dropped(self) -> None:
        finder = self.finder(match())
        ask = finder._helper.ask

        def answer(*request):
            finder.allow(False)
            return ask(*request)

        finder._helper.ask = answer
        self.play(finder, 8)
        self.assertEqual((len(finder._helper.asked), finder.cover, finder.colors), (1, None, None))

    def test_the_status_says_why_there_is_no_song(self) -> None:
        finder = self.finder({"status": "limited"}, {"status": "error"}, match())
        self.play(finder, 7)
        self.assertEqual((finder.state, finder.status()), (LISTENING, "limited"))
        self.play(finder, 16)
        self.assertEqual(finder.status(), "error")
        self.play(finder, 60)
        self.assertEqual(finder.status(), FOUND)
        finder._helper.there = False
        self.play(finder, 1)
        self.assertEqual(finder.status(), UNAVAILABLE)

    def test_a_crash_is_reported_as_stopped(self) -> None:
        finder = self.finder()
        finder.step = lambda: 1 / 0
        with contextlib.redirect_stdout(io.StringIO()):
            finder._run()
        self.assertEqual((finder.state, finder.status()), (UNAVAILABLE, "stopped"))

    def test_an_album_is_new_when_its_picture_changes(self) -> None:
        other = RED[::-1]
        finder = self.finder(match("1"), match("2"), match("3", other), match("3", other))
        self.play(finder, 8)
        self.assertLess(self.now - finder.cover.album_at, 3)
        self.play(finder, 60)  # another song, same album
        self.assertEqual(finder.cover.key, "2")
        self.assertGreater(self.now - finder.cover.album_at, 60)
        self.play(finder, 60)
        self.assertEqual(finder.cover.key, "3")
        self.assertLess(self.now - finder.cover.album_at, 10)
        self.play(finder, 11, level=0.0)  # silence, then the same album again
        self.assertIsNone(finder.cover)
        self.play(finder, 10)
        self.assertEqual(finder.cover.key, "3")
        self.assertGreater(self.now - finder.cover.album_at, 20)
        self.play(finder, 6, want=False)  # the layer was hidden: it starts over
        self.play(finder, 8)
        self.assertLess(self.now - finder.cover.album_at, 3)

    def test_a_bad_reply_keeps_the_cover_and_waits(self) -> None:
        finder = self.finder(match("1"), match("2", b"short"), {"status": "limited"})
        self.play(finder, 8)
        self.play(finder, 70)
        self.assertEqual(finder.cover.key, "1")
        self.assertEqual(len(finder._helper.asked), 2)

    def test_the_kept_sound_is_bounded_and_not_copied_in_the_callback(self) -> None:
        self.audio.keep_recent(1.0)
        block = self.audio.audio_settings.callback_size
        for value in range(400):
            self.audio._audio_callback(np.full((block, 1), value, np.float32), block, None, None)
        self.assertIs(self.audio._recent[-1], self.audio.latest_samples)
        limit = math.ceil(self.audio.sample_rate / block)
        self.assertEqual(len(self.audio._recent), limit)
        self.assertEqual(self.audio.recent(9.0).size, limit * block)
        self.assertEqual(self.audio.recent(0.001)[0], 399)
        self.audio.keep_recent(0.0)
        self.assertEqual(self.audio.recent(1.0).size, 0)

    def test_levels(self) -> None:
        self.assertAlmostEqual(level_db(np.full(100, 0.1, np.float32)), -20.0, places=3)
        self.assertEqual(level_db(np.zeros(100, np.float32)), -math.inf)
        self.assertEqual(level_db(np.zeros(0, np.float32)), -math.inf)


class LayerTests(unittest.TestCase):
    def test_layers_share_one_finder_that_an_update_keeps(self) -> None:
        runtime = _Runtime()
        self.assertIsNone(runtime.processor.song_finder)
        plan = runtime.commit([document("one"), document("two", size="small"), runtime.bars])
        finder = runtime.processor.song_finder
        self.assertIsNone(finder._thread)  # nothing listens until a frame shows it
        runtime.commit([document("one", brightness=0.4)])
        self.assertIs(runtime.processor.song_finder, finder)
        finder._thread = object()
        finder.cover, finder.state = Cover("1", "T", "A", RED), FOUND
        runtime.feed(np.zeros(512))
        plan.prepare_frame()
        canvas = Canvas()
        plan.draw_frame(canvas)
        self.assertEqual([image.size for image, _x, _y in canvas.images], [(64, 64), (24, 24)])

    def test_direct_only(self) -> None:
        runtime = _Runtime()
        with self.assertRaises(StructuralValidationError):
            runtime.document([document()], backend=PILLOW_BULK_OUTPUT_PATH)
        with self.assertRaises(StructuralValidationError) as caught:
            runtime.document([document(size="huge")])
        self.assertEqual(caught.exception.path, "structure.layers[0].settings.size")


class HelperTests(unittest.TestCase):
    TRACK = {"key": "9", "title": "T", "subtitle": "A",
             "images": {"coverart": "https://is1-ssl.mzstatic.com/a/400x400cc.jpg"}}

    def test_only_apples_https_artwork_is_fetched(self) -> None:
        self.assertEqual(song_helper.cover_url(self.TRACK), self.TRACK["images"]["coverart"])
        for url in ("http://is1-ssl.mzstatic.com/a.jpg", "https://mzstatic.com.evil.example/a",
                    "https://evilmzstatic.com/a", "file:///etc/passwd", "https://[", None, 3):
            with self.subTest(url=url):
                self.assertIsNone(song_helper.cover_url({"images": {"coverart": url}}))
        self.assertIsNone(song_helper.cover_url({"images": []}))

    def test_a_cover_is_cropped_square_to_64(self) -> None:
        wide = Image.new("RGB", (300, 100), (0, 0, 255))
        wide.paste((255, 0, 0), (100, 0, 200, 100))
        data = io.BytesIO()
        wide.save(data, "PNG")
        self.assertEqual(song_helper.cover_pixels(data.getvalue()), bytes((255, 0, 0)) * 4096)

    def test_look_up_answers(self) -> None:
        fetched = []

        async def fetch(url):
            fetched.append(url)
            data = io.BytesIO()
            Image.new("RGB", (80, 80), (1, 2, 3)).save(data, "PNG")
            return data.getvalue()

        async def ask(answer, covers):
            async def recognize(wav):
                self.assertEqual(wav[:4], b"RIFF")
                return answer
            return await song_helper.look_up(b"\0\0" * 10, 48000, recognize, covers)

        original, song_helper.fetch = song_helper.fetch, fetch
        self.addCleanup(setattr, song_helper, "fetch", original)
        covers: dict = {}
        self.assertEqual(asyncio.run(ask({"matches": []}, covers)), {"status": "none"})
        for _ in range(2):
            reply = asyncio.run(ask({"track": self.TRACK}, covers))
            self.assertEqual((reply["status"], reply["key"]), ("match", "9"))
            self.assertEqual(base64.b64decode(reply["art"]), bytes((1, 2, 3)) * 4096)
        self.assertEqual(len(fetched), 1)  # a recheck of the same song reuses it

    def test_the_process_protocol(self) -> None:
        # The real helper text with the network part replaced.
        source = SongHelper()._source.rsplit("if __name__", 1)[0] + (
            "import os\n"
            "class Limited(Exception): pass\n"
            "async def recognize(wav):\n"
            "    if len(wav) == 44 + 2: raise Limited('https://secret')\n"
            "    if len(wav) == 44 + 4: raise OSError('https://secret')\n"
            "    if len(wav) == 44 + 6: os._exit(1)\n"
            "    print('noise on stdout')\n"
            "    return {'track': {'key': 5, 'title': str(sorted(os.environ)), 'subtitle': 'A'}}\n"
            "recognizer = lambda: (recognize, Limited)\n"
            "main()\n"
        )
        helper = SongHelper(sys.executable, source)
        self.addCleanup(helper.close)
        self.assertTrue(helper.installed())
        reply = helper.ask(b"\0\0" * 100_000, 48000)
        self.assertEqual((reply["status"], reply["key"], reply["art"]), ("match", "5", None))
        self.assertNotIn("RGB_MATRIX", reply["title"])
        self.assertNotIn("HOME", reply["title"])
        process = helper._process
        self.assertEqual(helper.ask(b"\0\0", 48000)["status"], "limited")
        self.assertEqual(helper.ask(b"\0\0" * 2, 48000),
                         {"status": "error", "message": "OSError"})
        self.assertIs(helper._process, process)
        self.assertEqual(helper.ask(b"\0\0" * 3, 48000)["status"], "error")  # it died
        self.assertEqual(helper.ask(b"\0\0" * 9, 48000)["status"], "match")  # and is back
        self.assertFalse(SongHelper("/nonexistent/python").installed())
        self.assertEqual(SongHelper("/nonexistent/python").ask(b"", 1)["status"], "error")

    def test_the_helper_stands_alone(self) -> None:
        source = (FFT_ROOT / "core" / "song_helper.py").read_text(encoding="utf-8")
        for name in ("from core", "import core", "numpy", "matrix_controller"):
            self.assertNotIn(f"\n{name}", source)
        self.assertEqual(json.loads(json.dumps(SongHelper()._source)), source)


if __name__ == "__main__":
    unittest.main()
