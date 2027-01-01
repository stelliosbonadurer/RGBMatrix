"""Colors from points on a color map, and how the points move (ADR-0016).

The map is a wheel of hue (OKLab's, in degrees), with a disc of shades: the strength, from
white, 0, to the strongest color the panel has, 1, and the light, down to a deep tone.
The bars run from the bottom point's color to the top point's. A ``Look`` is all that can be
chosen: the bottom point, how the top one follows from it (or a point of its own), where up
the bars one goes over into the other, how much darker the bars are at the bottom, and the
scheme that turns both points for Colors 2 to 4 (``harmony.py``).

A ``State`` is a value: each point's move, and the turns', from where to where, since
when, and how. Everything shown follows from it and the time, so a steering command only
replaces it, and any thread may read it. Hues in it aren't wrapped at 360: that says which
way round the colors between the two points go.

No NumPy here: the web service imports this package.
"""
import math
import random
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from .color_stops import ColorStop, build_lut
from .harmony import (
    DISTANCE, FREE, SAME, WHITE, Harmony, Turns, top_angle, turns_of,
)
from .live import LUT_SIZE, RGB, PerLayer
from .notes import OVERFLOW_WHITE
from .oklab import Lab, to_lab, to_rgb

Point = Tuple[float, float, float]  # (hue, strength, light)
Blend = Tuple[float, float, float]
LINKED: Tuple[Optional[Blend], ...] = (None,) * 4

AROUND, DIP, CUT = "around", "dip", "cut"
WAYS = (AROUND, DIP, CUT)
BOTTOM, TOP, BOTH = "bottom", "top", "both"
WHICH = (BOTTOM, TOP, BOTH)
WARMER, COOLER, SOFTER, BOLDER, SURPRISE = "warmer", "cooler", "softer", "bolder", "surprise"
NUDGES = (WARMER, COOLER, SOFTER, BOLDER, SURPRISE)
MOVE_SECONDS_MAX = 600.0

STEP_SECONDS = 0.05  # between two looks at points that move
PART_SECONDS = 0.005  # between two colors that follow the music: less than a frame, more than its layers take to ask
LIGHT_MIN = 0.4  # deeper than this is about black
DIM_MAX = 0.6  # of the lightness, at the bottom of the bars
SOFT_LIGHTNESS = 1.0  # without any strength: white
DARKEST_RIM = 0.52  # pure blue is darker than this; the panel shows it better a little lighter
WIDEST = 270.0  # degrees of hue between the two points, at rest
# Places up the bars, 0 to 1: only the bottom's color up to the first, only the top's from the
# last, and halfway between the two at the second.
EVEN = (0.0, 0.5, 1.0)
WARM_HUE, COOL_HUE = 55.0, 245.0  # orange and blue
HUE_NUDGE, STRENGTH_NUDGE = 25.0, 0.2
COLORED = 0.3  # a gray point gets this much strength when it is made warmer or cooler
SURPRISE_APART, SURPRISE_STRENGTH = 90.0, 0.6  # at least
# New colors by chance: ones that fit the scheme, or any at all.
FITTING, RANDOM = "scheme", "random"
SHUFFLES = (FITTING, RANDOM)
# Fitting ones get a clearly other hue, and a shade never so gray or dark that the colors, which share it,
# look the same.
SHUFFLE_APART, SHUFFLE_STRENGTH, SHUFFLE_LIGHT = 60.0, 0.5, 0.6  # at least


