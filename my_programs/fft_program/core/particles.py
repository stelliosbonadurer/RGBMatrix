"""Loose particles that ride on a ``current-bars`` layer (its ``particle_*`` settings).

They are one-pixel bodies: gravity pulls them down, a rising bar throws the ones
resting on it, they bounce, stack one per pixel, and slide off toward lower
neighbors. One that has lain still for a while drops in again over a lit bar, or they
would all end up where the music is quiet.

``ParticleField.step`` runs on the render thread with real elapsed time. It works in
buffers made at construction and allocates no arrays. ``draw`` names one allocation:
the lists of particle positions it hands to ``SetPixel``.

Units: x in columns, y in pixels above the bottom row, time in seconds.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

import numpy as np  # type: ignore


PARTICLE_COUNT_MAX = 128
PARTICLE_COLORS = ("white", "bar", "contrast", "peak")

# Longest interval one step moves the particles by; a longer stall counts as this.
MAX_STEP_SECONDS = 0.05
# After a longer gap (a hidden layer shown again) bar motion is old: throw nothing.
STALE_SECONDS = 0.25
MAX_RISE = 4.0  # panel heights per second
MAX_DRIFT = 1.0  # panel widths per second
GROUND_DRAG, AIR_DRAG = 6.0, 0.5  # sideways speed lost, per second
SLOPE_LIMIT = 4.0  # pixels of drop beyond which a slope gets no steeper
CLIMB = 1.0  # pixels a particle can step up into the next column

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
    {"name": "particle_color", "label": "Particle color",
     "shown_when": _WHEN_PARTICLES,
     "type": "choice", "choices": list(PARTICLE_COLORS), "default": "white",
     "help": "White, the theme's color at the particle's height (bar), the opposite of that color (contrast), or the theme's top color (peak)."},
    {"name": "particle_gravity", "label": "Gravity (heights/s²)",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.2, "max": 20.0, "default": 4.0,
     "help": "How hard particles are pulled down, in panel heights per second squared. Low floats; high snaps back to the bars."},
    {"name": "particle_kick", "label": "Kick",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 4.0, "default": 1.0,
     "help": "How much of a rising bar's speed its particles leave with. 1 is the bar's own speed, higher throws them further, 0 only lifts them."},
    {"name": "particle_bounce", "label": "Bounce",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 0.95, "default": 0.45,
     "help": "Speed kept after landing or hitting a side. 0 lands dead; 0.95 keeps bouncing."},
    {"name": "particle_slide", "label": "Slide",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 4.0, "default": 1.0,
     "help": "How strongly resting particles run downhill to shorter bars. 0 keeps them where they land."},
    {"name": "particle_scatter", "label": "Scatter",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 2.0, "default": 0.4,
     "help": "Random sideways speed added when a bar throws a particle, as a share of the bar's speed. 0 throws straight up."},
    {"name": "particle_respawn_seconds", "label": "Respawn (s)",
     "shown_when": _WHEN_PARTICLES,
     "type": "number", "min": 0.0, "max": 30.0, "default": 3.0,
     "help": "A particle that has lain still this long drops in again from the top, over a bar that is up. Nothing drops while every bar is down. 0 turns it off, so particles gather where the music is quiet."},
)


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
        respawn_seconds: float = 0.0,
        width: int = 64,
        height: int = 64,
        seed: int | None = None,
    ) -> None:
        self.count, self.width, self.height = count, width, height
        self.gravity = gravity * height
        self.kick, self.bounce = kick, bounce
        self.slide = slide * self.gravity / SLOPE_LIMIT
        self.scatter = scatter
        self.respawn_seconds = respawn_seconds
        self._next_drop = 0.0  # seconds until another one may drop
        self._rng = np.random.default_rng(seed)
        self.last_time: float | None = None

        # Everyone starts at rest near the top and falls in.
        self.x = self._rng.uniform(0.0, width, count)
        np.minimum(self.x, width - 0.001, out=self.x)
        self.y = self._rng.uniform(height * 0.6, height - 1.0, count)
        self.vx = np.zeros(count)
        self.vy = np.zeros(count)
        self.idle = np.zeros(count)  # seconds since it last left the ground
        # Each particle's own leaning, so an even heap falls to both sides.
        self._lean_right = self._rng.uniform(0.5, 1.5, count)
        self._lean_left = 2.0 - self._lean_right

        # Per column: bar tops (continuous, then whole pixels as drawn), the last
        # tops, upward speed, heap height, and the drop to each neighbor.
        self._tops = np.zeros(width)
        self._last_tops = np.zeros(width)
        self._rise = np.zeros(width)
        self._ground = np.zeros(width)
        self._heap = np.zeros(width)
        self._drop_right = np.zeros(width)
        self._drop_left = np.zeros(width)
        self._share = np.zeros(width)
        # Per particle scratch.
        self.column = self.x.astype(np.int64)
        self._target = np.zeros(count, np.int64)
        self._order = np.zeros(count, np.int64)
        self._sorted_column = np.zeros(count, np.int64)
        self._slot = np.arange(count, dtype=np.int64)
        self._first = np.zeros(count, np.int64)
        self._rank_sorted = np.zeros(count)
        self._rank = np.zeros(count)
        self._floor = np.zeros(count)
        self._lift = np.zeros(count)
        self._a = np.zeros(count)
        self._b = np.zeros(count)
        self._drag = np.zeros(count)
        self._flag = np.zeros(count, np.bool_)
        self._touch = np.zeros(count, np.bool_)

    def step(self, bars: np.ndarray, now: float) -> None:
        """Advance to monotonic time ``now`` over ``bars`` (1.0 is the full panel)."""
        gap = None if self.last_time is None else now - self.last_time
        self.last_time = now
        fresh = gap is not None and 0.0 < gap <= STALE_SECONDS
        self._read_bars(bars, gap if fresh else None)
        if gap is None or gap <= 0.0:
            return
        dt = min(gap, MAX_STEP_SECONDS)
        self._move(dt)
        self._rank_columns()
        self._land()
        self._slide(dt)
        if self.respawn_seconds > 0.0:
            self._respawn(dt)

    def _read_bars(self, bars: np.ndarray, gap: float | None) -> None:
        tops, rise = self._tops, self._rise
        np.fmax(bars, 0.0, out=tops)  # fmax also turns NaN into 0
        np.minimum(tops, 1.0, out=tops)
        np.multiply(tops, self.height, out=tops)
        if gap is None:
            rise.fill(0.0)
        else:
            np.subtract(tops, self._last_tops, out=rise)
            np.divide(rise, gap, out=rise)
            np.maximum(rise, 0.0, out=rise)
        np.copyto(self._last_tops, tops)
        # The first free pixel above the bar as drawn; the top row on a full bar.
        np.floor(tops, out=self._ground)
        np.minimum(self._ground, self.height - 1.0, out=self._ground)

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
        np.add(y, CLIMB, out=b)
        np.greater(self._floor, b, out=flag)
        np.not_equal(self._target, column, out=self._touch)
        np.logical_and(flag, self._touch, out=flag)
        np.less(a, 0.0, out=self._touch)
        np.logical_or(flag, self._touch, out=flag)
        np.greater_equal(a, self.width, out=self._touch)
        np.logical_or(flag, self._touch, out=flag)
        np.multiply(vx, -self.bounce, out=b)
        np.copyto(vx, b, where=flag)
        np.copyto(a, x, where=flag)
        np.copyto(x, a)
        np.copyto(column, x, casting="unsafe")

    def _rank_columns(self) -> None:
        """Order each column's particles by height: rank 0 rests on the bar itself."""
        order, columns, first = self._order, self._sorted_column, self._first
        # One sortable integer: column, then height in 1/256 pixel, then the slot.
        np.multiply(self.y, 256.0, out=self._a)
        np.maximum(self._a, 0.0, out=self._a)
        np.minimum(self._a, 65535.0, out=self._a)
        np.copyto(order, self._a, casting="unsafe")
        np.multiply(self.column, 65536, out=columns)
        np.add(order, columns, out=order)
        np.multiply(order, PARTICLE_COUNT_MAX, out=order)
        np.add(order, self._slot, out=order)
        order.sort()
        np.floor_divide(order, 65536 * PARTICLE_COUNT_MAX, out=columns)
        np.remainder(order, PARTICLE_COUNT_MAX, out=order)
        # Rank is the distance from the first of the same column.
        np.copyto(first, self._slot)
        np.equal(columns[1:], columns[:-1], out=self._flag[1:])
        self._flag[0] = False
        np.copyto(first, 0, where=self._flag)
        np.maximum.accumulate(first, out=first)
        ranks = self._rank_sorted
        np.subtract(self._slot, first, out=first)
        # As floats first: an indexed write that converts would copy both arrays.
        np.copyto(ranks, first)
        self._rank[order] = ranks
        # The last write per column wins: its highest rank plus one.
        self._heap.fill(0.0)
        np.add(ranks, 1, out=ranks)
        self._heap[columns] = ranks

    def _land(self) -> None:
        """Hold particles above the ground, and bounce or throw the ones that hit it."""
        y, vx, vy = self.y, self.vx, self.vy
        a, b, floor, lift, touch = self._a, self._b, self._floor, self._lift, self._touch
        ceiling = self.height - 1.0
        np.take(self._ground, self.column, out=floor, mode="clip")
        np.add(floor, self._rank, out=floor)
        np.minimum(floor, ceiling, out=floor)
        np.less_equal(y, floor, out=touch)
        np.maximum(y, floor, out=y)

        # Leaving speed: the bar's share plus what the fall gives back.
        np.take(self._rise, self.column, out=lift, mode="clip")
        np.multiply(lift, self.kick, out=a)
        np.minimum(vy, 0.0, out=b)
        np.multiply(b, self.bounce, out=b)
        np.subtract(a, b, out=a)
        np.maximum(a, vy, out=a)
        # Scatter only what the bar really throws, not what it already carries.
        np.subtract(a, vy, out=b)
        np.minimum(b, lift, out=b)
        np.copyto(vy, a, where=touch)
        self._rng.random(out=a)
        np.subtract(a, 0.5, out=a)
        np.multiply(a, b, out=a)
        np.multiply(a, 2.0 * self.scatter, out=a)
        np.add(vx, a, out=vx, where=touch)

        np.greater(y, ceiling, out=self._flag)
        np.minimum(y, ceiling, out=y)
        np.multiply(vy, -self.bounce, out=b)
        np.copyto(vy, b, where=self._flag)

    def _slide(self, dt: float) -> None:
        """Push the resting ones downhill, and slow everyone's sideways speed."""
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
        a, b, vx, touch = self._a, self._b, self.vx, self._touch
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

    def _respawn(self, dt: float) -> None:
        """Drop the longest-lying particle in again, one at a time as a thin rain."""
        idle = self.idle
        np.add(idle, dt, out=idle)
        np.logical_not(self._touch, out=self._flag)
        np.copyto(idle, 0.0, where=self._flag)
        self._next_drop -= dt
        if self._next_drop > 0.0 or self._ground.max() < 1.0:
            return
        oldest = int(idle.argmax())
        if idle[oldest] < self.respawn_seconds:
            return
        self._next_drop = self.respawn_seconds / self.count
        # Over a column picked in proportion to its bar's height.
        np.cumsum(self._ground, out=self._share)
        pick = self._rng.random() * self._share[-1]
        column = min(int(self._share.searchsorted(pick, side="right")), self.width - 1)
        self.column[oldest] = column
        self.x[oldest] = column + 0.5
        self.y[oldest] = self.height - 1.0
        self.vx[oldest] = self.vy[oldest] = idle[oldest] = 0.0

    def draw(self, canvas: Any, theme: Any, color_mode: str) -> None:
        width, height = self.width, self.height
        set_pixel = canvas.SetPixel
        for x, y in zip(self.column.tolist(), self.y.tolist()):
            row = int(y)
            across = x / width
            color = theme.get_peak_color(
                color_mode, theme.get_color(row / height, across), across
            )
            set_pixel(x, height - 1 - row, *color)

    def adopt(self, previous: "ParticleField") -> None:
        """Keep the particles both fields have; extra new ones fall in from the top."""
        if (previous.width, previous.height) != (self.width, self.height):
            return
        shared = min(self.count, previous.count)
        for name in ("x", "y", "vx", "vy", "idle"):
            getattr(self, name)[:shared] = getattr(previous, name)[:shared]
        np.copyto(self._last_tops, previous._last_tops)
        np.copyto(self.column, self.x, casting="unsafe")
        self.last_time = previous.last_time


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
        respawn_seconds=settings["particle_respawn_seconds"],
        width=width,
        height=height,
    )


__all__ = [
    "PARTICLE_COLORS",
    "PARTICLE_COUNT_MAX",
    "PARTICLE_FIELDS",
    "ParticleField",
    "particle_field",
]
