"""The beat (ADR-0021): following it, when it runs, and what it does to the colors."""

from __future__ import annotations

import unittest

try:
    import numpy as np
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the beat tests require NumPy") from exc

# First: it imports the FFT core with a stand-in for sounddevice.
from tests.test_fft_layer_analysis import add, processor  # noqa: E402
from tests.test_fft_color_motion import RATE, _Playing, music  # noqa: E402
from color_steering import COMMANDS, SteeringReport, parse_steering  # noqa: E402
from core.beat_table import COVARIANCE, MEAN  # noqa: E402
from core.beat_tracker import ARM_SECONDS, SURE, Beat, BeatClock  # noqa: E402
from core.color_motion import PULSE_HUE, PULSE_SPACING, PULSE_STRENGTH, WAIT_PART  # noqa: E402
from core.shared_colors import MUSIC_DEFAULTS, default_shared_colors, normalize_shared_colors  # noqa: E402
from core.setting_checks import LayerSettingsError  # noqa: E402
from matrix_controller.runtime_transport import RuntimeControlError  # noqa: E402
from themes.parts import COLOR1  # noqa: E402

LAUNCHES = (
    {},  # overlapping, 512 samples after every 256
    {"capture_block_size": 128, "max_hop_size": 128},
    {"analysis_method": "separate", "capture_block_size": 512},
    {"block_size": 8192, "analysis_method": "separate", "capture_block_size": 512},
    {"block_size": 8192, "analysis_method": "per_frequency"},
)


def drums(bpm: float, seconds: float, volume: float = 1.0) -> np.ndarray:
    """A kick on each beat, a hat on it and between two, and a little noise."""
    random = np.random.default_rng(5)
    t = np.arange(round(seconds * RATE)) / RATE
    beat = t % (60 / bpm)
    half = t % (30 / bpm)
    kick = np.sin(2 * np.pi * (50 * beat + 3 * (1 - np.exp(-25 * beat)))) * np.exp(-9 * beat)
    noise = random.standard_normal(len(t))
    return (volume * (0.3 * kick + 0.04 * noise * np.exp(-60 * half) + 0.0005 * noise)).astype(np.float32)


class _Listening:
    """An ``AudioProcessor`` whose clock is the sound's."""

    def __init__(self, **audio) -> None:
        self.owner = processor(**audio)
        self.now = 0.0
        self.tracker = self.owner.beats
        self.tracker.clock = lambda: self.now

    def play(self, samples: np.ndarray, want: bool = True, skip=lambda _block: False) -> list[Beat]:
        size, known = self.owner.audio_settings.callback_size, []
        for block, start in enumerate(range(0, len(samples) - size + 1, size)):
            self.now += size / RATE
            if want:
                self.tracker.want()
            self.owner._audio_callback(samples[start:start + size].reshape(-1, 1), size, None, None)
            if skip(block):
                continue  # the worker was busy
            self.owner._process_latest_samples_once()
            if self.tracker.beat is not None and (not known or known[-1] is not self.tracker.beat):
                known.append(self.tracker.beat)
        return known


def off(known: list[Beat], bpm: float, after: float) -> float:
    """How far from the beat of a sound that began at 0, at most, in seconds."""
    period = 60 / bpm
    apart = [((beat.at / period - beat.place + 0.5) % 1.0 - 0.5) * period for beat in known if beat.at > after]
    return max(abs(each) for each in apart)