def _rim() -> Tuple[Tuple[float, float], ...]:
    """(lightness, chroma) of the strongest color at each whole degree of hue."""
    walk: List[Tuple[float, float, float]] = []
    edges = ((255, None, 0), (None, 255, 0), (0, 255, None), (0, None, 255), (None, 0, 255), (255, 0, None))
    for edge in edges:
        for value in range(0, 256, 3):
            lightness, a, b = to_lab([value if channel is None else channel for channel in edge])
            walk.append((math.degrees(math.atan2(b, a)) % 360.0, lightness, math.hypot(a, b)))
    walk.sort()
    walk = [(walk[-1][0] - 360.0, *walk[-1][1:]), *walk, (walk[0][0] + 360.0, *walk[0][1:])]
    rim, at = [], 0
    for degree in range(360):
        while walk[at + 1][0] < degree:
            at += 1
        (h0, l0, c0), (h1, l1, c1) = walk[at], walk[at + 1]
        part = (degree - h0) / (h1 - h0) if h1 > h0 else 0.0
        lightness, chroma = l0 + (l1 - l0) * part, c0 + (c1 - c0) * part
        if lightness < DARKEST_RIM:  # toward white, along the edge of what can be shown
            chroma *= (1.0 - DARKEST_RIM) / (1.0 - lightness)
            lightness = DARKEST_RIM
        rim.append((lightness, chroma))
    return tuple(rim)


RIM = _rim()


def color_at(hue: float, strength: float) -> Lab:
    """The map's color at full light."""
    turn = hue % 360.0
    first = int(turn) % 360
    (l0, c0), (l1, c1) = RIM[first], RIM[(first + 1) % 360]
    part = turn - int(turn)
    lightness, chroma = l0 + (l1 - l0) * part, (c0 + (c1 - c0) * part) * strength
    angle = math.radians(turn)
    return (SOFT_LIGHTNESS + (lightness - SOFT_LIGHTNESS) * strength,
            chroma * math.cos(angle), chroma * math.sin(angle))


def point_of(rgb: Sequence[int]) -> Point:
    """A color's place on the map, the other way round. Its light may be under ``LIGHT_MIN``, and
    one stronger than the map has, such as pure blue, gets the nearest one's."""
    lightness, a, b = to_lab(rgb)
    if lightness <= 0.0:
        return 0.0, 0.0, 0.0
    hue = math.degrees(math.atan2(b, a)) % 360.0
    rim_lightness, rim_chroma = RIM[int(hue) % 360]
    ratio = math.hypot(a, b) / lightness
    strength = min(1.0, ratio / (rim_chroma - ratio * (rim_lightness - SOFT_LIGHTNESS)))
    return hue, strength, min(1.0, lightness / (SOFT_LIGHTNESS + (rim_lightness - SOFT_LIGHTNESS) * strength))


class Move(NamedTuple):
    """One point's way from ``start`` to ``end``, or the turns'. At rest it has long arrived."""

    start: Any  # a Point or Turns
    end: Any
    began: float = 0.0
    seconds: float = 0.0
    way: str = CUT

    def part(self, now: float) -> float:
        return 1.0 if self.seconds <= 0.0 else min(1.0, max(0.0, (now - self.began) / self.seconds))

    def at(self, now: float) -> Tuple[Point, float]:
        """Where it is, and how much of it shows: in a dip that falls to 0 and rises again."""
        part = self.part(now)
        if part >= 1.0:
            return self.end, 1.0
        if self.way == DIP:
            return self.start if part < 0.5 else self.end, abs(1.0 - 2.0 * part)
        part *= part * (3.0 - 2.0 * part)  # starts and stops softly
        return tuple(a + (b - a) * part for a, b in zip(self.start, self.end)), 1.0  # type: ignore[return-value]


class Look(NamedTuple):
    """Everything that is chosen, as a document has it."""

    points: Tuple[Point, ...]  # the bottom's, and the top's only when it is free
    top: str = SAME
    top_distance: float = DISTANCE
    harmony: Harmony = Harmony()
    bottom_dim: float = 0.0  # how much darker the bars are at the bottom
    blend: Blend = EVEN
    top_white: float = 1.0  # how far a white top goes from the bottom's color to white
    own_blends: Tuple[Optional[Blend], ...] = LINKED  # of Colors 1 to 4; None is linked, and has ``blend``

    @property
    def blends(self) -> Tuple[float, ...]:
        """The three places of Color 1, then of Color 2, and so on."""
        return tuple(place for own in self.own_blends for place in own or self.blend)


class State(NamedTuple):
    bottom: Move
    top: Move
    turns: Move
    dim: Move
    blend: Move  # of the four colors' places, twelve in a row
    look: Look  # where all of it is going, or is
    home: Look  # the document's
    picked: Look  # what someone chose last: the music may have gone on from it
    frozen: bool = False  # the music's shift stays as it is
    placed: int = 0  # how often someone chose a color

    @property
    def moves(self) -> Tuple[Move, ...]:
        return self[:5]  # type: ignore[return-value]


