"""Loose particles that ride on a ``current-bars`` layer (its ``particle_*`` settings).

They are one-pixel bodies: gravity pulls them down, a rising bar throws the ones
resting on it, they bounce, stack one per pixel, and slide off toward lower
neighbors. The sides turn them back, but they can fly out over the top and fall in again. One that has settled fades out and waits, unseen and out of everyone's way,
at its home column until the bar there rises and throws it. Homes are spread evenly
across the panel, or they would all end up where the music is quiet.

With ``particle_radius`` above 1 they are balls instead: they rest across the bars under
them, pile up round, and roll off each other. Their contacts are worked out ball by ball
in Python (``_pile``), so they cost more than one-pixel particles.

Layers' particles ignore each other unless ``particle_interact`` puts them in one
``ParticlePool``. Bars only ever move their own layer's.

``ParticleField.step`` runs on the render thread with real elapsed time. It works in
buffers made at construction and allocates no arrays. Two allocations are named: the
lists of particle positions ``draw`` hands to the canvas, and those ``_pile`` reads.

Units: x in columns, y in pixels above the bottom row (a ball's lowest one), time in
seconds.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
import math
from typing import Any

import numpy as np  # type: ignore

from visualizers.lines import line_drawer


PARTICLE_COUNT_MAX = 128
_SLOTS = 2048  # the most particles one sort can hold: 16 layers of 128
PARTICLE_RADIUS_MAX = 15
PARTICLE_COLORS = ("white", "bar", "contrast", "peak", "theme")

# Longest interval one step moves the particles by; a longer stall counts as this.
MAX_STEP_SECONDS = 0.05
# After a longer gap (a hidden layer shown again) bar motion is old: throw nothing.
STALE_SECONDS = 0.25
MAX_RISE = 4.0  # panel heights per second
CEILING = 3.0  # panel heights: far out of sight, and within what _sort_into can order
MAX_DRIFT = 1.0  # panel widths per second
GROUND_DRAG, AIR_DRAG = 6.0, 0.5  # sideways speed lost, per second
SLOPE_LIMIT = 4.0  # pixels of drop beyond which a slope gets no steeper
CLIMB = 1.5  # pixels a particle can step up into the next column
ROLL_UP = 1.0  # panel heights per second a ball is pushed up off one it overlaps
ROLL_STEP = 0.5  # pixels of drop beside a ball that still hold it
DIM_SECONDS = 0.5  # how long a settled one takes to disappear
FAINTEST = 0.15  # below this share of its color it is not drawn
# A bar stirs its particles once it has climbed this share of the panel within about
# STIR_SECONDS. Its speed alone won't do: one pixel of flicker is fast.
STIR_CLIMB, STIR_SECONDS = 1 / 16, 0.5

_WHEN_PARTICLES = {"field": "particles_enabled", "values": [True]}

# The layer descriptor's fields for the "particles" group; core.layer_plan validates
# them from here too.
PARTICLE_FIELDS: tuple[dict[str, Any], ...] = (
    {"name": "particles_enabled", "label": "Particles",
     "type": "boolean", "default": False,
     "help": "Loose particles on top of the bars: rising bars throw them, and they fall, bounce, and slide downhill."},
    {"name": "particle_count", "label": "Count",
     "shown_when": _WHEN_PARTICLES,
     "type": "integer", "min": 1, "max": PARTICLE_COUNT_MAX, "default": 48,
     "help": "How many particles there are. 64 would cover a flat panel one deep."},
    {"name": "particle_radius", "label": "Radius",
     "shown_when": _WHEN_PARTICLES,
     "type": "integer", "min": 1, "max": PARTICLE_RADIUS_MAX, "default": 1,
     "help": "1 is a single pixel. More makes balls that rest across the bars, pile up, and roll off each other: 3 is 5 pixels across, 15 is 29. Use fewer of bigger ones."},
    {"name": "particle_color", "label": "Particle color",
     "shown_when": _WHEN_PARTICLES,
     "type": "choice", "choices": list(PARTICLE_COLORS), "default": "white",
     "help": "White, the layer theme's color at the particle's height (bar), the opposite of that color (contrast), the theme's top color (peak), or a theme of the particles' own (theme)."},
    # Its choices are the registered themes, which core.layer_plan fills in.
    {"name": "particle_theme", "label": "Particle theme",
     "shown_when": {"field": "particle_color", "values": ["theme"]},
     "type": "choice", "default": "ocean",
     "help": "Color theme for the particles alone: each takes its color at the particle's height."},
    {"name": "particle_gravity", "label": "Gravity (heights/s²)",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.2, "max": 20.0, "default": 3.0,
     "help": "How hard particles are pulled down, in panel heights per second squared. Low floats; high snaps back to the bars."},
    {"name": "particle_kick", "label": "Kick",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 4.0, "default": 0.6,
     "help": "How much of a rising bar's speed its particles leave with. 1 is the bar's own speed, higher throws them further, 0 only lifts them."},
    {"name": "particle_bounce", "label": "Bounce",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 0.95, "default": 0.1,
     "help": "Speed kept after landing or hitting a side. 0 lands dead; 0.95 keeps bouncing."},
    {"name": "particle_slide", "label": "Slide",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 4.0, "default": 1.0,
     "help": "How strongly resting particles run downhill to shorter bars. 0 keeps them where they land."},
    {"name": "particle_scatter", "label": "Scatter",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 2.0, "default": 0.4,
     "help": "Random sideways speed added when a bar throws a particle, as a share of the bar's speed. 0 throws straight up."},
    {"name": "particle_fade_seconds", "label": "Fade after (s)",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 30.0, "default": 1.0,
     "help": "Particles that have settled this long fade out, and come back when a rising bar throws them. 0 keeps them where they settle."},
    {"name": "particle_interact", "label": "Interact with other particles",
     "shown_when": _WHEN_PARTICLES,
     "type": "boolean", "default": False,
     "help": "These particles bounce off and stack on each other and those of every other visible layer that has this on. They still stand on and are thrown by this layer's bars only."},
)


def _sort_into(
    order: np.ndarray, major: np.ndarray, minor: np.ndarray,
    slot: np.ndarray, whole: np.ndarray, part: np.ndarray,
) -> None:
    """Fill ``order`` with the slots sorted by ``major`` (integers), then ``minor``.

    One sortable integer each: major, minor in 1/256 pixel (below 256), slot.
    ``whole`` and ``part`` are integer and float scratch.
    """
    np.multiply(minor, 256.0, out=part)
    np.maximum(part, 0.0, out=part)
    np.minimum(part, 65535.0, out=part)
    np.copyto(order, part, casting="unsafe")
    np.multiply(major, 65536, out=whole)
    np.add(order, whole, out=order)
    np.multiply(order, _SLOTS, out=order)
    np.add(order, slot, out=order)
    order.sort()
    np.remainder(order, _SLOTS, out=order)


def _count_in_runs(
    keys: np.ndarray, slot: np.ndarray, out: np.ndarray, flag: np.ndarray
) -> None:
    """Number the entries of each run of equal ``keys`` from 0, into ``out``."""
    np.copyto(out, slot)
    np.equal(keys[1:], keys[:-1], out=flag[1:])
    flag[0] = False
    np.copyto(out, 0, where=flag)
    np.maximum.accumulate(out, out=out)
    np.subtract(slot, out, out=out)


def _ball(radius: int) -> tuple[int, ...]:
    """Half the width of each row of a ball, from its lowest row up."""
    return tuple(
        int(math.sqrt((radius - 0.75) ** 2 - row * row)) for row in range(1 - radius, radius)
    )


@lru_cache(maxsize=None)  # filled as fields are made, before their first frame
def _contact(lower: int, upper: int) -> tuple[tuple[int, float], ...]:
    """How far above the lower ball's y the upper one rests, per column between them."""
    reach = lower + upper - 1  # between their centers when they touch
    return tuple(
        (across, lower - upper + math.sqrt(reach * reach - across * across))
        for across in range(1 - reach, reach)
    )


