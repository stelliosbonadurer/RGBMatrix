"""Pure formatting helpers shared by the boot display and hardware-free tests."""

from __future__ import annotations

from typing import Any


def connection_details(
    status: dict[str, Any],
    code: str,
    ap_passphrase: str | None = None,
    port: int = 8080,
) -> tuple[tuple[str, str], ...]:
    """Create user-facing display items from public network-helper status.

    Returns three items normally, or four when *ap_passphrase* is provided and
    the AP is active: SSID/ethernet, URL, [passphrase,] pairing code.
    """

    ap = status.get("ap") if isinstance(status.get("ap"), dict) else {}
    ethernet = not ap.get("active") and status.get("connection_type") == "ethernet"
    ssid = ap.get("ssid") if ap.get("active") else status.get("ssid")
    address = ap.get("address") if ap.get("active") else status.get("ipv4")
    items: list[tuple[str, str]] = [
        (
            "CONNECTION" if ethernet else "CONNECT WIFI",
            "ETHERNET" if ethernet else str(ssid or "WAITING..."),
        ),
        # Modern phone browsers accept a bare IPv4 address and port in the address
        # bar. Omitting the scheme keeps the limited-width matrix line shorter while
        # leaving the actual HTTP service and its URLs unchanged.
        ("OPEN URL", f"{address}:{port}" if address else "WAITING..."),
    ]
    if ap.get("active") and ap_passphrase:
        items.append(("WIFI PASSWORD", ap_passphrase))
    items.append(("PAIR CODE", code))
    return tuple(items)


def wrap_text(text: str, glyph_width: int, viewport_width: int) -> tuple[str, ...]:
    """Split *text* into lines that fit *viewport_width* pixels.

    Returns a one-tuple when the text fits, or a two-tuple split at the last
    hyphen before the column limit.  Falls back to a hard split when no hyphen
    is found.  Centered rendering is the caller's responsibility.
    """

    max_chars = viewport_width // glyph_width
    if len(text) <= max_chars:
        return (text,)
    split_at = text.rfind("-", 0, max_chars + 1)
    if split_at > 0:
        return (text[:split_at], text[split_at + 1:])
    return (text[:max_chars], text[max_chars:])


def text_positions(
    text: str,
    *,
    glyph_width: int,
    viewport_width: int,
    elapsed: float,
    pixels_per_second: float = 14.0,
    gap: int = 8,
) -> tuple[int, ...]:
    """Return centered or continuously scrolling x positions for one text line.

    Fixed-width BDF fonts make text width predictable without a live matrix canvas.
    Long values are drawn twice with a gap, producing a continuous marquee while
    short values remain centered and completely still.
    """

    text_width = len(text) * glyph_width
    if text_width <= viewport_width:
        return ((viewport_width - text_width) // 2,)
    span = text_width + gap
    offset = int(max(0.0, elapsed) * pixels_per_second) % span
    return (-offset, span - offset)
