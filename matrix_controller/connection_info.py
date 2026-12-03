"""Pure formatting helpers shared by the boot display and hardware-free tests."""

from __future__ import annotations

from typing import Any


INFO_GLYPH_WIDTH = 4
INFO_FONT_ASCENT = 5
INFO_FONT_DESCENT = 1
INFO_FIRST_BASELINE = 8
INFO_LINE_SPACING = 8
CODE_GLYPH_WIDTH = 10
CODE_FONT_ASCENT = 16
CODE_FONT_DESCENT = 4
CODE_BASELINE = 56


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

    Each line prefers a split at the last hyphen before the column limit and
    falls back to a hard split. Centered rendering is the caller's responsibility.
    """

    max_chars = viewport_width // glyph_width
    lines: list[str] = []
    remaining = text
    while len(remaining) > max_chars:
        split_at = remaining.rfind("-", 0, max_chars + 1)
        if split_at > 0:
            lines.append(remaining[:split_at])
            remaining = remaining[split_at + 1:]
        else:
            lines.append(remaining[:max_chars])
            remaining = remaining[max_chars:]
    lines.append(remaining)
    return tuple(lines)


def connection_layout(
    details: tuple[tuple[str, str], ...],
    viewport_width: int,
) -> tuple[tuple[tuple[str, str, int, int], ...], tuple[str, int, int]]:
    """Return stationary info lines and the bottom pairing-code position.

    Info entries are ``(label, text, x, baseline)``. The code entry is
    ``(text, x, baseline)``. The constants match the fixed BDF fonts loaded by
    ``system_info``.
    """

    *info_items, code_item = details
    info_lines: list[tuple[str, str, int, int]] = []
    for label, value in info_items:
        for line in wrap_text(value, INFO_GLYPH_WIDTH, viewport_width):
            baseline = INFO_FIRST_BASELINE + len(info_lines) * INFO_LINE_SPACING
            text_width = len(line) * INFO_GLYPH_WIDTH
            x = max(0, (viewport_width - text_width) // 2)
            info_lines.append((label, line, x, baseline))

    _code_label, code = code_item
    code_width = len(code) * CODE_GLYPH_WIDTH
    code_x = max(0, (viewport_width - code_width) // 2)
    return tuple(info_lines), (code, code_x, CODE_BASELINE)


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