_PAD = 2 * PARTICLE_RADIUS_MAX  # columns past each side that a contact can reach


def _pile(fields: "tuple[ParticleField, ...]", dt: float, *, together: bool) -> None:
    """Find what each ball stands on: its own layer's bars, or a ball that is held up.

    From the lowest up, each is placed over the ones already placed, whose tops are kept
    per column (one list per radius to rest there). It is pushed up off one it overlaps at
    ROLL_UP, so rolling into another doesn't make it jump. ``together`` also bounces the
    ones that meet in the air off each other; otherwise those pass through.
    """
    low = -math.inf
    size = fields[0].width + 2 * _PAD
    tops = {field.radius: [low] * size for field in fields}
    owners: dict[int, list] = {radius: [None] * size for radius in tops}
    reads, balls = [], []
    for index, field in enumerate(fields):
        columns, heights = field.column.tolist(), field.y.tolist()
        reads.append((field, columns, heights, field._ground.tolist(), field._rise.tolist(),
                      [0.0] * field.count, [False] * field.count,
                      [0.0] * field.count, [0.0] * field.count))
        balls += [
            (height + field.radius, index, ball)
            for ball, (height, hidden) in enumerate(zip(heights, field.hidden.tolist()))
            if not hidden
        ]
    balls.sort()
    for _, index, ball in balls:
        field, columns, heights, ground, rise, lifts, touch, right, left = reads[index]
        radius, column, y = field.radius, columns[ball], heights[ball]
        mine, under = tops[radius], column + _PAD
        lift, held = 0.0, False
        if y <= ground[column]:
            y, held, lift = ground[column], True, rise[column]
        if y <= mine[under]:
            below, other, other_held, other_lift = owners[radius][under]
            if other_held:
                held = True
                lift = max(lift, other_lift)
            elif not held:
                _collide(field, ball, y, below, other)
            y = min(mine[under], y + (ROLL_UP * field.height + other_lift) * dt)
        y = min(y, field._ceiling)
        heights[ball], lifts[ball], touch[ball] = y, lift, held
        if held and field.slide > 0.0:
            # How far it would drop one radius to each side, among what is already placed.
            # Anything higher on the way holds it: a dip too narrow for it is no hole.
            beside = column + radius
            if beside <= field.width - radius and (
                max(ground[column + 1:beside + 1]) <= y
                and max(mine[under + 1:under + radius + 1]) <= y
            ):
                right[ball] = y - max(ground[beside], mine[under + radius])
            beside = column - radius
            if beside >= radius - 1 and (
                max(ground[beside:column]) <= y and max(mine[under - radius:under]) <= y
            ):
                left[ball] = y - max(ground[beside], mine[under - radius])
        if held or together:
            owner = (field, ball, held, lift)
            for upper, top in tops.items():
                owned = owners[upper]
                for across, above in _contact(radius, upper):
                    if y + above > top[under + across]:
                        top[under + across] = y + above
                        owned[under + across] = owner
    for field, _, heights, _, _, lifts, touch, right, left in reads:
        field.y[:], field._lift[:], field._touch[:] = heights, lifts, touch
        field._ball_right[:], field._ball_left[:] = right, left


