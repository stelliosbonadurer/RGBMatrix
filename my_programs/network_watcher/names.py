"""Device names: reverse DNS, then reverse mDNS (network-watcher D-005).

Home routers often don't answer reverse lookups for DHCP clients, but Apple
devices, most Linux machines, printers, and many smart-home devices answer a
reverse mDNS query. The query goes to 224.0.0.251:5353 from an ephemeral port
with the unicast-response bit set, so responders reply straight to us (RFC 6762
§5.4, §6.7) and no multicast membership or privilege is needed.
"""

from __future__ import annotations

import ipaddress
import select
import socket
import struct
import threading
import time
from typing import Callable, Iterable

MDNS_ADDRESS = ("224.0.0.251", 5353)
MDNS_WAIT_SECONDS = 1.5
DNS_WAIT_SECONDS = 1.5
TYPE_PTR = 12
CLASS_IN = 1
UNICAST_RESPONSE = 0x8000
MAX_NAME_LENGTH = 63
# libc name resolution has no cancellable timeout. Across every scan, permit at
# most this many outstanding calls; daemon threads cannot hold process shutdown.
DNS_WORKERS = 16
_DNS_SLOTS = threading.BoundedSemaphore(DNS_WORKERS)


def reverse_name(ip: str) -> str:
    return ipaddress.ip_address(ip).reverse_pointer


def encode_name(name: str) -> bytes:
    out = bytearray()
    for label in name.rstrip(".").split("."):
        raw = label.encode("utf-8")
        if not 0 < len(raw) < 64:
            raise ValueError(f"bad DNS label in {name!r}")
        out += bytes([len(raw)]) + raw
    return bytes(out + b"\x00")


def build_query(ip: str, query_id: int = 0) -> bytes:
    """One PTR question for ``ip``'s reverse name, asking for a unicast reply."""

    header = struct.pack("!HHHHHH", query_id & 0xFFFF, 0, 1, 0, 0, 0)
    return header + encode_name(reverse_name(ip)) + struct.pack("!HH", TYPE_PTR, CLASS_IN | UNICAST_RESPONSE)


def _read_name(packet: bytes, offset: int, depth: int = 0) -> tuple[str, int]:
    """A possibly compressed name at ``offset``; returns it and the offset after it."""

    if depth > 10:
        raise ValueError("DNS name compression loop")
    labels: list[str] = []
    while True:
        if offset >= len(packet):
            raise ValueError("truncated DNS name")
        length = packet[offset]
        if length == 0:
            return ".".join(labels), offset + 1
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(packet):
                raise ValueError("truncated DNS pointer")
            pointer = ((length & 0x3F) << 8) | packet[offset + 1]
            rest, _ = _read_name(packet, pointer, depth + 1)
            return ".".join([*labels, rest] if rest else labels), offset + 2
        offset += 1
        labels.append(packet[offset:offset + length].decode("utf-8", "replace"))
        offset += length


def parse_ptr_answers(packet: bytes) -> dict[str, str]:
    """``{reverse name: target}`` for every PTR record among a reply's records."""

    if len(packet) < 12:
        return {}
    _id, flags, questions, answers, authority, additional = struct.unpack("!HHHHHH", packet[:12])
    if not flags & 0x8000:  # a query, not a response
        return {}
    found: dict[str, str] = {}
    try:
        offset = 12
        for _ in range(questions):
            _, offset = _read_name(packet, offset)
            offset += 4
        for _ in range(answers + authority + additional):
            owner, offset = _read_name(packet, offset)
            if offset + 10 > len(packet):
                break
            record_type, _cls, _ttl, length = struct.unpack("!HHIH", packet[offset:offset + 10])
            offset += 10
            if record_type == TYPE_PTR:
                target, _ = _read_name(packet, offset)
                found[owner.lower().rstrip(".")] = target.rstrip(".")
            offset += length
    except ValueError:
        pass
    return found


def short_name(name: str | None) -> str | None:
    """``Stellios-iPhone.local`` -> ``Stellios-iPhone``; ``host.lan`` -> ``host``."""

    if not name:
        return None
    # Any device on the network chooses its own name, and it reaches the log.
    printable = "".join(c for c in name if c.isprintable())
    first = printable.strip().rstrip(".").split(".")[0].strip()
    return first[:MAX_NAME_LENGTH] or None


def mdns_names(ips: Iterable[str], wait_seconds: float = MDNS_WAIT_SECONDS) -> dict[str, str]:
    """Ask every address's reverse name at once; ``{ip: name}`` for those that answer."""

    wanted = {reverse_name(ip): ip for ip in ips}
    if not wanted:
        return {}
    names: dict[str, str] = {}
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return {}
    with sock:
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            for index, reverse in enumerate(wanted):
                sock.sendto(build_query(wanted[reverse], index), MDNS_ADDRESS)
        except OSError:
            return {}
        deadline = time.monotonic() + wait_seconds
        while len(names) < len(wanted):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            ready, _, _ = select.select([sock], [], [], remaining)
            if not ready:
                break
            try:
                packet = sock.recv(9000)
            except OSError:
                break
            for owner, target in parse_ptr_answers(packet).items():
                ip = wanted.get(owner)
                name = short_name(target)
                if ip and name:
                    names[ip] = name
    return names


def _reverse_dns(ip: str) -> str | None:
    try:
        return short_name(socket.gethostbyaddr(ip)[0])
    except (OSError, UnicodeError):
        return None


def dns_names(
    ips: Iterable[str],
    wait_seconds: float = DNS_WAIT_SECONDS,
    lookup: Callable[[str], str | None] = _reverse_dns,
) -> dict[str, str]:
    """Bounded reverse DNS, even when the OS resolver never returns."""

    ips = list(ips)
    if not ips:
        return {}
    deadline = time.monotonic() + max(0.0, wait_seconds)
    pending = iter(ips)
    condition = threading.Condition()
    names: dict[str, str] = {}
    active = 0

    def worker() -> None:
        nonlocal active
        try:
            while time.monotonic() < deadline:
                with condition:
                    ip = next(pending, None)
                if ip is None:
                    break
                try:
                    name = lookup(ip)
                except Exception:
                    name = None
                with condition:
                    if name and name != ip and time.monotonic() < deadline:
                        names[ip] = name
        finally:
            _DNS_SLOTS.release()
            with condition:
                active -= 1
                condition.notify_all()

    with condition:
        for _ in range(min(DNS_WORKERS, len(ips))):
            if not _DNS_SLOTS.acquire(blocking=False):
                break
            active += 1
            threading.Thread(target=worker, name="nw-dns", daemon=True).start()
        while active and (remaining := deadline - time.monotonic()) > 0:
            condition.wait(remaining)
        return dict(names)