class TrackerTests(unittest.TestCase):
    def test_it_finds_the_tempo_and_the_beat_with_every_analysis(self) -> None:
        for audio in LAUNCHES:
            with self.subTest(audio=audio):
                known = _Listening(**audio).play(drums(124, 12))
                self.assertGreater(known[-1].confidence, SURE)
                self.assertAlmostEqual(60 / known[-1].seconds, 124, delta=2)
                self.assertLess(off(known, 124, 8), 0.05)

    def test_neither_the_volume_nor_a_busy_worker_matters(self) -> None:
        quiet = _Listening().play(drums(112, 12, 0.03))
        self.assertAlmostEqual(60 / quiet[-1].seconds, 112, delta=2)
        late = _Listening().play(drums(112, 12), skip=lambda block: block % 7 in (2, 3, 4))
        self.assertAlmostEqual(60 / late[-1].seconds, 112, delta=2)
        self.assertLess(off(late, 112, 8), 0.05)

    def test_it_counts_up_one_by_one(self) -> None:
        known = _Listening().play(drums(120, 12))
        places = np.array([beat.place for beat in known if beat.at > 6])
        self.assertAlmostEqual(places[-1] - places[0], 12, delta=0.2)
        self.assertGreater(np.diff(places).min(), -0.02)

    def test_a_new_tempo_is_followed_within_seconds(self) -> None:
        listening = _Listening()
        listening.play(drums(120, 10))
        known = listening.play(drums(98, 9))
        self.assertAlmostEqual(60 / known[-1].seconds, 98, delta=2)
        self.assertGreater(known[-1].confidence, SURE)

    def test_noise_and_a_held_chord_have_no_beat(self) -> None:
        noise = 0.05 * np.random.default_rng(2).standard_normal(15 * RATE).astype(np.float32)
        t = np.arange(15 * RATE) / RATE
        chord = 0.05 * sum(np.sin(2 * np.pi * hertz * t) for hertz in (220, 277, 330)).astype(np.float32)
        for sound in (noise, chord):
            self.assertLess(max(beat.confidence for beat in _Listening().play(sound)), 0.5)

    def test_after_a_silence_it_starts_over(self) -> None:
        listening = _Listening()
        before = listening.play(drums(120, 8))[-1]
        listening.play(np.zeros(3 * RATE, dtype=np.float32))
        self.assertIsNone(listening.tracker.want())
        after = listening.play(drums(140, 9))
        self.assertLess(after[0].confidence, 0.2)
        self.assertGreater(after[-1].song, before.song)
        self.assertAlmostEqual(60 / after[-1].seconds, 140, delta=3)

    def test_a_short_rest_changes_nothing(self) -> None:
        listening = _Listening()
        listening.play(drums(120, 10))
        known = listening.play(np.zeros(RATE, dtype=np.float32))
        self.assertGreater(known[-1].confidence, 0.5)
        self.assertLess(off(known, 120, 0), 0.06)

    def test_it_runs_only_while_someone_asks(self) -> None:
        listening = _Listening()
        listening.play(drums(120, 1), want=False)
        self.assertIsNone(listening.tracker.beat)
        listening.play(drums(120, 1))
        last = listening.tracker.beat
        self.assertIsNotNone(last)
        listening.play(drums(120, ARM_SECONDS + 1), want=False)
        self.assertLess(listening.tracker.beat.at - last.at, ARM_SECONDS + 0.1)
        self.assertIsNone(listening.tracker.want())  # that is old by now

    def test_it_adds_one_transform_or_none_and_leaves_the_bars_alone(self) -> None:
        for audio, added in (({}, 0), ({"block_size": 2048}, 1)):
            with self.subTest(audio=audio):
                listening = _Listening(**audio)
                sound = drums(120, 1)
                made = []
                real = np.fft.rfft
                try:
                    np.fft.rfft = lambda *args, **more: made.append(1) or real(*args, **more)
                    listening.play(sound, want=False)
                    alone = len(made)
                    listening.play(sound)
                finally:
                    np.fft.rfft = real
                self.assertAlmostEqual((len(made) - alone) / alone, 1 + added, delta=0.02)
        bars = []
        for want in (False, True):
            listening = _Listening(**audio)
            view = add(listening.owner, {})
            listening.play(sound, want=want)
            bars.append(view.get_fft_magnitudes().copy())
        np.testing.assert_allclose(bars[0], bars[1], rtol=1e-5, atol=1e-9)

    def test_blocks_that_do_not_suit_it_have_no_beat(self) -> None:
        self.assertIsNone(processor(capture_block_size=480, block_size=960, max_hop_size=480).beats)

    def test_the_learned_table(self) -> None:
        self.assertEqual((np.shape(MEAN), np.shape(COVARIANCE)), ((16, 3), (16, 3, 3)))
        self.assertTrue((np.linalg.eigvalsh(np.array(COVARIANCE)) > 0).all())
        self.assertTrue((np.argmax(MEAN, axis=0) % 15 == 0).all())  # most rises on the beat