Shift = Tuple[float, float]
STILL: Shift = (0.0, 0.0)


def _turn(degrees: float) -> float:
    """The shortest way round, -180 to 180."""
    return (degrees + 180.0) % 360.0 - 180.0


def turn_between(hue: float, other: float) -> float:
    return _turn(other - hue)


def shifted(point: Point, shift: Shift) -> Point:
    """A point as the music shows it: turned, and with a part more or less strength, so white stays white."""
    return point[0] + shift[0], min(1.0, point[1] * (1.0 + shift[1])), point[2]


def _near(one: Sequence[float], other: Sequence[float]) -> bool:
    return abs(_turn(one[0] - other[0])) < 0.05 and all(
        abs(a - b) < 0.001 for a, b in zip(one[1:], other[1:]))


def _clear(hue: float, other: float, way: str) -> float:
    """``hue``, or the same a whole turn away: the colors between the two points must not go
    nearly all the way round the wheel, even if the shortest way there would have them do it."""
    apart = hue - other
    return other + _turn(apart) if abs(apart) > (WIDEST if way == AROUND else 180.0) else hue


def _top_shade(look: Look) -> Tuple[float, ...]:
    """The top's strength and light: its own when free, else the bottom's, or on the way to white."""
    strength, light = look.points[-1][1:]
    if look.top != WHITE:
        return strength, light
    return strength * (1.0 - look.top_white), light + (1.0 - light) * look.top_white


def at_rest(home: Look) -> State:
    bottom = home.points[0]
    turn = _turn(home.points[1][0] - bottom[0]) if home.top == FREE else top_angle(home.top, home.top_distance)
    top = (bottom[0] + turn, *_top_shade(home))
    turns = turns_of(home.harmony)
    dim = (home.bottom_dim,)
    return State(Move(bottom, bottom), Move(top, top), Move(turns, turns), Move(dim, dim),
                 Move(home.blends, home.blends), home, home, home)


def go(state: State, now: float, look: Look, seconds: float, way: str) -> State:
    """Send everything that differs to its new place, from where it is now. The rest goes on
    as it was, so one point can be on a long way while the other is moved."""
    seconds = 0.0 if way == CUT else seconds
    bottom, top, turns = state.bottom, state.top, state.turns
    base, free = look.points[0], look.top == FREE
    stays = free and _near(top.end, look.points[1])
    if not _near(bottom.end, base):
        start = bottom.at(now)[0]
        hue = start[0] + _turn(base[0] - start[0])
        bottom = Move(start, (_clear(hue, top.end[0], way) if stays else hue, *base[1:]), now, seconds, way)
    if free:
        if not stays:
            start = top.at(now)[0]
            hue = start[0] + _turn(look.points[1][0] - start[0])
            top = Move(start, (_clear(hue, bottom.end[0], way), *look.points[1][1:]), now, seconds, way)
    else:
        end = (bottom.end[0] + top_angle(look.top, look.top_distance), *_top_shade(look))
        if any(abs(a - b) > 0.001 for a, b in zip(end, top.end)):
            top = Move(top.at(now)[0], end, now, seconds, way)
    target = turns_of(look.harmony)
    if any(abs(_turn(a - b)) > 0.05 for a, b in zip(target, turns.end)):
        start = turns.at(now)[0]
        turns = Move(start, Turns(*(a + _turn(b - a) for a, b in zip(start, target))), now, seconds, way)
    dim = state.dim
    if abs(dim.end[0] - look.bottom_dim) > 0.001:
        dim = Move(dim.at(now)[0], (look.bottom_dim,), now, seconds, way)
    blend = state.blend
    if any(abs(a - b) > 0.0001 for a, b in zip(look.blends, blend.end)):
        blend = Move(blend.at(now)[0], look.blends, now, seconds, way)
    chosen = len(look.points) != len(state.look.points) or not all(map(_near, look.points, state.look.points))
    return State(bottom, top, turns, dim, blend, look, state.home, look, state.frozen, state.placed + chosen)


