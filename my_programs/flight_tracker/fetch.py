"""The one way this program reaches the internet: a bounded JSON GET.

Requests carry a generic User-Agent and nothing that identifies the user. Every
failure becomes :class:`FetchError` (``NotFound`` for a 404), so callers handle one
exception type. ``urlopen`` is looked up per call, which lets the tests forbid it.
"""

from __future__ import annotations

import http.client
import json
from typing import Any, Callable
import urllib.error
import urllib.request

USER_AGENT = "rgb-matrix-flight-tracker"
TIMEOUT_SECONDS = 8.0
MAX_BYTES = 1024 * 1024


class FetchError(Exception):
    """A request failed or its answer is unusable; the message is safe to show."""


class NotFound(FetchError):
    pass


def get_json(
    url: str,
    *,
    timeout: float = TIMEOUT_SECONDS,
    max_bytes: int = MAX_BYTES,
    opener: Callable[..., Any] | None = None,
) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    open_url = opener or urllib.request.urlopen
    try:
        # ``timeout`` bounds each socket operation, not the whole request.
        with open_url(request, timeout=timeout) as response:
            body = response.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise NotFound("not found") from None
        raise FetchError(f"HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise FetchError(f"unreachable ({exc.reason})") from None
    except TimeoutError:
        raise FetchError("timed out") from None
    except (OSError, http.client.HTTPException) as exc:
        raise FetchError(f"connection failed ({type(exc).__name__})") from None
    if len(body) > max_bytes:
        raise FetchError("answer too large")
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise FetchError("answer is not JSON") from None