def _collide(field: "ParticleField", ball: int, y: float, below: "ParticleField", other: int) -> None:
    """Trade speed between two equal balls that overlap in the air, if they are closing."""
    across = float(field.x[ball] - below.x[other])
    up = y + field.radius - float(below.y[other]) - below.radius
    apart = math.hypot(across, up)
    if apart == 0.0:
        return
    across, up = across / apart, up / apart
    closing = float(below.vx[other] - field.vx[ball]) * across + float(below.vy[other] - field.vy[ball]) * up
    if closing <= 0.0:
        return
    push = closing * (0.5 + 0.25 * (field.bounce + below.bounce))
    field.vx[ball] += push * across
    field.vy[ball] += push * up
    below.vx[other] -= push * across
    below.vy[other] -= push * up


class ParticleField:
    """The particles' positions and speeds, and the ground they last stood on."""

    def __init__(
        self,
        *,
        count: int,
        gravity: float,
        kick: float,
        bounce: float,
        slide: float,
        scatter: float,
        fade_seconds: float = 0.0,
        radius: int = 1,
        width: int = 64,
        height: int = 64,
        seed: int | None = None,
    ) -> None:
        self.count, self.width, self.height = count, width, height
        self.radius = radius = max(1, min(radius, (min(width, height) + 1) // 2))
        self._rows = _ball(radius)
        self._ceiling = CEILING * height
        # x stays in [_x_low, _x_high), so a ball is never cut off by the panel's sides.
        self._x_low, self._x_high = radius - 1.0, width - radius + 1.0
        # A ball stands on every bar under it, each as far above its lowest pixel.
        self._overhang = tuple(
            (across, float(min(row for row, half in enumerate(self._rows) if half >= across)))
            for across in range(1, radius)
        )
        self.gravity = gravity * height
        self.kick, self.bounce = kick, bounce
        self.slide = slide * self.gravity / SLOPE_LIMIT
        self.scatter = scatter
        self.fade_seconds = fade_seconds
        self._rng = np.random.default_rng(seed)
        self.last_time: float | None = None
        self.pool: ParticlePool | None = None  # set by ParticlePool.add

        # Everyone starts over its home: waiting unseen for a bar to throw it, or, when
        # they never fade, falling in from near the top.
        room = self._x_high - self._x_low
        self.home = np.floor(self._x_low + (np.arange(count) + 0.5) * room / count) + 0.5
        self._home_column = self.home.astype(np.int64)
        self.x = self.home.copy()
        self.y = self._rng.uniform(height * 0.6, height - 1.0, count)
        self.vx = np.zeros(count)
        self.vy = np.zeros(count)
        self.idle = np.zeros(count)  # seconds on its feet since its bar last stirred
        self.hidden = np.full(count, fade_seconds > 0.0)
        self.awake = fade_seconds <= 0.0  # False while all are hidden: nothing to move
        self.light = np.where(self.hidden, 0.0, 1.0)  # share of its color it shows
        # Each particle's own leaning, so an even heap falls to both sides.
        self._lean_right = self._rng.uniform(0.5, 1.5, count)
        self._lean_left = 2.0 - self._lean_right

        # Per column: bar tops (continuous, then whole pixels as drawn), the last
        # tops, upward speed, heap height, and the drop to each neighbor.
        self._tops = np.zeros(width)
        self._bare_tops = np.zeros(width)
        self._last_tops = np.zeros(width)
        self._rise = np.zeros(width)
        self._ground = np.zeros(width)
        self._low = np.zeros(width)  # where each bar has lately been, at the lowest
        self._stir = np.zeros(width, np.bool_)
        self._still = np.zeros(width, np.bool_)
        # Hidden particles each get a column of their own past the panel, so they hold
        # nothing up. Only the panel's columns are read back.
        self._heap_all = np.zeros(max(width, height) + _SLOTS)
        self._heap = self._heap_all[:width]
        self._drop_right = np.zeros(width)
        self._drop_left = np.zeros(width)
        # Per particle scratch.
        self.column = self.x.astype(np.int64)
        self._parked = max(width, height) + np.arange(count, dtype=np.int64)
        self._group = np.zeros(count, np.int64)
        self._target = np.zeros(count, np.int64)
        self._order = np.zeros(count, np.int64)
        self._sorted_column = np.zeros(count, np.int64)
        self._slot = np.arange(count, dtype=np.int64)
        self._first = np.zeros(count, np.int64)
        self._rank_sorted = np.zeros(count)
        self._rank = np.zeros(count)
        self._floor = np.zeros(count)
        self._lift = np.zeros(count)
        self._ball_right = np.zeros(count)
        self._ball_left = np.zeros(count)
        self._a = np.zeros(count)
        self._b = np.zeros(count)
        self._drag = np.zeros(count)
        self._flag = np.zeros(count, np.bool_)
        self._touch = np.zeros(count, np.bool_)

    def step(self, bars: np.ndarray, now: float) -> None:
        """Advance to monotonic time ``now`` over ``bars`` (1.0 is the full panel)."""
        gap = None if self.last_time is None else now - self.last_time
        self.last_time = now
        pool = self.pool
        fresh = gap is not None and 0.0 < gap <= STALE_SECONDS
        self._read_bars(bars, gap if fresh else None)
        if not fresh:
            np.copyto(self._low, self._tops)
        dt = 0.0 if gap is None else min(max(gap, 0.0), MAX_STEP_SECONDS)
        if dt > 0.0:
            if self.fade_seconds > 0.0:
                self._wake(dt)
            if self.awake:
                self._move(dt)
        if pool is not None:
            pool.moved(self, dt)  # settles every member once all have moved
        elif dt > 0.0 and self.awake:
            if self.piles:
                _pile((self,), dt, together=False)
            else:
                self._stand()
            self._react()
            self._settle(dt)

    @property
    def piles(self) -> bool:
        """Whether contacts are worked out ball by ball, for this field or its pool."""
        return self.radius > 1 if self.pool is None else self.pool.piles

    def _settle(self, dt: float) -> None:
        self._slide(dt)
        if self.fade_seconds > 0.0:
            self._fade(dt)

    def _wake(self, dt: float) -> None:
        """Find the bars that have really risen, and put their hidden particles on top."""
        low, stir, flag = self._low, self._stir, self._flag
        # Reads the slide's scratch, which is free until then.
        climb = self._drop_right
        np.subtract(self._tops, low, out=climb)
        np.multiply(climb, 1.0 - math.exp(-dt / STIR_SECONDS), out=climb)
        np.add(low, climb, out=low)
        np.minimum(low, self._tops, out=low)
        np.subtract(self._tops, low, out=climb)
        np.less_equal(self._rise, 0.0, out=self._still)
        np.copyto(climb, 0.0, where=self._still)
        np.greater_equal(climb, STIR_CLIMB * self.height, out=stir)
        if not stir.any():
            self._rise.fill(0.0)
            return
        # Flicker throws nothing either, or the ones on it would never settle.
        np.logical_not(stir, out=self._still)
        np.copyto(self._rise, 0.0, where=self._still)
        np.take(stir, self.column, out=flag, mode="clip")
        np.logical_and(flag, self.hidden, out=flag)
        np.copyto(self.idle, 0.0, where=flag)
        np.take(self._ground, self.column, out=self._a, mode="clip")
        np.copyto(self.y, self._a, where=flag)
        np.logical_not(flag, out=flag)
        np.logical_and(self.hidden, flag, out=self.hidden)
        self.awake = not self.hidden.all()

    def _fade(self, dt: float) -> None:
        """Dim the ones that have settled, and send the ones gone dark home."""
        idle, light, hidden, flag = self.idle, self.light, self.hidden, self._flag
        # Time on its feet, not at rest: a few can tumble between two low bars for ever.
        np.add(idle, dt, out=idle, where=self._touch)
        np.take(self._stir, self.column, out=flag, mode="clip")
        np.logical_and(flag, self._touch, out=flag)
        np.copyto(idle, 0.0, where=flag)
        np.subtract(light, dt / DIM_SECONDS, out=light)
        np.less(idle, self.fade_seconds, out=flag)
        np.copyto(light, 1.0, where=flag)
        np.copyto(light, 0.0, where=hidden)
        np.less_equal(light, 0.0, out=hidden)
        np.copyto(self.x, self.home, where=hidden)
        np.copyto(self.column, self._home_column, where=hidden)
        np.copyto(self.vx, 0.0, where=hidden)
        np.copyto(self.vy, 0.0, where=hidden)
        self.awake = not hidden.all()

    def _read_bars(self, bars: np.ndarray, gap: float | None) -> None:
        tops, rise = self._tops, self._rise
        np.fmax(bars, 0.0, out=tops)  # fmax also turns NaN into 0
        np.minimum(tops, 1.0, out=tops)
        np.multiply(tops, self.height, out=tops)
        if self._overhang:
            bare, part = self._bare_tops, self._drop_left  # the slide's, free until then
            np.copyto(bare, tops)
            for across, above in self._overhang:
                np.subtract(bare, above, out=part)
                np.maximum(tops[across:], part[:-across], out=tops[across:])
                np.maximum(tops[:-across], part[across:], out=tops[:-across])
        if gap is None:
            rise.fill(0.0)
        else:
            np.subtract(tops, self._last_tops, out=rise)
            np.divide(rise, gap, out=rise)
            np.maximum(rise, 0.0, out=rise)
        np.copyto(self._last_tops, tops)
        # The first free pixel above the bar as drawn; just out of sight on a full bar.
        np.floor(tops, out=self._ground)

    def _move(self, dt: float) -> None:
        x, y, vx, vy = self.x, self.y, self.vx, self.vy
        a, b, flag, column = self._a, self._b, self._flag, self.column
        limit = MAX_RISE * self.height
        np.subtract(vy, self.gravity * dt, out=vy)
        np.maximum(vy, -limit, out=vy)
        np.minimum(vy, limit, out=vy)
        np.multiply(vy, dt, out=a)
        np.add(y, a, out=y)

        # Sideways: turn back at the panel's edges and at a bar too tall to step onto.
        limit = MAX_DRIFT * self.width
        np.maximum(vx, -limit, out=vx)
        np.minimum(vx, limit, out=vx)
        np.multiply(vx, dt, out=a)
        np.add(x, a, out=a)  # where it would go
        np.copyto(column, x, casting="unsafe")
        np.floor(a, out=b)
        np.copyto(self._target, b, casting="unsafe")
        np.take(self._ground, self._target, out=self._floor, mode="clip")
        # One at rest has just sunk by a step's gravity: that is no part of the climb.
        np.add(y, CLIMB + self.gravity * dt * dt, out=b)
        np.greater(self._floor, b, out=flag)
        np.not_equal(self._target, column, out=self._touch)
        np.logical_and(flag, self._touch, out=flag)
        np.less(a, self._x_low, out=self._touch)
        np.logical_or(flag, self._touch, out=flag)
        np.greater_equal(a, self._x_high, out=self._touch)
        np.logical_or(flag, self._touch, out=flag)
        np.multiply(vx, -self.bounce, out=b)
        np.copyto(vx, b, where=flag)
        np.copyto(a, x, where=flag)
        np.copyto(x, a)
        np.copyto(column, x, casting="unsafe")

    def _stand(self) -> None:
        """Find what each particle stands on among its own layer's: a bar, or a heap."""
        order, columns, first = self._order, self._sorted_column, self._first
        # Rank 0 rests on the bar itself, rank 1 on that one, and so on.
        np.copyto(self._group, self.column)
        np.copyto(self._group, self._parked, where=self.hidden)
        _sort_into(order, self._group, self.y, self._slot, columns, self._a)
        np.take(self._group, order, out=columns, mode="clip")
        ranks = self._rank_sorted
        _count_in_runs(columns, self._slot, first, self._flag)
        # As floats first: an indexed write that converts would copy both arrays.
        np.copyto(ranks, first)
        self._rank[order] = ranks
        # The last write per column wins: its highest rank plus one.
        self._heap.fill(0.0)
        np.add(ranks, 1.0, out=ranks)
        self._heap_all[columns] = ranks

        y, floor = self.y, self._floor
        np.take(self._ground, self.column, out=floor, mode="clip")
        np.add(floor, self._rank, out=floor)
        np.minimum(floor, self._ceiling, out=floor)
        np.less_equal(y, floor, out=self._touch)
        np.maximum(y, floor, out=y)
        np.take(self._rise, self.column, out=self._lift, mode="clip")

    def _react(self) -> None:
        """Bounce or throw the ones that touch something, and turn back at the ceiling."""
        y, vx, vy = self.y, self.vx, self.vy
        a, b, lift, touch = self._a, self._b, self._lift, self._touch
        ceiling = self._ceiling
        # Leaving speed: the bar's share plus what the fall gives back.
        np.multiply(lift, self.kick, out=a)
        np.minimum(vy, 0.0, out=b)
        np.multiply(b, self.bounce, out=b)
        np.subtract(a, b, out=a)
        np.maximum(a, vy, out=a)
        if self.scatter > 0.0:
            # Scatter only what the bar really throws, not what it already carries.
            np.subtract(a, vy, out=b)
            np.minimum(b, lift, out=b)
            np.copyto(vy, a, where=touch)
            self._rng.random(out=a)
            np.subtract(a, 0.5, out=a)
            np.multiply(a, b, out=a)
            np.multiply(a, 2.0 * self.scatter, out=a)
            np.add(vx, a, out=vx, where=touch)
        else:
            np.copyto(vy, a, where=touch)

        np.greater(y, ceiling, out=self._flag)
        np.minimum(y, ceiling, out=y)
        np.multiply(vy, -self.bounce, out=b)
        np.copyto(vy, b, where=self._flag)

    def _slide(self, dt: float) -> None:
        """Push the resting ones downhill, and slow everyone's sideways speed."""
        vx, touch = self.vx, self._touch
        if self.slide > 0.0 and self.piles:
            right, left, a = self._ball_right, self._ball_left, self._a
            for drop in (right, left):
                np.subtract(drop, ROLL_STEP, out=drop)
                np.maximum(drop, 0.0, out=drop)
                np.minimum(drop, SLOPE_LIMIT, out=drop)
            np.multiply(right, self._lean_right, out=right)
            np.multiply(left, self._lean_left, out=left)
            np.subtract(right, left, out=a)
            np.multiply(a, self.slide * dt, out=a)
            np.add(vx, a, out=vx, where=touch)
        elif self.slide > 0.0:
            heap, right, left = self._heap, self._drop_right, self._drop_left
            np.add(heap, self._ground, out=heap)
            # The edges have no lower neighbor. A one-pixel step holds.
            np.subtract(heap[:-1], heap[1:], out=right[:-1])
            np.negative(right[:-1], out=left[1:])
            for drop in (right, left):
                np.subtract(drop, 1.0, out=drop)
                np.maximum(drop, 0.0, out=drop)
                np.minimum(drop, SLOPE_LIMIT, out=drop)
            right[-1] = left[0] = 0.0
            a, b = self._a, self._b
            np.take(right, self.column, out=a, mode="clip")
            np.multiply(a, self._lean_right, out=a)
            np.take(left, self.column, out=b, mode="clip")
            np.multiply(b, self._lean_left, out=b)
            np.subtract(a, b, out=a)
            np.multiply(a, self.slide * dt, out=a)
            np.add(vx, a, out=vx, where=touch)
        self._drag.fill(math.exp(-AIR_DRAG * dt))
        np.copyto(self._drag, math.exp(-GROUND_DRAG * dt), where=touch)
        np.multiply(vx, self._drag, out=vx)

    def draw(self, canvas: Any, theme: Any, color_mode: str) -> None:
        """Color by ``theme`` at each particle's height; "theme" reads it as "bar" does."""
        if not self.awake:
            return
        mode = "bar" if color_mode == "theme" else color_mode
        width, height = self.width, self.height
        set_pixel = canvas.SetPixel
        ball = self._rows if self.radius > 1 else None
        line = line_drawer(canvas) if ball else None
        for x, y, light in zip(self.column.tolist(), self.y.tolist(), self.light.tolist()):
            if light < FAINTEST:
                continue
            if y >= height:  # above the panel
                continue
            row = int(y)
            across = x / width
            color = theme.get_peak_color(
                mode, theme.get_color(row / height, across), across
            )
            if light < 1.0:
                color = [int(part * light) for part in color]
            row = height - 1 - row
            if ball is None:
                set_pixel(x, row, *color)
                continue
            for up, half in enumerate(ball):
                if up > row:  # the rest is above the panel
                    break
                if line is not None:
                    line(canvas, x - half, row - up, x + half, row - up, color)
                    continue
                for column in range(x - half, x + half + 1):
                    set_pixel(column, row - up, *color)

    def adopt(self, previous: "ParticleField") -> None:
        """Keep the particles both fields have; extra new ones start as in a new field."""
        if (previous.width, previous.height) != (self.width, self.height):
            return
        shared = min(self.count, previous.count)
        for name in ("x", "y", "vx", "vy", "idle", "light", "hidden"):
            getattr(self, name)[:shared] = getattr(previous, name)[:shared]
        if self.radius != previous.radius:  # it may not fit where the old one was
            np.clip(self.x, self._x_low, self._x_high - 0.5, out=self.x)
            np.copyto(self.x, self.home, where=self.hidden)
        np.copyto(self.column, self.x, casting="unsafe")
        if self.fade_seconds <= 0.0:  # nothing would bring them back
            np.take(previous._ground, self.column, out=self._a, mode="clip")
            np.copyto(self.y, self._a, where=self.hidden)
            self.light.fill(1.0)
            self.hidden.fill(False)
        self.awake = not self.hidden.all()
        if self.radius != previous.radius:  # its bar tops are another shape: start afresh
            return
        np.copyto(self._last_tops, previous._last_tops)
        np.copyto(self._low, previous._low)
        self.last_time = previous.last_time


class ParticlePool:
    """The particles of the visible layers that interact, settled as one crowd.

    Each member moves itself against its own bars. When the last one of a frame has
    moved, the pool finds what every particle stands on (its own layer's bar, or a
    particle that is held up), lets each member react, and then trades speed between
    the ones that meet in the air. Contacts come from two sorts, by column and by row,
    so the cost grows with the particles and not with their pairs.
    """

    def __init__(self) -> None:
        self.members: tuple[ParticleField, ...] = ()
        self.piles = False  # any member's radius is above 1
        self._moved = 0  # one bit per member that has moved this frame

    def add(self, field: ParticleField) -> None:
        """Join ``field`` and size the buffers (at compile time, never per frame)."""
        self.members += (field,)
        field.pool = self
        self.piles = self.piles or field.radius > 1
        starts = np.cumsum([0] + [member.count for member in self.members]).tolist()
        self._parts = tuple(slice(*ends) for ends in zip(starts, starts[1:]))
        count = starts[-1]
        self._slot = np.arange(count, dtype=np.int64)
        self._place = np.arange(count, dtype=np.float64)
        self._order = np.zeros(count, np.int64)
        self._key = np.zeros(count, np.int64)
        self._whole = np.zeros(count, np.int64)
        self._run = np.zeros(count, np.int64)
        self._column, self._x, self._y, self._speed = (np.zeros(count) for _ in range(4))
        self._floor, self._rise, self._bounce = (np.zeros(count) for _ in range(3))
        self._a, self._b, self._c, self._d = (np.zeros(count) for _ in range(4))
        self._flag = np.zeros(count, np.bool_)
        self._link = np.zeros(count, np.bool_)
        self._held = np.zeros(count, np.bool_)
        self._parked = self.members[0]._parked[0] + self._slot
        self._parked_place = self._parked.astype(np.float64)
        self._hidden = np.zeros(count, np.bool_)
        for member, part in zip(self.members, self._parts):
            self._bounce[part] = member.bounce

    def moved(self, field: ParticleField, dt: float) -> None:
        bit = 1 << self.members.index(field)
        # A repeat means the last frame ended early; start over with this one.
        self._moved = bit if self._moved & bit else self._moved | bit
        if self._moved != (1 << len(self.members)) - 1:
            return
        self._moved = 0
        if not any(member.awake for member in self.members):
            return
        if self.piles:
            _pile(tuple(member for member in self.members if member.awake), dt, together=True)
        else:
            self._stand()
        for member in self.members:
            if member.awake:
                member._react()
        if dt > 0.0 and not self.piles:
            # It takes two in view to meet, and two in the air to meet up and down.
            np.logical_not(self._hidden, out=self._flag)
            if np.count_nonzero(self._flag) > 1:
                np.logical_not(self._held, out=self._link)
                np.logical_and(self._link, self._flag, out=self._link)
                if np.count_nonzero(self._link) > 1:
                    self._meet(dt, vertical=True)
                self._meet(dt, vertical=False)
        for member in self.members:
            if member.awake:
                member._settle(dt)

    def _stand(self) -> None:
        order, key, run = self._order, self._key, self._run
        y, floor, a, b, c, d = self._y, self._floor, self._a, self._b, self._c, self._d
        flag, link, held = self._flag, self._link, self._held
        ceiling = self.members[0]._ceiling
        for member, part in zip(self.members, self._parts):
            if not member.awake:  # out of everyone's way; the rest can stay as it was
                self._hidden[part] = True
                np.copyto(self._column[part], self._parked_place[part])
                continue
            np.take(member._ground, member.column, out=member._floor, mode="clip")
            np.take(member._rise, member.column, out=member._lift, mode="clip")
            np.copyto(self._column[part], member.column)
            np.copyto(self._column[part], self._parked_place[part], where=member.hidden)
            np.copyto(self._hidden[part], member.hidden)
            np.copyto(y[part], member.y)
            np.copyto(floor[part], member._floor)
            np.copyto(self._rise[part], member._lift)
        np.less_equal(y, floor, out=held)
        np.copyto(key, self._column, casting="unsafe")
        # Ordered as they were before any bar lifts them, so a rising bar's particle
        # carries the ones above it. The offset keeps those below the floor in order.
        np.add(y, 16.0, out=b)
        _sort_into(order, key, b, self._slot, self._whole, a)
        np.maximum(y, floor, out=y)

        # From the bottom of each column up, every particle is at least one pixel above
        # the one below: a running maximum of (height - place), kept apart by column.
        np.take(self._column, order, out=c, mode="clip")
        np.multiply(c, 4.0 * _SLOTS, out=c)
        np.subtract(c, self._place, out=c)
        np.take(y, order, out=b, mode="clip")
        np.add(b, c, out=b)
        np.maximum.accumulate(b, out=b)
        np.subtract(b, c, out=b)  # settled heights, sorted

        # Linked: resting on the one below. The columns' own offsets are far apart.
        np.take(self._column, order, out=a, mode="clip")
        np.equal(a[1:], a[:-1], out=link[1:])
        np.subtract(b[1:], b[:-1], out=d[1:])
        np.less_equal(d[1:], 1.0 + 1e-6, out=flag[1:])
        np.logical_and(link[1:], flag[1:], out=link[1:])
        link[0] = False
        # Number the linked piles, then carry a bar's speed up each from the ones it
        # holds. -1 marks a pile no bar holds: it is in the air.
        np.logical_not(link, out=flag)
        np.copyto(run, flag)  # converted first: a mixed-type call would copy
        np.cumsum(run, out=run)
        np.take(self._rise, order, out=a, mode="clip")
        np.minimum(a, 1e6, out=a)
        np.take(held, order, out=flag, mode="clip")
        np.logical_not(flag, out=flag)
        np.copyto(a, -1.0, where=flag)
        np.copyto(c, run)
        np.multiply(c, 1e7, out=c)
        np.add(a, c, out=a)
        np.maximum.accumulate(a, out=a)
        np.subtract(a, c, out=a)

        np.minimum(b, ceiling, out=b)
        y[order] = b
        c[order] = a
        np.greater_equal(c, 0.0, out=held)
        np.maximum(c, 0.0, out=c)
        for member, part in zip(self.members, self._parts):
            if not member.awake:
                continue
            np.copyto(member.y, y[part])
            np.copyto(member._lift, c[part])
            np.copyto(member._touch, held[part])
        # Each member's heaps: the held particles at or above its own bar, per column.
        np.take(self._column, order, out=a, mode="clip")
        np.copyto(key, a, casting="unsafe")
        np.take(held, order, out=link, mode="clip")
        for member in self.members:
            if not member.awake or member.slide <= 0.0:  # only a slide reads them
                continue
            np.take(member._ground, key, out=a, mode="clip")
            np.greater_equal(b, a, out=flag)
            np.logical_and(flag, link, out=flag)
            np.copyto(d, flag)
            np.cumsum(d, out=c)
            # The count before each column began, carried along the column.
            np.subtract(c, d, out=d)
            np.equal(key[1:], key[:-1], out=flag[1:])
            flag[0] = False
            np.copyto(d, 0.0, where=flag)
            np.maximum.accumulate(d, out=d)
            np.subtract(c, d, out=c)
            member._heap.fill(0.0)
            member._heap_all[key] = c  # the last write per column wins

    def _meet(self, dt: float, *, vertical: bool) -> None:
        """Trade speed between airborne neighbors about to touch, by column or by row."""
        order, key, speed, held = self._order, self._key, self._speed, self._held
        a, b, c, d, flag, link = self._a, self._b, self._c, self._d, self._flag, self._link
        for member, part in zip(self.members, self._parts):
            if not member.awake:
                continue
            np.copyto(self._y[part], member.y)
            np.copyto(self._x[part], member.x)
            np.copyto(speed[part], member.vy if vertical else member.vx)
        across, along = (self._column, self._y) if vertical else (self._y, self._x)
        np.copyto(key, across, casting="unsafe")
        np.copyto(key, self._parked, where=self._hidden)
        _sort_into(order, key, along, self._slot, self._whole, a)
        np.take(key, order, out=self._run, mode="clip")
        np.equal(self._run[1:], self._run[:-1], out=link[1:])
        np.take(along, order, out=a, mode="clip")
        np.take(speed, order, out=b, mode="clip")
        # Closing speed, and the gap that is left after one more step like this one:
        # looking ahead keeps fast ones from passing through each other.
        closing, gap = c[1:], d[1:]
        np.subtract(b[:-1], b[1:], out=closing)
        np.greater(closing, 0.0, out=flag[1:])
        np.logical_and(link[1:], flag[1:], out=link[1:])
        np.subtract(a[1:], a[:-1], out=gap)
        np.multiply(closing, dt, out=a[1:])
        np.subtract(gap, a[1:], out=gap)
        np.less(gap, 1.0, out=flag[1:])
        np.logical_and(link[1:], flag[1:], out=link[1:])
        if vertical:
            # What is held up lands and is thrown in _stand and _react instead.
            np.take(held, order, out=flag, mode="clip")
            np.logical_not(flag, out=flag)
            np.logical_and(link[1:], flag[1:], out=link[1:])
            np.logical_and(link[1:], flag[:-1], out=link[1:])
        # Equal masses: each takes half of the closing speed, plus the bounce.
        np.take(self._bounce, order, out=a, mode="clip")
        np.add(a[1:], a[:-1], out=gap)
        np.multiply(gap, 0.25, out=gap)
        np.add(gap, 0.5, out=gap)
        np.multiply(closing, gap, out=closing)
        np.logical_not(link[1:], out=flag[1:])
        np.copyto(closing, 0.0, where=flag[1:])
        np.add(b[1:], closing, out=b[1:])
        np.subtract(b[:-1], closing, out=b[:-1])
        speed[order] = b
        for member, part in zip(self.members, self._parts):
            if member.awake:
                np.copyto(member.vy if vertical else member.vx, speed[part])


def particle_field(
    settings: Mapping[str, Any], width: int, height: int
) -> ParticleField | None:
    """The field a layer's normalized settings ask for, or None with particles off."""
    if not settings["particles_enabled"]:
        return None
    return ParticleField(
        count=settings["particle_count"],
        gravity=settings["particle_gravity"],
        kick=settings["particle_kick"],
        bounce=settings["particle_bounce"],
        slide=settings["particle_slide"],
        scatter=settings["particle_scatter"],
        fade_seconds=settings["particle_fade_seconds"],
        radius=settings["particle_radius"],
        width=width,
        height=height,
    )


__all__ = [
    "PARTICLE_COLORS",
    "PARTICLE_COUNT_MAX",
    "PARTICLE_FIELDS",
    "PARTICLE_RADIUS_MAX",
    "ParticleField",
    "ParticlePool",
    "particle_field",
]