def turned_round(state: State, degrees: float) -> State:
    """All of it further round the wheel at once, a move under way included. Home stays."""

    def turn(move: Move) -> Move:
        return move._replace(start=(move.start[0] + degrees, *move.start[1:]), end=(move.end[0] + degrees, *move.end[1:]))

    points = tuple(((hue + degrees) % 360.0, strength, light) for hue, strength, light in state.look.points)
    return state._replace(bottom=turn(state.bottom), top=turn(state.top), look=state.look._replace(points=points))


def nudged(
    state: State, now: float, which: str, kind: str, seconds: float, way: str,
    pick: Callable[[float, float], float] = random.uniform,
) -> State:
    """A small step from where the points are going, or a jump to a random place. ``which``
    only matters for a free top: any other follows the bottom."""

    def step(point: Point) -> Point:
        hue, strength, light = point
        if kind == SURPRISE:
            hue, strength = hue + pick(SURPRISE_APART, 360.0 - SURPRISE_APART), pick(SURPRISE_STRENGTH, 1.0)
        elif kind in (SOFTER, BOLDER):
            strength += STRENGTH_NUDGE if kind == BOLDER else -STRENGTH_NUDGE
        else:
            left = _turn((WARM_HUE if kind == WARMER else COOL_HUE) - hue)
            hue, strength = hue + max(-HUE_NUDGE, min(HUE_NUDGE, left)), max(COLORED, strength)
        return round(hue % 360.0, 2) % 360.0, round(min(1.0, max(0.0, strength)), 4), light

    points = state.look.points
    if len(points) == 1 or which == BOTH:
        points = tuple(step(point) for point in points)
    else:
        points = (step(points[0]), points[1]) if which == BOTTOM else (points[0], step(points[1]))
    return go(state, now, state.look._replace(points=points), seconds, way)


def sent_home(state: State, now: float, seconds: float, way: str) -> State:
    """Also when only the music has moved the colors: that starts from there again. What is on a
    longer way there already gets there in this time too."""
    seconds = 0.0 if way == CUT else seconds
    sent = go(state, now, state.home, seconds, way)
    moves = (move._replace(start=move.at(now)[0], began=now, seconds=seconds, way=way)
             if move.part(now) < 1.0 and move.began + move.seconds > now + seconds else move for move in sent.moves)
    return State(*moves, *sent[5:])._replace(placed=state.placed + 1)


def shuffled(look: Look, kind: str, pick: Callable[[float, float], float] = random.uniform) -> Look:
    """The look with other colors. The scheme and its distance hold when they are to fit; with the
    free one, and at random, each goes anywhere, which makes the scheme free. The top keeps
    following the bottom as it did, and a free one goes anywhere too."""

    anywhere = kind == RANDOM or look.harmony.scheme == FREE

    def point(hue: float) -> Point:
        strength, light = (0.0, LIGHT_MIN) if kind == RANDOM else (SHUFFLE_STRENGTH, SHUFFLE_LIGHT)
        return round(hue % 360.0, 2) % 360.0, round(pick(strength, 1.0), 2), round(pick(light, 1.0), 2)

    first = pick(0.0, 360.0) if anywhere else look.points[0][0] + pick(SHUFFLE_APART, 360.0 - SHUFFLE_APART)
    points = (point(first), *(point(pick(0.0, 360.0)) for _ in look.points[1:]))
    harmony = look.harmony
    if anywhere:
        angles = tuple(round(pick(-180.0, 180.0), 2) for _ in harmony.angles)
        harmony = harmony._replace(scheme=FREE, angles=angles)
    return look._replace(points=points, harmony=harmony)


def scattered(look: Look, turn: Callable[[], float]) -> Look:
    """The look further round the wheel, and Colors 2 to 4 each by a turn of its own."""
    first = turn()
    points = tuple((round((hue + first) % 360.0, 2) % 360.0, strength, light) for hue, strength, light in look.points)
    angles = tuple(round(_turn(angle + turn()), 2) for angle in turns_of(look.harmony))
    return look._replace(points=points, harmony=look.harmony._replace(scheme=FREE, angles=angles))


