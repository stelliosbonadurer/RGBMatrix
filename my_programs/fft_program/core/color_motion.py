"""The music moves the color map (ADR-0017, ADR-0018, ADR-0021).

Louder is bolder. The hue leans with the tone, brighter to warmer, or toward the strongest
note's color. A big moment, such as a drop, makes the colors jump, or go to new ones or to a
mood (ADR-0020). Each of the three either comes back to the place where the colors were put, or
stays where the music took it. On each beat the colors can make a short move and ease back, and
a big moment waits for the beat. Without any music they can wander or jump (``color_drift.py``).

One ``ColorMotion`` serves all the layers of a plan. At most every ``STEP_SECONDS`` it reads
a small bar view of the launch's spectrum. The frames between only compare a time.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence
import math
import random
from typing import Any

from core.analysis_plan import AGGREGATION_BAND_ENERGY, FREQUENCY_SCALE_LOG
from core.beat_tracker import BeatClock
from core.color_drift import ColorDrift
from themes.color_map import (
    COOL_HUE, FITTING, RANDOM, STILL, WARM_HUE, ColorMap, Look, Shift, point_of, same_look, scattered, shuffled, switched,
    turn_between, turned_round,
)
from themes.harmony import FREE

STEP_SECONDS = 1 / 60  # at 30 a second, the shortest window would miss most of a beat
NOW_SECONDS = 0.4  # each of the two stages of "now": two, so that single beats don't show
# How long the colors take to come back, which the user sets. A big moment's jump takes just
# that. Loudness and tone come back as "the last seconds" get used to the sound: an average
# over two thirds of it, so that most of the way is done by then.
RETURN_SECONDS_MIN, RETURN_SECONDS_MAX, RETURN_SECONDS_DEFAULT = 3.0, 60.0, 15.0
USUAL_PART = 2 / 3
SILENCE_POWER = 10.0 ** (-65.0 / 10.0)  # of full scale; the bars' own floor
START_SECONDS = 1.5  # until "now" has forgotten how the sound began
REST_SECONDS = 0.5  # a shorter gap in the music isn't silence
SETTLE_SECONDS = 0.4  # of the shift, toward what is heard

LOUD_DB, BRIGHT_OCTAVES = 6.0, 0.5  # changes this large have the whole effect
STRENGTH_SHIFT, HUE_SHIFT = 0.4, 40.0  # with the influence at 1: a part of the strength, degrees
# A hue that stays where the notes took it walks toward each one, this many degrees a second.
WALK_SPEED = 40.0
# Smaller steps than these can't be seen, and new colors cost new tables.
STRENGTH_STEP, HUE_STEP = 0.01, 1.0

# A big moment: a short average of the sound rises over everything it was from five seconds
# to one second ago. Or the bass is back after such a time without, as in a drop.
FAST_SECONDS = 0.25
PEAK_SECONDS, PEAKS, LATEST_PEAKS = 0.25, 20, 4  # what is remembered: each quarter second's peak
LOUDER_DB, BASS_DB = 3.0, 6.0
BASS_PART_DB = -10.0  # of the whole sound, at least, or it's no bass to speak of
BASS_COLUMNS = 4  # up to about 180 Hz
KNOWN_SECONDS = 3.0  # of sound before the first
MOMENT_SPACING = 8.0  # seconds, at least
JUMP_MIN, JUMP_MAX = 90.0, 180.0  # degrees either way, with the influence at 1

# What a big moment does: turn all the colors, pick new ones by chance, or go to one of the moods.
TURN, MOODS = "turn", "moods"
MOMENTS_TO = (TURN, FITTING, RANDOM, MOODS)

# The pulse on a beat, with the influence and its own amount at 1: degrees, or a part of the strength.
PULSE_HUE, PULSE_STRENGTH = 60.0, 0.6
PULSE_SECONDS, PULSE_PART = 0.5, 0.75  # it eases back in this time, or this part of the time to the next
PULSE_SPACING = 0.35  # seconds, at least, whatever the tempo does: so under three a second
PALE = 0.6  # a strength up to this gets bolder on the beat, a stronger one softer
BEAT_HUE, BEAT_STRENGTH = "hue", "strength"
BEAT_MOVES = (BEAT_HUE, BEAT_STRENGTH)
BEAT_DELAY_MAX = 200.0  # milliseconds either way
WAIT_PART = 1.25  # of a beat: a big moment doesn't wait longer for one

COLUMNS = 16
MIN_HZ, MAX_HZ = 40.0, 16000.0
_READING = {
    "min_freq": MIN_HZ, "noise_floor_dbfs": -80.0,
    "aggregation": AGGREGATION_BAND_ENERGY,
    "weight_points": [{"position": 0.0, "weight": 1.0}],
    "frequency_scale": FREQUENCY_SCALE_LOG,
    "floor_points": [{"position": 0.0, "offset_db": 0.0}],
}


class Hearing:
    """How loud and how bright the sound is, against its last seconds.

    Loudness is the energy in dB. Brightness is where the middle of the sound lies, in
    octaves, each octave counting by its level. Both are differences, so neither the
    volume nor the microphone matters.
    """

    def __init__(self, octaves: float = math.log2(MAX_HZ / MIN_HZ)) -> None:
        self._octaves_apart = octaves / COLUMNS
        self._stages = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]  # power, level, level times place
        self._usual = [0.0, 0.0]
        self.usual_seconds = RETURN_SECONDS_DEFAULT * USUAL_PART  # "the last seconds"
        self._heard = 0.0  # seconds of sound so far
        self._silent = 0.0
        self.now = (0.0, 0.0)  # dB and octaves; to be trusted once ``known``
        self.change = (0.0, 0.0)  # above or below the last seconds

    @property
    def known(self) -> bool:
        return self._heard > START_SECONDS

    @property
    def silent(self) -> bool:
        return self._heard == 0.0 or self._silent >= REST_SECONDS

    def hear(self, levels: list[float], elapsed: float) -> tuple[float, float]:
        power = level = placed = 0.0
        for place, one in enumerate(levels):
            power += one * one
            level += one
            placed += one * place
        if power < SILENCE_POWER:  # the averages wait for the music
            self._silent += elapsed
            if self._silent >= REST_SECONDS:
                self.change = (0.0, 0.0)
            return self.change
        self._silent = 0.0
        new = [power, level, placed]
        first = self._heard == 0.0
        self._heard += elapsed
        part = 1.0 if first else 1.0 - math.exp(-elapsed / NOW_SECONDS)
        for stage in self._stages:
            for index, value in enumerate(new):
                stage[index] += (value - stage[index]) * part
            new = list(stage)
        now = self.now = (10.0 * math.log10(new[0]), new[2] / new[1] * self._octaves_apart)
        # First whatever it is now, then a plain mean until there are enough seconds for a running one.
        known = self._heard - START_SECONDS
        part = 1.0 if known <= elapsed else 1.0 - math.exp(-elapsed / min(known, self.usual_seconds))
        for index, value in enumerate(now):
            self._usual[index] += (value - self._usual[index]) * part
        self.change = (now[0] - self._usual[0], now[1] - self._usual[1])
        return self.change


class Moments:
    """Finds the big moments. Quiet ones don't count: loudness softens the colors then."""

    def __init__(self) -> None:
        self._fast = [0.0, 0.0]  # power of all of it, and of the bass
        self._peaks: deque[tuple[float, float]] = deque(maxlen=PEAKS)  # in dB
        self._peak = [-math.inf, -math.inf]  # of this quarter second
        self._filled = 0.0
        self._before = (math.inf, math.inf)  # the most from five seconds to one second ago
        self._heard = self._wait = 0.0

    def hear(self, levels: list[float], elapsed: float) -> bool:
        """Take one reading. True when a big moment comes."""
        bass = sum(one * one for one in levels[:BASS_COLUMNS])
        power = bass + sum(one * one for one in levels[BASS_COLUMNS:])
        if power >= SILENCE_POWER:
            self._heard += elapsed
        self._wait -= elapsed
        part = 1.0 - math.exp(-elapsed / FAST_SECONDS)
        now = []
        for index, value in enumerate((power, bass)):
            self._fast[index] += (value - self._fast[index]) * part
            now.append(10.0 * math.log10(max(self._fast[index], SILENCE_POWER)))
            self._peak[index] = max(self._peak[index], now[index])
        self._filled += elapsed
        if self._filled >= PEAK_SECONDS:
            self._peaks.append((self._peak[0], self._peak[1]))
            self._peak, self._filled = [-math.inf, -math.inf], 0.0
            if len(self._peaks) == PEAKS:
                earlier = list(self._peaks)[:-LATEST_PEAKS]
                self._before = max(one[0] for one in earlier), max(one[1] for one in earlier)
        if self._wait > 0.0 or self._heard < KNOWN_SECONDS:
            return False
        louder, fuller = now[0] - self._before[0], now[1] - self._before[1]
        dropped = fuller >= BASS_DB and louder >= -1.0 and now[1] - now[0] >= BASS_PART_DB
        if louder < LOUDER_DB and not dropped:
            return False
        self._wait = MOMENT_SPACING
        return True


