"""Finds the song that is playing and its cover, for album-art layers and album themes.

``SongFinder`` works only while the Song recognition switch allows it (``allow``) and a
visible layer keeps calling ``want()``, in one thread of its own. The thread keeps
references to the last 12 s of captured blocks (``AudioProcessor.keep_recent``, no
second capture and no copy in the audio callback), decides when to look a song up
(``LookupSchedule``), and asks the helper process (``core/song_helper.py``). ShazamIO,
the network, and image decoding stay in that process, so none of them can hold this
one's GIL. See ADR-0011.

The thread's own work here is a level reading four times a second and, per lookup, one
join and conversion of those blocks. The render thread only reads ``cover``,
``colors``, and ``state``, which are replaced whole.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass, replace
import json
import math
import os
from pathlib import Path
import select
import subprocess
import threading
import time
from typing import Any, Callable

import numpy as np

from core.album_palette import ThemeColors, album_themes

HELPER_PYTHON = "/opt/rgb-matrix-album-art/bin/python"
HELPER_PYTHON_ENVIRONMENT = "RGBMATRIX_ALBUM_ART_PYTHON"
# Read now: once the matrix library drops to its own account, the checkout is closed.
_HELPER_SOURCE = Path(__file__).with_name("song_helper.py").read_text(encoding="utf-8")

COVER_SIZE = 64
SAMPLE_SECONDS = 12.0  # what Shazam's own clients send
TICK_SECONDS = 0.25
UNWANTED_SECONDS = 5.0  # no visible layer for this long: stop listening
REPLY_TIMEOUT = 40.0  # the helper gives up at 20 s, plus its slow first import

# States a layer can show. NOT_ALLOWED: wanted, but the switch is off.
OFF, LISTENING, FOUND, UNAVAILABLE = "off", "listening", "found", "unavailable"
NOT_ALLOWED = "not_allowed"


@dataclass(frozen=True, slots=True)
class Cover:
    """One found song. ``rgb`` is 64x64 RGB bytes, or None when it has no cover.

    ``album_at`` is when its album was first found, on the finder's clock.
    """

    key: str
    title: str
    artist: str
    rgb: bytes | None
    album_at: float = -math.inf


class LookupSchedule:
    """When to look up, from the sound's level alone. Times are in seconds.

    Shazam refuses frequent requests (after about 15 in two minutes on 2026-12-30), and
    then refuses or misses some spaced ones too. So the common case is one lookup per
    song start and one a minute after that, and one odd answer changes nothing.
    """

    FLOOR_DB = -70.0  # below this is silence whatever came before
    QUIET_BELOW_LOUD_DB = 25.0
    LOUD_FALL_DB = 0.5  # how fast the loud reference falls, per second
    GAP_SECONDS = 0.5  # quiet this long, then sound: maybe another song
    LONG_GAP_SECONDS = 2.0
    FIRST_SECONDS = 6.0  # of a new song before its first lookup
    LONGEST_WAIT_SECONDS = 15.0  # gaps can't put a due lookup off longer
    GAP_SPACING_SECONDS = 20.0  # between lookups that gaps ask for
    RECHECK_SECONDS = 60.0  # a found song, for changes without a gap
    MISS_SECONDS = (8.0, 20.0, 60.0, 120.0, 300.0)  # the last one repeats
    # After a miss, a level this far over the usual one is new sound: music starting
    # over a microphone's room noise leaves no gap.
    JUMP_DB = 10.0
    USUAL_SECONDS = 10.0
    QUIETEST_DB = -100.0
    REFUSED_SECONDS = (15.0, 30.0, 60.0, 120.0, 300.0)
    MISSES_TO_CLEAR = 3
    SILENCE_TO_CLEAR_SECONDS = 10.0

    def __init__(self) -> None:
        self._loud = -math.inf
        self._usual = self.QUIETEST_DB
        self._last: float | None = None
        self._quiet_since: float | None = 0.0
        self._sound_since = 0.0
        self._due: float | None = None
        self._last_lookup = -math.inf
        self._not_before = -math.inf
        self._misses = 0
        self._refusals = 0

    def level(self, now: float, level_db: float) -> bool:
        """Take one level reading. True when a shown cover should go (silence)."""
        elapsed = 0.0 if self._last is None else now - self._last
        self._last = now
        usual = self._usual
        self._usual += (max(level_db, self.QUIETEST_DB) - usual) * (
            1.0 - math.exp(-elapsed / self.USUAL_SECONDS))
        self._loud = max(level_db, self._loud - elapsed * self.LOUD_FALL_DB)
        if level_db < max(self.FLOOR_DB, self._loud - self.QUIET_BELOW_LOUD_DB):
            if self._quiet_since is None:
                self._quiet_since = now
            if now - self._quiet_since < self.SILENCE_TO_CLEAR_SECONDS:
                return False
            self._due, self._misses = None, 0
            return True
        if self._quiet_since is not None:
            gap = now - self._quiet_since
            self._usual = level_db
            self._quiet_since = None
            if self._due is None:
                self._sound_since = now
                self._due = now + self.FIRST_SECONDS
            # Speech is all short gaps; after a few misses only a long one counts.
            elif gap >= (self.GAP_SECONDS if self._misses < 3 else self.LONG_GAP_SECONDS):
                self._start_over(now)
        elif self._misses and level_db > usual + self.JUMP_DB and self._due is not None:
            self._usual = level_db
            self._start_over(now)
        return False

    def _start_over(self, now: float) -> None:
        """This may be another song: look it up soon, with sound from here on."""
        self._sound_since = now
        self._due = min(self._due, max(  # type: ignore[type-var]
            now + self.FIRST_SECONDS, self._last_lookup + self.GAP_SPACING_SECONDS))

    def sample_seconds(self, now: float) -> float | None:
        """Seconds of sound to look up now, or None. Never reaches into the last song."""
        if self._due is None or now < max(self._due, self._not_before):
            return None
        if self._quiet_since is not None:
            return None
        heard = now - self._sound_since
        if heard < self.FIRST_SECONDS and now < self._due + self.LONGEST_WAIT_SECONDS:
            return None
        return min(SAMPLE_SECONDS, max(heard, self.FIRST_SECONDS))

    def answered(self, now: float, status: str) -> bool:
        """Take a lookup's answer. True when a shown cover should go."""
        self._last_lookup = now
        if status == "match":
            self._misses = self._refusals = 0
            self._due = now + self.RECHECK_SECONDS
            return False
        if status == "none":
            self._refusals = 0
            wait = self.MISS_SECONDS[min(self._misses, len(self.MISS_SECONDS) - 1)]
            self._misses += 1
            self._due = now + wait
            return self._misses >= self.MISSES_TO_CLEAR
        wait = self.REFUSED_SECONDS[min(self._refusals, len(self.REFUSED_SECONDS) - 1)]
        self._refusals += 1
        self._due = self._not_before = now + wait
        return False