def same_look(one: Look, other: Look) -> bool:
    return one.harmony == other.harmony and _same_points(one, other)


def switched(state: State, now: float, look: Look, back_seconds: Optional[float]) -> State:
    """All of it is at another look at once, as the music sends it. With ``back_seconds`` it goes
    back from there, to where it was going; without, it stays."""
    there = at_rest(look)._replace(home=state.home, picked=state.picked, frozen=state.frozen, placed=state.placed + 1)
    if back_seconds is None:
        return there
    return go(there, now, state.look, back_seconds, AROUND)._replace(picked=state.picked, placed=state.placed)


def held(state: State, seconds: float) -> State:
    """The same moves, that much later: nothing gets further."""
    return State(*(move._replace(began=move.began + seconds) for move in state.moves), *state[5:])


def here(state: State, now: float) -> Look:
    """Where the colors are at this moment, on whatever way they are, as a look of its own."""
    (bottom, _), (top, _), (turns, _), ((dim,), _), (blends, _) = (move.at(now) for move in state.moves)
    return Look(tuple((point[0] % 360.0, *point[1:]) for point in (bottom, top)), FREE, DISTANCE,
                Harmony(FREE, angles=tuple(map(_turn, turns))), dim, tuple(blends[:3]),
                own_blends=tuple(tuple(blends[at:at + 3]) for at in range(0, len(blends), 3)))


def _same_points(one: Look, other: Look) -> bool:
    return (one.top, one.top_distance, one.top_white, one.bottom_dim, one.blend, one.own_blends, len(one.points)) == (
        other.top, other.top_distance, other.top_white, other.bottom_dim, other.blend, other.own_blends, len(other.points)
    ) and all(_near(a, b) for a, b in zip(one.points, other.points))


def carried_over(home: Look, previous: State, now: float) -> State:
    """An edit keeps what was steered, unless it changes the document's own: then someone
    chose that. New points bring their scheme along; a new scheme leaves the points.
    Choosing just what is there or where it is going changes nothing."""
    look, picked = previous.look, previous.picked
    if not _same_points(home, previous.home):
        look = picked = home
    elif home.harmony != previous.home.harmony:
        look, picked = look._replace(harmony=home.harmony), picked._replace(harmony=home.harmony)
    return go(previous, now, look, 0.0, CUT)._replace(home=home, picked=picked)


def _gradient(
    bottom: Point, top: Point, shown: Tuple[float, float], dim: float, blend: Sequence[float],
) -> PerLayer:
    """The colors from the foot of the bars to their top, and of each overflow layer."""
    (h0, s0, light0), (h1, s1, light1) = bottom, top
    light0, light1 = light0 * shown[0], light1 * shown[1]
    count = 3 if h0 == h1 else 9  # RGB between two far hues would be grayish
    first, half, last = blend
    parts = [index / (count - 1) for index in range(count)]
    places = [(first + 2.0 * part * (half - first) if part <= 0.5
               else half + (2.0 * part - 1.0) * (last - half), part) for part in parts]
    if first > 0.0:
        places.insert(0, (0.0, 0.0))
    if last < 1.0:
        places.append((1.0, 1.0))
    colors = []
    for exact, part in places:
        place = round(exact, 4)
        lightness, a, b = color_at(h0 + (h1 - h0) * part, s0 + (s1 - s0) * part)
        light = light0 + (light1 - light0) * part
        level = (1.0 - dim * (1.0 - place)) * light
        colors.append((place, (lightness * level, a * level, b * level), light))

    def layer_stops(layer: int) -> Sequence[ColorStop]:
        white = OVERFLOW_WHITE[layer]
        return tuple((place, to_rgb((l + (light - l) * white, a * (1.0 - white), b * (1.0 - white))))
                     for place, (l, a, b), light in colors)

    return PerLayer(layer_stops)


