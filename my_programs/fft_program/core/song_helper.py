"""The song-finder helper: a separate process that names the music it is sent.

``core/song_finder.py`` starts it with the interpreter that has ShazamIO installed
(``deploy/album-art/install.sh``) and passes this file's text with ``-c``, because the
account it runs as can't read the checkout. So it imports nothing from this program.

One request on stdin is a JSON line ``{"rate": 48000, "bytes": N}`` and then N bytes of
mono 16-bit sound. One reply on stdout is a JSON line: ``{"status": "match", "key",
"title", "artist", "art"}`` (``art`` is a base64 64x64 RGB cover, or null),
``{"status": "none"}``, or ``{"status": "limited" | "error", "message"}``.

ShazamIO is an unofficial client. It turns the sound into a fingerprint here and sends
Shazam only that. The cover comes from the address in Shazam's answer.
"""

import asyncio
import base64
import io
import json
import os
import sys
import wave
from urllib.parse import urlsplit

COVER_SIZE = 64
COVER_HOST = ".mzstatic.com"  # Apple's artwork servers, the only ones it fetches from
COVER_BYTES_MAX = 4_000_000
COVER_PIXELS_MAX = 4_000_000
LOOKUP_TIMEOUT = 20.0


def wav_bytes(pcm, rate):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return buffer.getvalue()


def cover_url(track):
    """The track's cover address, or None unless it is an https Apple artwork one."""
    images = track.get("images")
    url = images.get("coverart") if isinstance(images, dict) else None
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return None
    return url if parts.scheme == "https" and host.endswith(COVER_HOST) else None


def cover_pixels(data):
    from PIL import Image

    with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
        if image.width * image.height > COVER_PIXELS_MAX:
            raise ValueError("cover is too large")
        side = min(image.width, image.height)
        left, top = (image.width - side) // 2, (image.height - side) // 2
        square = image.convert("RGB").crop((left, top, left + side, top + side))
        return square.resize((COVER_SIZE, COVER_SIZE), Image.LANCZOS).tobytes()


async def fetch(url):
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
        async with session.get(url, allow_redirects=False) as response:
            if response.status != 200:
                raise ValueError(f"cover answered {response.status}")
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data += chunk
                if len(data) > COVER_BYTES_MAX:
                    raise ValueError("cover is too large")
            return bytes(data)


def recognizer():
    """Sound in, Shazam's answer out, in one attempt: the library retries 20 times."""
    from aiohttp_retry import ExponentialRetry
    from shazamio import HTTPClient, Shazam
    from shazamio.exceptions import RateLimited

    async def recognize(wav):
        # Shazam leaves a client it was given open, so this closes it.
        async with HTTPClient(retry_options=ExponentialRetry(attempts=1)) as client:
            return await Shazam(http_client=client).recognize(wav)

    return recognize, RateLimited


async def look_up(pcm, rate, recognize, covers):
    answer = await recognize(wav_bytes(pcm, rate))
    track = answer.get("track") if isinstance(answer, dict) else None
    if not isinstance(track, dict) or not track.get("key"):
        return {"status": "none"}
    key = str(track["key"])
    if key not in covers:
        url, art = cover_url(track), None
        if url is not None:
            try:
                art = base64.b64encode(cover_pixels(await fetch(url))).decode("ascii")
            except Exception as exc:
                return {"status": "error", "message": f"cover: {type(exc).__name__}"}
        covers.clear()  # keep the last one, for the rechecks of one song
        covers[key] = art
    return {
        "status": "match", "key": key, "title": str(track.get("title", ""))[:200],
        "artist": str(track.get("subtitle", ""))[:200], "art": covers[key],
    }


def lower_priority():
    """Stay out of the panel's way: lowest priority, and off its refresh core."""
    try:
        os.nice(19)
        cores = os.sched_getaffinity(0)
        if len(cores) > 1:
            os.sched_setaffinity(0, cores - {3})
    except (AttributeError, OSError):
        pass


def serve(source, sink, recognize, limited):
    covers = {}
    while True:
        line = source.readline()
        if not line:
            return
        request = json.loads(line)
        pcm = source.read(request["bytes"])
        if len(pcm) != request["bytes"]:
            return
        try:
            reply = asyncio.run(asyncio.wait_for(
                look_up(pcm, request["rate"], recognize, covers), LOOKUP_TIMEOUT))
        except limited:
            reply = {"status": "limited", "message": "Shazam asked for fewer lookups"}
        except Exception as exc:
            # The type only: a message can hold the request's address.
            reply = {"status": "error", "message": type(exc).__name__}
        sink.write(json.dumps(reply).encode("ascii") + b"\n")
        sink.flush()


def main():
    lower_priority()
    sink = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # anything a library prints goes to the log, not into a reply
    recognize, limited = recognizer()
    serve(sys.stdin.buffer, sink, recognize, limited)


if __name__ == "__main__":
    main()