def level_db(samples: np.ndarray) -> float:
    if not samples.size:
        return -math.inf
    power = float(np.dot(samples, samples)) / samples.size
    return 10.0 * math.log10(power) if power > 0.0 else -math.inf


def helper_python() -> str:
    return os.environ.get(HELPER_PYTHON_ENVIRONMENT) or HELPER_PYTHON


class SongHelper:
    """The helper process: started on the first request, restarted after a failure."""

    def __init__(self, python: str | None = None, source: str = _HELPER_SOURCE) -> None:
        self._python = helper_python() if python is None else python
        self._source = source
        self._process: subprocess.Popen[bytes] | None = None

    def installed(self) -> bool:
        return os.access(self._python, os.X_OK)

    def ask(self, pcm: bytes, rate: int) -> dict[str, Any]:
        try:
            process = self._process
            if process is None or process.poll() is not None:
                self.close()
                process = self._process = subprocess.Popen(
                    [self._python, "-I", "-c", self._source],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    cwd="/", env={"PATH": "/usr/bin:/bin"},  # none of this run's secrets
                )
            header = json.dumps({"rate": rate, "bytes": len(pcm)}).encode("ascii")
            process.stdin.write(header + b"\n" + pcm)  # type: ignore[union-attr]
            process.stdin.flush()  # type: ignore[union-attr]
            if not select.select([process.stdout], [], [], REPLY_TIMEOUT)[0]:
                raise TimeoutError("no reply")
            reply = json.loads(process.stdout.readline())  # type: ignore[union-attr]
            if not isinstance(reply, dict) or not isinstance(reply.get("status"), str):
                raise ValueError("bad reply")
            return reply
        except (OSError, ValueError) as exc:  # includes TimeoutError and bad JSON
            self.close()
            return {"status": "error", "message": f"helper: {type(exc).__name__}"}

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        process.kill()
        for pipe in (process.stdin, process.stdout):
            try:
                pipe.close()  # type: ignore[union-attr]
            except OSError:
                pass  # unsent bytes to a dead process
        process.wait()


def _cover(reply: dict[str, Any]) -> Cover | None:
    art = reply.get("art")
    rgb = None
    if art is not None:
        try:
            rgb = base64.b64decode(art, validate=True)
        except (TypeError, ValueError, binascii.Error):
            return None
        if len(rgb) != COVER_SIZE * COVER_SIZE * 3:
            return None
    return Cover(str(reply.get("key")), str(reply.get("title")), str(reply.get("artist")), rgb)