class ColorMap:
    """What one plan's layers draw from the points. The render thread calls it."""

    axis = "height"

    def __init__(self, home: Look, clock: Callable[[], float]) -> None:
        self.state = at_rest(home)
        self.shift = STILL  # the music's: degrees, and a part of the strength (core/color_motion.py)
        self.paused: Optional[float] = None  # since when the points stand still on their way
        self.follows = False  # the points are on the way back from where the music sent them
        self.clock = clock
        self._drawn: Optional[State] = None  # the state the colors are of
        self._shifted = self.shift  # and the shift
        self._next = 0.0  # when to look again; never once the points have arrived
        self._now: Tuple[Any, ...] = ()  # the points, turns, and so on that they are of
        self._stops: Dict[int, PerLayer] = {}
        self._built: Dict[Tuple[int, float], PerLayer] = {}
        self._old: List[int] = []  # the colors still to follow the points, in turn
        self._next_part = 0.0  # when the next of them may
        self.look(clock())

    def time(self) -> float:
        """The time that the points' moves go by."""
        return self.clock() if self.paused is None else self.paused

    def pause(self, on: bool, now: float) -> None:
        """Stop the moves where they are, or let them go on from there."""
        if on:
            self.paused = now if self.paused is None else self.paused
        elif self.paused is not None:
            self.state, self.paused = held(self.state, now - self.paused), None

    def look(self, now: float) -> None:
        """Take the points' new places, if they moved, at most every ``STEP_SECONDS``.

        The colors follow the music one a frame: it moves them many times a second, and all
        at once can cost a frame its refresh. For anything else they change together.
        """
        state, shift, clock = self.state, self.shift, now
        now = now if self.paused is None else self.paused
        glides = self.follows and now >= self._next
        if state is not self._drawn or now >= self._next and not glides:
            self._place(state, shift, now)
            self._old.clear()
            self._stops.clear()
            self._built.clear()
        elif glides or shift is not self._shifted:
            self._place(state, shift, now)
            self._old += [part for part in self._stops if part not in self._old]
        if self._old and clock >= self._next_part:
            self._next_part = clock + PART_SECONDS
            part = self._old.pop(0)
            del self._stops[part]  # made anew when a layer asks, so an unused one never is
            for key in [key for key in self._built if key[0] == part]:
                del self._built[key]

    def _place(self, state: State, shift: Shift, now: float) -> None:
        resting = all(move.part(now) >= 1.0 for move in state.moves)
        self._drawn, self._next = state, math.inf if resting else now + STEP_SECONDS
        self._shifted = shift
        (bottom, shown0), (top, shown1), *rest = (move.at(now) for move in state.moves)
        self._now = ((shifted(bottom, shift), shown0), (shifted(top, shift), shown1), *rest)

    def stops(self, part: int) -> PerLayer:
        """Color ``part`` + 1, worked out when a layer first asks: both points, turned."""
        stops = self._stops.get(part)
        if stops is None:
            (bottom, shown0), (top, shown1), (turns, turning), ((dim,), dimming), (blends, blending) = self._now
            turn, shown = (turns[part - 1], turning) if part else (0.0, 1.0)
            shown = min(shown, dimming, blending)
            stops = _gradient((bottom[0] + turn, *bottom[1:]), (top[0] + turn, *top[1:]),
                              (min(shown0, shown), min(shown1, shown)), dim, blends[3 * part:3 * part + 3])
            self._stops[part] = stops
        return stops

    def tables(self, part: int, brightness: float) -> PerLayer:
        """The lookup tables, built once for all layers of one brightness."""
        built = self._built.get((part, brightness))
        if built is None:
            stops = self.stops(part)
            built = PerLayer(lambda layer: build_lut(stops[layer], brightness, LUT_SIZE))
            self._built[part, brightness] = built
        return built


__all__ = [
    "AROUND", "BOTH", "BOTTOM", "COOLER", "CUT", "ColorMap", "DIM_MAX", "DIP", "EVEN", "LIGHT_MIN", "LINKED", "Look",
    "MOVE_SECONDS_MAX", "Move", "NUDGES", "Point", "RGB", "STILL", "Shift", "State", "TOP", "WARMER",
    "WAYS", "WHICH", "at_rest", "carried_over", "color_at", "go", "nudged", "point_of", "sent_home",
    "shifted", "turn_between", "turned_round",
]