class _Told:
    """A tracker that says what it is told."""

    def __init__(self, seconds: float = 0.5, confidence: float = 0.9) -> None:
        self.beat = Beat(0.0, seconds, confidence, 0.0, 1)

    def want(self) -> Beat:
        return self.beat


class ClockTests(unittest.TestCase):
    def beats(self, clock: BeatClock, start: float, seconds: float) -> list[float]:
        return [start + step / 60 for step in range(round(seconds * 60)) if clock.update(start + step / 60)]

    def test_half_and_double_hold_until_another_song(self) -> None:
        told = _Told()
        clock = BeatClock(told)
        self.assertEqual(len(self.beats(clock, 0.01, 8.02)), 16)
        clock.set_rate(0.5, 8.0)
        self.assertEqual(clock.report(8.0)["bpm"], 60.0)
        self.assertEqual(len(self.beats(clock, 8.05, 8)), 8)
        clock.set_rate(2.0, 16.0)
        self.assertEqual(len(self.beats(clock, 16.06, 8)), 32)
        told.beat = told.beat._replace(seconds=0.52)  # the same song, a little slower
        clock.update(24.01)
        self.assertEqual(clock.rate, 2.0)
        told.beat = told.beat._replace(seconds=0.6)
        clock.update(24.03)
        self.assertEqual(clock.rate, 1.0)
        clock.set_rate(2.0, 24.05)
        told.beat = told.beat._replace(song=2)
        clock.update(24.07)
        self.assertEqual(clock.rate, 1.0)

    def test_a_place_that_is_corrected_counts_no_beat_twice(self) -> None:
        told = _Told()
        clock = BeatClock(told)
        times = []
        for step in range(600):
            now = step / 60
            told.beat = told.beat._replace(place=0.02 * (-1) ** step)
            if clock.update(now):
                times.append(now)
        self.assertGreater(np.diff(times).min(), 0.4)
        self.assertAlmostEqual(len(times), 20, delta=1)

    def test_unsure_has_no_beats_and_no_tempo(self) -> None:
        clock = BeatClock(_Told(confidence=SURE - 0.1))
        self.assertEqual(self.beats(clock, 0.01, 4), [])
        self.assertIsNone(clock.report(4.0)["bpm"])

    def test_earlier_and_later(self) -> None:
        for early in (0.1, -0.1):
            times = self.beats(BeatClock(_Told(), early), 0.2, 4)
            for time in times:
                self.assertAlmostEqual((time + early) % 0.5, 0.0, delta=0.02)