class SongFinder:
    """One per AudioProcessor. Works only while allowed and ``want()`` keeps being called."""

    def __init__(
        self,
        audio: Any,
        *,
        helper: Any = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.cover: Cover | None = None
        # The last album found, and when, for its covers' ``album_at``. An album is told by
        # its picture: songs from one share it, whatever their keys. It outlives a miss or
        # silence, so the same album coming back isn't new.
        self._album: bytes | None = None
        self._album_at = -math.inf
        # The album themes' colors by theme name. They outlive the cover: silence or
        # a miss leaves the bars as they were.
        self.colors: dict[str, ThemeColors] | None = None
        self.state = OFF
        self._allowed = False
        # Why the last lookup got no answer ("limited", "error"), or None.
        self._trouble: str | None = None
        self._crashed = False
        self._audio = audio
        self._helper = SongHelper() if helper is None else helper
        self._clock = clock
        self._wanted_at = -math.inf
        self._schedule = LookupSchedule()
        self._thread: threading.Thread | None = None
        self._told: str | None = None

    def allow(self, allowed: bool) -> None:
        """The Song recognition switch. A lookup under way finishes and is dropped."""
        self._allowed = allowed

    def status(self) -> str:
        """For the page: a state, or the reason there is no song. Any thread."""
        state = self.state
        if not self._allowed or state == OFF:
            return OFF
        if state == NOT_ALLOWED:  # just turned on: the next frame or pass starts it
            wanted = self._clock() - self._wanted_at <= UNWANTED_SECONDS
            return LISTENING if wanted else OFF
        if self._crashed:
            return "stopped"
        if state == LISTENING and self._trouble is not None:
            return self._trouble
        return state

    def want(self) -> float:
        """A visible layer shows the song: called every frame by the render thread.

        Returns the time, on the clock ``Cover.album_at`` uses.
        """
        now = self._wanted_at = self._clock()
        if self._thread is None:
            if not self._allowed:
                self.state = NOT_ALLOWED
                return now
            self._thread = threading.Thread(target=self._run, name="song-finder", daemon=True)
            self._thread.start()
        return now

    def _run(self) -> None:
        while True:
            try:
                self.step()
            except Exception as exc:  # never takes the display down
                self._crashed = True
                self._rest(UNAVAILABLE)
                self._tell(f"Album art stopped: {type(exc).__name__}: {exc}")
                return
            time.sleep(TICK_SECONDS)

    def step(self) -> None:
        """One pass of the thread."""
        now = self._clock()
        if now - self._wanted_at > UNWANTED_SECONDS:
            if self.state != OFF:
                self._rest(OFF)
            return
        if not self._allowed:
            if self.state != NOT_ALLOWED:
                self._rest(NOT_ALLOWED)
            return
        if not self._helper.installed():
            if self.state != UNAVAILABLE:
                self._rest(UNAVAILABLE)
                self._tell("Album art needs ShazamIO: run deploy/album-art/install.sh")
            return
        if self.state in (OFF, UNAVAILABLE, NOT_ALLOWED):
            self._schedule = LookupSchedule()
            self._audio.keep_recent(SAMPLE_SECONDS)
            self.state = LISTENING
        schedule = self._schedule
        if schedule.level(now, level_db(self._audio.recent(TICK_SECONDS))):
            self._show(None)
        seconds = schedule.sample_seconds(now)
        if seconds is None:
            return
        samples = np.clip(self._audio.recent(seconds), -1.0, 1.0)
        pcm = (samples * 32767.0).astype("<i2").tobytes()
        reply = self._helper.ask(pcm, int(self._audio.sample_rate))
        if not self._allowed:  # turned off meanwhile
            return
        status = reply["status"]
        if status == "match":
            cover = _cover(reply)
            if cover is None:
                status, reply = "error", {"message": "bad cover"}
            else:
                self._show(cover)
        if schedule.answered(self._clock(), status):
            self._show(None)
        if status in ("match", "none"):
            self._told = self._trouble = None
        else:
            self._trouble = "limited" if status == "limited" else "error"
            self._tell(f"Album art lookup failed, trying again later: {reply.get('message')}")

    def _show(self, cover: Cover | None) -> None:
        shown = self.cover
        if cover is None or shown is None or cover.key != shown.key:
            if cover is not None and cover.rgb is not None:
                self.colors = album_themes(cover.rgb)
                if cover.rgb != self._album:
                    self._album, self._album_at = cover.rgb, self._clock()
                cover = replace(cover, album_at=self._album_at)
            self.cover = cover
        self.state = LISTENING if cover is None else FOUND

    def _rest(self, state: str) -> None:
        self.cover = self._album = None
        self._trouble = None
        self.state = state
        self._audio.keep_recent(0.0)
        self._helper.close()

    def _tell(self, message: str) -> None:
        # Once per problem, and never a song's name: the log isn't a listening history.
        if message != self._told:
            self._told = message
            print(message, flush=True)


def finder_for(audio: Any) -> SongFinder:
    """The one finder of this capture, shared by its layers and kept across updates."""
    finder = audio.song_finder
    if finder is None:
        finder = audio.song_finder = SongFinder(audio)
    return finder


__all__ = [
    "COVER_SIZE", "Cover", "FOUND", "LISTENING", "LookupSchedule", "NOT_ALLOWED", "OFF",
    "SongFinder", "SongHelper", "UNAVAILABLE", "finder_for", "level_db",
]
