"""Which ``Host`` names the controller answers to (quick-items D-026, D-027).

A DNS-rebinding page reaches the Pi under the attacker's own DNS name, and the
browser sends that name as ``Host``. Answering only the Pi's own names, plus any IP
literal (a page loaded from an IP address can't rebind), refuses such a page every
route, reads included, while a phone using the Pi's address or name sees no change.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Iterable

MAX_ALLOWED_HOSTS = 16
MAX_HOST_NAME_LENGTH = 253
_NAME_PATTERN = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*")
_PORT_PATTERN = re.compile(r"[0-9]*")


def normalize_host_name(name: str) -> str:
    """Return a configured host name in compare form, or raise ``ValueError``.

    Letters, digits, ``-`` and ``.`` only, so ports, wildcards, paths and empty
    labels are refused rather than guessed at.
    """

    if not isinstance(name, str):
        raise ValueError("each allowed host must be a string")
    normalized = _strip_trailing_dot(name.casefold())
    if not normalized:
        raise ValueError("an allowed host can't be empty")
    if len(normalized) > MAX_HOST_NAME_LENGTH:
        raise ValueError(f"an allowed host is at most {MAX_HOST_NAME_LENGTH} characters")
    if not _NAME_PATTERN.fullmatch(normalized):
        raise ValueError(
            f"allowed host {name!r} may contain only letters, digits, '-' and '.'"
            " (no port or wildcard)"
        )
    return normalized


def allowed_host_names(hostname: str, extra: Iterable[str] = ()) -> frozenset[str]:
    """Names to answer besides IP literals and ``localhost``.

    ``hostname`` is the system's own (``socket.gethostname()``); it adds itself and
    its first label under ``.local``. An unusable system hostname adds nothing.
    """

    names = {normalize_host_name(name) for name in extra}
    try:
        own = normalize_host_name(hostname)
    except ValueError:
        return frozenset(names)
    names.add(own)
    names.add(own.split(".", 1)[0] + ".local")
    return frozenset(names)


def host_is_allowed(host_header: str, names: frozenset[str]) -> bool:
    """Whether one ``Host`` value names this controller. The port is ignored."""

    name = _host_without_port(host_header)
    if name is None or not name.isascii():
        return False
    if name.startswith("["):
        try:
            return ipaddress.ip_address(name[1:-1]).version == 6
        except ValueError:
            return False
    name = _strip_trailing_dot(name.casefold())
    if name == "localhost" or name in names:
        return True
    try:
        return ipaddress.ip_address(name).version == 4
    except ValueError:
        return False


def _host_without_port(host_header: str) -> str | None:
    """Split ``name[:port]`` or ``[v6][:port]``; ``None`` when it's malformed."""

    if host_header.startswith("["):
        end = host_header.find("]")
        if end < 0:
            return None
        rest = host_header[end + 1 :]
        if rest and not (rest.startswith(":") and _PORT_PATTERN.fullmatch(rest[1:])):
            return None
        return host_header[: end + 1]
    name, colon, port = host_header.partition(":")
    if colon and (":" in port or not _PORT_PATTERN.fullmatch(port)):
        return None
    return name


def _strip_trailing_dot(name: str) -> str:
    return name[:-1] if name.endswith(".") else name
