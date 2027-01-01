"""Steering the color map: the small commands and the report (ADR-0016).

A command moves the colors of the running plan without a new structure, so nothing is
compiled and no revision changes. The listener thread checks it and turns it into a
function of the map's state; the render thread only applies that between frames. The
report is read from the state, which is a value, so no frame waits for it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, NamedTuple

from core.setting_checks import LayerSettingsError, exact_fields, number_setting
from core.shared_colors import (
    LOOK_NAMES, SharedColors, check_look, look_of, look_settings, point_report, preview,
)
from matrix_controller.runtime_transport import RuntimeControlError
from themes import color_map
from themes.color_map import MOVE_SECONDS_MAX, NUDGES, SHUFFLES, STILL, Look, Move, Shift, State, WAYS, WHICH


class BeatRate(NamedTuple):
    """The beat that is heard is really half, or twice, as fast. It holds for this song."""

    rate: float


Steer = Callable[[State, float], State] | BeatRate
BEAT_RATES = (0.5, 1.0, 2.0)

# Each command's fields beside ``do``.
COMMANDS: dict[str, frozenset[str]] = {
    "go": frozenset({"look", "seconds", "way"}),
    "nudge": frozenset({"point", "kind", "seconds", "way"}),
    "shuffle": frozenset({"look", "kind", "seconds", "way"}),
    "home": frozenset({"seconds", "way"}),
    "freeze": frozenset({"on"}),
    "beat": frozenset({"rate"}),
    "preview": frozenset({"look"}),
}


class Steering(NamedTuple):
    steer: Steer | None  # what the render thread does
    preview: Look | None = None  # what to show the parts' colors of, instead of moving


def _refuse(message: str, field: str | None = None) -> RuntimeControlError:
    return RuntimeControlError("invalid_value", message, path=f"command.{field}" if field else "command")


def _look(value: object) -> Look:
    if not isinstance(value, Mapping):
        raise _refuse("look must be an object", "look")
    settings = dict(value)
    try:
        exact_fields(settings, frozenset(LOOK_NAMES), "look")
        check_look(settings)
    except LayerSettingsError as exc:
        raise _refuse(str(exc), f"look.{exc.field}" if exc.field else "look") from exc
    return look_of(settings)


def parse_steering(command: object) -> Steering:
    """Check one command completely; what it returns can't fail."""

    if not isinstance(command, Mapping):
        raise _refuse("command must be an object")
    do = command.get("do")
    if not isinstance(do, str) or do not in COMMANDS:
        raise _refuse("do must be one of " + ", ".join(COMMANDS), "do")
    if set(command) != COMMANDS[do] | {"do"}:
        raise _refuse(f"{do} takes exactly these fields: " + ", ".join(["do", *sorted(COMMANDS[do])]))

    def choice(name: str, choices: tuple[str, ...]) -> Any:
        value = command.get(name)
        if name in COMMANDS[do] and (not isinstance(value, str) or value not in choices):
            raise _refuse(f"{name} must be one of " + ", ".join(choices), name)
        return value

    def number(name: str, maximum: float) -> float:
        try:
            return number_setting(command, name, 0.0, maximum) if name in COMMANDS[do] else 0.0
        except LayerSettingsError as exc:
            raise _refuse(str(exc), name) from exc

    which, kind, way = choice("point", WHICH), choice("kind", SHUFFLES if do == "shuffle" else NUDGES), choice("way", WAYS)
    seconds = number("seconds", MOVE_SECONDS_MAX)
    look = _look(command["look"]) if "look" in COMMANDS[do] else None
    if do == "preview":
        return Steering(None, look)
    if do == "freeze":
        frozen = command["on"]
        if not isinstance(frozen, bool):
            raise _refuse("on must be a boolean", "on")
        return Steering(lambda state, _now: state._replace(frozen=frozen))
    if do == "beat":
        rate = command["rate"]
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or rate not in BEAT_RATES:
            raise _refuse("rate must be one of 0.5, 1, 2", "rate")
        return Steering(BeatRate(float(rate)))
    if do == "go":
        return Steering(lambda state, now: color_map.go(state, now, look, seconds, way))  # type: ignore[arg-type]
    if do == "shuffle":  # by chance, from the look the page shows, which it may not have sent yet
        return Steering(lambda state, now: color_map.go(state, now, color_map.shuffled(look, kind), seconds, way))  # type: ignore[arg-type]
    if do == "nudge":
        return Steering(lambda state, now: color_map.nudged(state, now, which, kind, seconds, way))
    return Steering(lambda state, now: color_map.sent_home(state, now, seconds, way))