class PulseTests(_Playing):
    """The beat of a sound, on the colors. Loudness and hue are off, so only the beat moves them."""

    def setUp(self) -> None:
        super().setUp()
        self.owner.beats.clock = lambda: self.runtime.clock.now

    def start(self, previous=None, **colors):
        return self.commit(self.layer("a", COLOR1), previous=previous, **{
            "music_loudness": False, "music_tone": False, "music_beat": True, "music_beat_amount": 1.0, **colors})

    def times_of(self, shifts, part: int = 0) -> np.ndarray:
        """When the shift jumps up, in seconds."""
        size = self.owner.audio_settings.callback_size
        away = np.abs(np.array(shifts)[:, part])
        return np.flatnonzero(np.diff(away) > 0.4 * away.max()) * size / RATE

    def test_the_hue_jumps_on_each_beat_and_eases_back(self) -> None:
        plan = self.start()
        self.assertGreater(len(self.times_of(self.play(plan, drums(120, 8)))), 3)
        shifts = self.play(plan, drums(120, 6))
        times = self.times_of(shifts)
        self.assertEqual(len(times), 12)
        self.assertLess(np.abs((times + 0.25) % 0.5 - 0.25).max(), 0.07)
        turns = np.array(shifts)[:, 0]
        self.assertAlmostEqual(turns.max(), PULSE_HUE, delta=8)
        self.assertEqual(turns.min(), 0.0)
        self.assertTrue((np.array(shifts)[:, 1] == 0).all())

    def test_fast_music_has_a_pulse_on_every_second_beat(self) -> None:
        plan = self.start()
        self.play(plan, drums(180, 8))
        self.assertGreater(plan.colors.motion.beats.sure, 0)
        times = self.times_of(self.play(plan, drums(180, 6)))
        self.assertGreater(np.diff(times).min(), PULSE_SPACING)
        self.assertGreater(len(times), 7)

    def test_strength_gets_softer_or_from_a_pale_color_bolder(self) -> None:
        for strength, way in ((0.9, -1), (0.4, 1)):
            plan = self.start(strength=strength, music_beat_moves="strength")
            shifts = np.array(self.play(plan, drums(120, 10)))
            self.assertAlmostEqual(way * PULSE_STRENGTH, shifts[np.abs(shifts[:, 1]).argmax(), 1], delta=0.1)
            self.assertTrue((shifts[:, 0] == 0).all())

    def test_influence_and_amount_make_it_smaller(self) -> None:
        plan = self.start(music_influence=0.5, music_beat_amount=0.5)
        self.assertAlmostEqual(max(turn for turn, _ in self.play(plan, drums(120, 10))), PULSE_HUE / 4, delta=3)

    def test_nothing_pulses_without_a_beat_or_when_it_is_off(self) -> None:
        still = [(0.0, 0.0)]
        self.assertEqual(set(self.play(self.start(), 0.1 * np.random.default_rng(1).standard_normal(8 * RATE).astype(np.float32))), set(still))
        off_ = self.start(music_beat=False)
        self.play(off_, drums(120, 1))
        self.assertIsNone(off_.colors.motion.beats)

    def test_an_edit_goes_on_and_turning_it_off_leaves_nothing(self) -> None:
        plan = self.start()
        self.play(plan, drums(120, 10))
        later = self.start(plan, hue=90.0)
        self.assertEqual(len(self.times_of(self.play(later, drums(120, 3)))), 6)
        sound, size = drums(120, 0.6), self.owner.audio_settings.callback_size
        for start in range(0, len(sound) - size, size):
            self.play(later, sound[start:start + size])
            if later.colors.map.shift[0] > 20:
                break  # in a pulse
        for change in ({"music_beat": False}, {"music_influence": 0.0}):
            self.assertGreater(later.colors.map.shift[0], 20)
            over = self.start(later, hue=90.0, **change)
            self.play(over, drums(120, 0.1))
            self.assertEqual(over.colors.map.shift, (0.0, 0.0))

    def test_the_report_has_the_beat_but_not_the_pulse(self) -> None:
        plan = self.start()
        report = SteeringReport()
        seen = []
        self.assertIsNone(report.of(plan.colors)["beat"]["bpm"])
        sound = drums(120, 10)
        for start in range(0, len(sound) - 8 * 256, 8 * 256):
            self.play(plan, sound[start:start + 8 * 256])
            seen.append((report.of(plan.colors), plan.colors.map.shift[0]))
        self.assertEqual({one["shift"]["hue"] for one, _ in seen}, {0.0})
        self.assertGreater(max(turn for _, turn in seen), 20)
        last = seen[-1][0]
        self.assertAlmostEqual(last["beat"]["bpm"], 120, delta=2)
        self.assertTrue(0 < last["beat"]["next"] <= 0.52)
        self.assertIsNone(last["shown"])

    def test_freeze_stops_it(self) -> None:
        plan = self.start()
        self.play(plan, drums(120, 10))
        self.steer(plan, do="freeze", on=True)
        self.assertEqual(set(self.play(plan, drums(120, 3))), {(0.0, 0.0)})
        self.steer(plan, do="freeze", on=False)
        self.assertGreater(len(self.times_of(self.play(plan, drums(120, 2)))), 2)

    def test_the_page_can_say_that_it_is_twice_as_fast(self) -> None:
        plan = self.start()
        self.play(plan, drums(120, 10))
        self.steer(plan, do="beat", rate=0.5)
        self.assertEqual(len(self.times_of(self.play(plan, drums(120, 8)))), 8)
        self.assertEqual(SteeringReport().of(plan.colors)["beat"]["rate"], 0.5)
        later = self.start(plan, hue=10.0)
        self.assertEqual(later.colors.motion.beats.rate, 0.5)
        for wrong in ({"do": "beat"}, {"do": "beat", "rate": 3}, {"do": "beat", "rate": True}, {"do": "beat", "rate": "2"}):
            with self.assertRaises(RuntimeControlError):
                parse_steering(wrong)
        with self.assertRaises(RuntimeControlError):
            self.steer(self.start(music_beat=False), do="beat", rate=2)
        self.assertIn("beat", COMMANDS)