def _limited(value: float) -> float:
    return min(1.0, max(-1.0, value))


class ColorMotion:
    """Shifts ``shown`` with the music. The render thread calls it, when a layer shows a color
    of the display, or when the themes change at big moments."""

    def __init__(
        self, settings: Mapping[str, Any], shown: ColorMap, moods: Sequence[tuple[str, Look]] = (),
        pick: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self._influence = float(settings["music_influence"]) if settings["source"] == "map" else 0.0
        self._loudness, self._hue = settings["music_loudness"], settings["music_tone"]
        self._jumps = self._influence > 0.0 and settings["music_moments"]
        # Each comes back to where the colors were put, or stays.
        self._loudness_returns = settings["music_loudness_returns"]
        self._hue_returns = settings["music_tone_returns"]
        self._jumps_return = settings["music_moments_return"]
        self._moments_to = settings["music_moments_to"]
        self._moods = tuple(moods)
        self.last_mood: str | None = None  # the one the last moment went to
        self._back: Look | None = None  # where a moment's colors are on their way back to
        self._return_seconds = float(settings["music_return_seconds"])
        self._pulses = self._influence > 0.0 and settings["music_beat"]
        self._pulse_hue = settings["music_beat_moves"] == BEAT_HUE
        self._pulse_most = self._influence * float(settings["music_beat_amount"]) * (
            PULSE_HUE if self._pulse_hue else PULSE_STRENGTH)
        self._early = -float(settings["music_beat_delay_ms"]) / 1000.0
        self._on_beat = settings["music_moments_on_beat"]
        self.beats: BeatClock | None = None  # none: nothing asks for the beat
        self._pulsed_at, self._pulse_way, self._pulse_seconds = -math.inf, 1.0, PULSE_SECONDS
        self._pulse = STILL  # its part of the map's shift
        self._waits_until: float | None = None  # a big moment, for the beat
        self.wanted = self._influence > 0.0 and bool(self._loudness or self._hue or self._jumps or self._pulses)
        self.by_notes = self.wanted and self._hue and settings["music_hue"] == "notes"
        self.view: Any = None  # none: nothing is read
        self.notes: Any = None  # a ``NoteColors``, when the hue follows them
        self.moments = 0  # how many there were, for the rotations
        self.last_moment: float | None = None
        self._pick = pick
        self._map = shown
        self._hearing = Hearing()
        self._moments: Moments | None = None
        self._next = -math.inf
        self._last = 0.0
        self._strength = self._turn = 0.0
        # What loudness and tone are measured from when they stay; None: from the last seconds.
        self._from: list[float | None] = [None, None]
        self._placed = shown.state.placed
        self.steady: Shift = shown.shift  # the map's shift without the pulse
        self._jump, self._drift = 0.0, 0.0  # degrees, and the seconds left of the way back
        self._wander = ColorDrift(settings, pick)
        self._bottom = shown.state.bottom

    def listen(self, registry: Any, definition: Any, *, moments: bool = False) -> None:
        """Ask for the reading, once for all layers. It lasts as long as the plan."""
        if self.view is None:
            highest = min(MAX_HZ, registry.resolve(definition).sample_rate / 2.0)
            self.view = registry.resolve_projection(
                definition, {**_READING, "max_freq": highest}, columns=COLUMNS)
            self._hearing = Hearing(math.log2(highest / MIN_HZ))
            self._hearing.usual_seconds = self._return_seconds * USUAL_PART
        if (moments or self._jumps) and self._moments is None:
            self._moments = Moments()
        if self.beats is None and (self._pulses or self._on_beat and self._moments is not None):
            tracker = getattr(registry.resolve(definition), "beats", None)
            self.beats = None if tracker is None else BeatClock(tracker, self._early)

    def adopt(self, previous: "ColorMotion") -> None:
        """Go on from the previous plan's, so an edit doesn't move the colors."""
        if previous.view is not None:
            self._hearing = previous._hearing
            self._hearing.usual_seconds = self._return_seconds * USUAL_PART
        if self._moments is not None and previous._moments is not None:
            self._moments = previous._moments
        self.moments, self.last_moment = previous.moments, previous.last_moment
        if self.notes is not None and previous.notes is not None:
            self.notes.adopt(previous.notes)
        self._next, self._last = previous._next, previous._last
        self._strength, self._turn = previous._strength, previous._turn
        self._jump, self._back = previous._jump, previous._back
        self.last_mood = previous.last_mood
        self._drift = previous._drift * self._return_seconds / previous._return_seconds  # the same part of the way
        self._from, self._placed = previous._from, previous._placed
        self._map.shift, self.steady = previous._map.shift, previous.steady
        self._pulse, self._pulse_way = previous._pulse, previous._pulse_way
        self._pulsed_at, self._pulse_seconds = previous._pulsed_at, previous._pulse_seconds
        self._waits_until = previous._waits_until
        self._wander.adopt(previous._wander)
        self._bottom = previous._bottom
        if self.beats is not None and previous.beats is not None:
            self.beats.adopt(previous.beats)

    @property
    def change(self) -> tuple[float, float] | None:
        """What is heard now, for a report; None when nothing listens."""
        return None if self.view is None else self._hearing.change

    def update(self, now: float) -> None:
        if now < self._next or (self.view is None and not (
            self._strength or self._turn or self._drift or self._back or self._pulse != STILL or self._wander.moves
        )):
            return
        elapsed = min(0.25, now - self._last)
        self._last, self._next = now, now + STEP_SECONDS
        came = False
        if self.view is not None:
            levels = self.view.get_fft_magnitudes()
            if levels is not None:
                try:
                    heard = levels.tolist()
                finally:
                    self.view.release_fft_magnitudes()
                self._hearing.hear(heard, elapsed)
                came = self._moments is not None and self._moments.hear(heard, elapsed)
        beat = self.beats is not None and self.beats.update(now)
        came = self._waited(now, came, beat)
        if beat and self._pulses and self.beats.pulses and now - self._pulsed_at >= PULSE_SPACING:  # type: ignore[union-attr]
            self._start_pulse(now)
        if came:
            self.moments += 1
            self.last_moment = now
        if self.notes is not None:
            self.notes.listen(now)
        if self._back is not None and not self.is_back(now):
            self._back = None
        self._map.follows = self._back is not None
        frozen = self._map.state.frozen
        self._map.pause(frozen and self._back is not None, now)
        if not frozen:
            self._move(now, elapsed, came and self._jumps)
        elif self._pulse != STILL:
            self._show(*self.steady, STILL)

    def _waited(self, now: float, came: bool, beat: bool) -> bool:
        """Whether a big moment shows now. It waits for the beat, when that is known."""
        if self.beats is None or not self._on_beat:
            return came
        if came and self.beats.sure and not beat:
            self._waits_until = now + WAIT_PART * self.beats.seconds
            return False
        if self._waits_until is not None and (beat or now >= self._waits_until or not self.beats.sure):
            self._waits_until = None
            return True
        return came

    def _start_pulse(self, now: float) -> None:
        clock = self.beats
        assert clock is not None
        self._pulsed_at = now
        self._pulse_seconds = min(PULSE_SECONDS, PULSE_PART * clock.seconds * clock.every)
        strength = self._map.state.bottom.at(now)[0][1] * (1.0 + self._strength)
        self._pulse_way = 1.0 if self._pulse_hue or strength <= PALE else -1.0

    def _pulse_now(self, now: float) -> Shift:
        """All of it at the beat, then easing back to nothing."""
        left = 1.0 - (now - self._pulsed_at) / self._pulse_seconds
        if left <= 0.0 or not self._pulses:
            return STILL
        pulse = self._pulse_way * self._pulse_most * left * left
        return (pulse, 0.0) if self._pulse_hue else (0.0, pulse)

    def _show(self, turn: float, strength: float, pulse: Shift) -> None:
        # The pulse goes on top, and the page's dots don't shake with it.
        self.steady, self._pulse = (turn, strength), pulse
        self._map.shift = (turn + pulse[0], strength + pulse[1])

    def is_back(self, now: float) -> bool:
        """Whether the colors are on the way back from a big moment's, and nobody sent them elsewhere."""
        state, paused = self._map.state, self._map.paused
        now = now if paused is None else paused
        return self._back is not None and state.look == self._back and any(move.part(now) < 1.0 for move in state.moves)

    def _move(self, now: float, elapsed: float, jumps: bool) -> None:
        state = self._map.state
        if state.placed != self._placed:  # someone chose a color: what stayed starts from there
            self._placed = state.placed
            here = self._hearing.now if self._hearing.known else (None, None)
            if not self._loudness_returns:
                self._from[0], self._strength = here[0], 0.0
            if not self._hue_returns:
                self._from[1], self._turn = here[1], 0.0
            # After a cut to another color it is there at once.
            self._wander.start_over(at_once=state.bottom is not self._bottom and state.bottom.part(now) >= 1.0)
        self._bottom = state.bottom
        if abs(self._turn) > 180.0 and (self._hue_returns or not self.by_notes):
            self._turn = turn_between(0.0, self._turn)  # it had walked round the wheel: back the shorter way
        jump = self._jumped(now, elapsed, jumps) + self._wander.step(elapsed)
        base = self._map.state.bottom.at(now)[0][0] + jump
        strength = turn = 0.0
        if self.view is not None:
            if self._loudness:
                strength = STRENGTH_SHIFT * self._influence * self._part(0, LOUD_DB, self._loudness_returns)
            if self._hue and self.by_notes:
                turn = self._toward_note(base, elapsed)
            elif self._hue:
                most = HUE_SHIFT * self._influence * self._part(1, BRIGHT_OCTAVES, self._hue_returns)
                left = turn_between(base, WARM_HUE if most > 0.0 else COOL_HUE)
                turn = math.copysign(min(abs(left), abs(most)), left)
        part = 1.0 - math.exp(-elapsed / SETTLE_SECONDS)
        self._strength += (strength - self._strength) * part
        self._turn += (turn - self._turn) * part
        if not strength and not turn and abs(self._strength) < STRENGTH_STEP / 2 and abs(self._turn) < HUE_STEP / 2:
            self._strength = self._turn = 0.0
        shown_turn, shown_strength = self._map.shift
        pulse = self._pulse_now(now)
        turn, strength = self._turn + jump, self._strength
        if not turn and not strength and pulse == STILL:
            if self._map.shift != STILL:
                self._show(0.0, 0.0, STILL)
        elif (
            abs(turn + pulse[0] - shown_turn) >= HUE_STEP or abs(strength + pulse[1] - shown_strength) >= STRENGTH_STEP
            or pulse == STILL and self._pulse != STILL
        ):
            self._show(turn, strength, pulse)

    def _part(self, index: int, full: float, returns: bool) -> float:
        """How much of the whole effect: -1 to 1."""
        hearing = self._hearing
        if returns or not hearing.known:
            self._from[index] = None
            return _limited(hearing.change[index] / full)
        origin = self._from[index]
        if origin is None:  # as it is now, and from here on it stays
            origin = hearing.now[index] - hearing.change[index]
        # It moves along when the sound goes further, so that the way back starts at once.
        origin = min(hearing.now[index] + full, max(hearing.now[index] - full, origin))
        self._from[index] = origin
        return (hearing.now[index] - origin) / full

    def _toward_note(self, base: float, elapsed: float) -> float:
        hue = self.notes.hue if self.notes is not None else None
        if self._hue_returns:
            if hue is None or self._hearing.silent:
                return 0.0
            most = HUE_SHIFT * self._influence
            return min(most, max(-most, turn_between(base, point_of(hue)[0])))
        if hue is not None and not self._hearing.silent:
            step = WALK_SPEED * self._influence * elapsed
            self._turn += min(step, max(-step, turn_between(base + self._turn, point_of(hue)[0])))
        return self._turn

    def _new_look(self) -> Look | None:
        """The colors a big moment goes to; None when it only turns the ones there are."""
        look = self._map.state.look
        self.last_mood = None if self._moments_to != MOODS else self.last_mood
        if self._moments_to in (FITTING, RANDOM):
            return shuffled(look, self._moments_to, self._pick)
        if self._moments_to == MOODS and self._moods:
            others = [mood for mood in self._moods if not same_look(mood[1], look)]
            others = [mood for mood in others if mood[0] != self.last_mood] or others
            if not others:  # the only one is where it stayed: back to the start, then
                self.last_mood = None
                return self._map.state.home
            self.last_mood, chosen = others[min(len(others) - 1, int(self._pick(0.0, len(others))))]
            return chosen
        # With the free scheme nothing holds the colors together: each jumps by itself.
        return scattered(look, self._far) if look.harmony.scheme == FREE else None

    def _far(self) -> float:
        way = 1.0 if self._pick(-1.0, 1.0) >= 0.0 else -1.0
        return way * self._influence * self._pick(JUMP_MIN, JUMP_MAX)

    def _jumped(self, now: float, elapsed: float, jumps: bool) -> float:
        """The degrees that big moments add now, on their way back to none."""
        # Turned off it is gone within a second.
        self._drift = max(0.0, self._drift - elapsed * (1.0 if self._jumps else self._return_seconds))
        left = self._drift / self._return_seconds
        jump = self._jump * left * left * (3.0 - 2.0 * left)
        if not jumps:
            return jump
        look = self._new_look()
        if look is not None:
            state = self._map.state
            self._back = state.look if self._jumps_return else None
            self._map.state = switched(state, now, look, self._return_seconds if self._jumps_return else None)
        else:
            far = self._far()
            if self._jumps_return:
                # Back the shorter way.
                self._jump = jump = turn_between(0.0, jump + far)
                self._drift = self._return_seconds
            else:
                self._map.state = turned_round(self._map.state, far)
        return jump


__all__ = [
    "BEAT_DELAY_MAX", "BEAT_HUE", "BEAT_MOVES", "MOMENTS_TO", "MOODS", "RETURN_SECONDS_DEFAULT", "RETURN_SECONDS_MAX", "RETURN_SECONDS_MIN", "TURN",
    "ColorMotion", "Hearing", "Moments",
]