def apply_steering(colors: SharedColors | None, steer: Steer) -> None:
    """Move the points, or correct the beat. On the render thread, between frames."""

    if isinstance(steer, BeatRate):
        if colors is None or colors.motion.beats is None:
            raise _refuse("nothing follows the beat")
        colors.motion.beats.set_rate(steer.rate, colors.map.clock())
        return
    if colors is None or not colors.from_map:
        raise _refuse("the shared colors come from a theme, not from the color map")
    shown = colors.map
    now = shown.clock()
    shown.pause(False, now)
    shown.state = steer(shown.state, now)


def _move(move: Move, now: float, places: Callable[[Any], object]) -> dict[str, Any]:
    # Hues here may lie outside 0-360: from ``from`` to ``to`` is the way it goes.
    return {"from": places(move.start), "to": places(move.end), "way": move.way,
            "seconds": move.seconds, "elapsed": round(move.part(now) * move.seconds, 3)}


class SteeringReport:
    """What a page needs to draw the map. The listener thread's own."""

    def __init__(self) -> None:
        self._previewed: Look | None = None
        self._preview: dict[str, Any] = {}
        self._shifted: tuple[Look, Shift] | None = None
        self._shown: dict[str, Any] = {}

    def of(self, colors: SharedColors | None, look: Look | None = None) -> dict[str, Any]:
        """``look``: show the parts' colors of this one, not of where the map is going."""

        if colors is None:
            return {"source": None}
        state = colors.map.state
        now = colors.map.time()
        look = look or state.look
        if self._previewed != look:
            self._previewed, self._preview = look, preview(look)
        shift, change = colors.motion.steady, colors.motion.change  # without the beat's pulse
        beats = colors.motion.beats
        last = colors.motion.last_moment
        # On the way back from a big moment the colors are those between, not where it goes.
        there = color_map.here(state, now) if colors.motion.is_back(now) else state.look
        moved = colors.from_map and (shift != STILL or there is not state.look)
        if moved and self._shifted != (there, shift):
            self._shifted, self._shown = (there, shift), preview(there, shift)
        return {
            "source": "map" if colors.from_map else "theme",
            "look": look_settings(state.look),
            "home": look_settings(state.home),
            "picked": look_settings(state.picked),  # what someone chose last, without where the music went from it
            "bottom": _move(state.bottom, now, point_report),
            "top": _move(state.top, now, point_report),
            "turns": _move(state.turns, now, lambda turns: [round(turn, 2) for turn in turns]),
            "dim": _move(state.dim, now, list),
            "blend": _move(state.blend, now, list),
            "preview": self._preview,
            # The music's part: what it does to the colors, those as they show, and what is heard.
            "shift": {"hue": round(shift[0], 2), "strength": round(shift[1], 4)},
            "shown": self._shown if moved else None,
            "heard": change and {"loudness": round(change[0], 2), "tone": round(change[1], 3)},
            # Seconds since the last big moment; None before the first.
            "moment": None if last is None else round(max(0.0, colors.map.clock() - last), 1),
            "mood": colors.motion.last_mood,  # the one it went to, if it did
            # The beat as it is counted; None when nothing asks for it.
            "beat": None if beats is None else beats.report(colors.map.clock()),
            "frozen": state.frozen,
        }


__all__ = ["COMMANDS", "Steer", "Steering", "SteeringReport", "apply_steering", "parse_steering"]