class WaitingTests(_Playing):
    """A big moment waits for the beat."""

    def setUp(self) -> None:
        super().setUp()
        self.owner.beats.clock = lambda: self.runtime.clock.now

    def moment(self, **colors) -> tuple[float, object]:
        """The time of the jump, in the sound, after drums that get much louder at 10.1 s."""
        plan = self.commit(self.layer("a", COLOR1), **{
            "music_loudness": False, "music_tone": False, "music_moments": True, **colors})
        sound = drums(100, 14, 0.15)
        sound[round(10.1 * RATE):] *= 6
        shifts = np.abs(np.array(self.play(plan, sound))[:, 0])
        size = self.owner.audio_settings.callback_size
        return float(np.argmax(shifts > 45) * size / RATE), plan

    def test_it_comes_with_the_beat(self) -> None:
        at, plan = self.moment()
        self.assertGreater(at, 10.1)
        self.assertLess(abs((at + 0.3) % 0.6 - 0.3), 0.07)
        self.assertEqual(plan.colors.motion.moments, 1)

    def test_it_comes_at_once_when_it_is_not_to_wait_or_nothing_has_a_beat(self) -> None:
        at, plan = self.moment(music_moments_on_beat=False)
        self.assertIsNone(plan.colors.motion.beats)
        motion = self.commit(self.layer("a", COLOR1), music_moments=True).colors.motion
        motion.beats.heard = Beat(0.0, 0.5, 0.2, 0.0, 1)
        self.assertTrue(motion._waited(5.0, True, False))
        motion.beats.heard = Beat(0.0, 0.5, 0.9, 0.0, 1)
        self.assertFalse(motion._waited(5.0, True, False))
        self.assertFalse(motion._waited(5.4, False, False))
        self.assertTrue(motion._waited(5.0 + 0.5 * WAIT_PART, False, False))  # no beat came
        self.assertFalse(motion._waited(6.0, False, True))

    def test_a_chord_without_drums_still_has_its_moment(self) -> None:
        plan = self.commit(self.layer("a", COLOR1), music_moments=True, music_loudness=False, music_tone=False)
        self.play(plan, 0.2 * music(8))
        self.play(plan, music(4, start=8))
        self.assertEqual(plan.colors.motion.moments, 1)


class SettingsTests(unittest.TestCase):
    def test_a_document_from_before_has_no_pulse(self) -> None:
        new = ("music_beat", "music_beat_moves", "music_beat_amount", "music_beat_delay_ms", "music_moments_on_beat")
        old = {name: value for name, value in default_shared_colors().items() if name not in new}
        settings = normalize_shared_colors(old)
        self.assertEqual({name: settings[name] for name in new}, {name: MUSIC_DEFAULTS[name] for name in new})
        self.assertFalse(settings["music_beat"])

    def test_what_is_refused(self) -> None:
        for name, value in (("music_beat", 1), ("music_beat_moves", "light"), ("music_beat_amount", 1.1),
                            ("music_beat_delay_ms", 201), ("music_moments_on_beat", None)):
            with self.subTest(name=name), self.assertRaises(LayerSettingsError) as caught:
                normalize_shared_colors({**default_shared_colors(), name: value})
            self.assertEqual(caught.exception.field, name)


if __name__ == "__main__":
    unittest.main()
