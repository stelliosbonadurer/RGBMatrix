"""What a device says about itself, and what kind of device that makes it (D-008).

Phones hide their hardware address, so the MAC says little. Instead each device is
asked three things at once: its name (names.py), the mDNS services it advertises
(with the model and friendly name in their records), and whether TCP port 62078
answers. That port is Apple's device-sync service, which only iPhones and iPads
run, so it marks one even when it has a private MAC and no name. Nothing is sent
on the connection; it is opened and closed.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import select
import socket
import struct
import time
from typing import Iterable

from .names import (
    CLASS_IN,
    MDNS_ADDRESS,
    TYPE_PTR,
    UNICAST_RESPONSE,
    _read_name,
    dns_names,
    encode_name,
    mdns_names,
)

APPLE_SYNC_PORT = 62078
PORT_WAIT_SECONDS = 1.5
SERVICE_WAIT_SECONDS = 2.0
MAX_TEXT = 63
MAX_SERVICES = 8
TYPE_TXT = 16

# Service type -> what the page calls it. Asking for each also returns its details.
SERVICES = {
    "_airplay._tcp": "AirPlay",
    "_raop._tcp": "AirPlay audio",
    "_companion-link._tcp": "Apple Continuity",
    "_apple-mobdev2._tcp": "Apple device sync",
    "_device-info._tcp": None,
    "_googlecast._tcp": "Google Cast",
    "_ipp._tcp": "Printing",
    "_ipps._tcp": "Printing",
    "_uscan._tcp": "Scanning",
    "_http._tcp": "Web page",
    "_smb._tcp": "File sharing",
    "_ssh._tcp": "Remote login",
    "_hap._tcp": "HomeKit",
    "_spotify-connect._tcp": "Spotify Connect",
    "_sonos._tcp": "Sonos",
}
# Services whose instance name is the device's own friendly name, best first.
FRIENDLY = ("_companion-link._tcp", "_airplay._tcp", "_ipp._tcp")

IPHONE, IPAD, IOS = "iPhone", "iPad", "iPhone or iPad"
UNKNOWN = "Unknown"


@dataclass(frozen=True)
class Profile:
    name: str | None = None
    model: str | None = None
    maker: str | None = None
    services: tuple[str, ...] = ()
    sync_port: bool = False


def clean(value: object) -> str | None:
    """Any device on the network picks these strings; keep them printable and short."""

    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if not isinstance(value, str):
        return None
    return "".join(c for c in value if c.isprintable()).strip()[:MAX_TEXT] or None


def parse_records(packet: bytes) -> list[tuple[str, int, object]]:
    """``(owner, type, target or {key: value})`` for a reply's PTR and TXT records."""

    if len(packet) < 12:
        return []
    _id, flags, questions, *counts = struct.unpack("!HHHHHH", packet[:12])
    if not flags & 0x8000:
        return []
    found: list[tuple[str, int, object]] = []
    try:
        offset = 12
        for _ in range(questions):
            _, offset = _read_name(packet, offset)
            offset += 4
        for _ in range(sum(counts)):
            owner, offset = _read_name(packet, offset)
            if offset + 10 > len(packet):
                break
            kind, _cls, _ttl, length = struct.unpack("!HHIH", packet[offset:offset + 10])
            offset += 10
            if kind == TYPE_PTR:
                found.append((owner, kind, _read_name(packet, offset)[0]))
            elif kind == TYPE_TXT:
                data, at, pairs = packet[offset:offset + length], 0, {}
                while at < len(data):
                    key, _, value = data[at + 1:at + 1 + data[at]].partition(b"=")
                    pairs[key.decode("utf-8", "replace").lower()] = value
                    at += 1 + data[at]
                found.append((owner, kind, pairs))
            offset += length
    except ValueError:
        pass
    return found


def profile_from_records(records: Iterable[tuple[str, int, object]]) -> Profile:
    """One device's services, friendly name, model, and maker."""

    services: list[str] = []
    friendly: dict[str, str] = {}
    texts: dict[str, dict] = {}
    for owner, kind, value in records:
        for service, label in SERVICES.items():
            suffix = f"{service}.local"
            if kind == TYPE_PTR and owner.lower() == suffix and isinstance(value, str):
                if label and label not in services:
                    services.append(label)
                if value.lower().endswith("." + suffix):
                    friendly.setdefault(service, value[: -len(suffix) - 1])
            elif kind == TYPE_TXT and owner.lower().endswith("." + suffix) and isinstance(value, dict):
                texts.setdefault(service, {}).update(value)

    def text(service: str, key: str) -> str | None:
        return clean(texts.get(service, {}).get(key, b""))

    name = text("_googlecast._tcp", "fn") or next(
        (clean(friendly[s]) for s in FRIENDLY if friendly.get(s)), None
    )
    model = (
        text("_device-info._tcp", "model")
        or text("_ipp._tcp", "ty")
        or text("_googlecast._tcp", "md")
        or text("_airplay._tcp", "model")
    )
    maker = text("_airplay._tcp", "manufacturer") or text("_ipp._tcp", "usb_mfg")
    return Profile(name, model, maker, tuple(services[:MAX_SERVICES]))


def service_profiles(ips: Iterable[str], wait_seconds: float = SERVICE_WAIT_SECONDS) -> dict[str, Profile]:
    """Ask the network for every service in ``SERVICES``; replies group by sender."""

    wanted = set(ips)
    records: dict[str, list] = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            for service in SERVICES:
                question = encode_name(f"{service}.local")
                sock.sendto(
                    struct.pack("!HHHHHH", 0, 0, 1, 0, 0, 0)
                    + question
                    + struct.pack("!HH", TYPE_PTR, CLASS_IN | UNICAST_RESPONSE),
                    MDNS_ADDRESS,
                )
            deadline = time.monotonic() + wait_seconds
            while (remaining := deadline - time.monotonic()) > 0:
                if not select.select([sock], [], [], remaining)[0]:
                    break
                packet, (sender, _port) = sock.recvfrom(9000)
                if sender in wanted and len(records.setdefault(sender, [])) < 200:
                    records[sender] += parse_records(packet)
    except OSError:
        pass
    return {ip: profile_from_records(found) for ip, found in records.items()}


def answers_sync_port(ip: str, wait_seconds: float = PORT_WAIT_SECONDS) -> bool:
    try:
        with socket.create_connection((ip, APPLE_SYNC_PORT), timeout=wait_seconds):
            return True
    except OSError:
        return False


def identify(ips: Iterable[str]) -> dict[str, Profile]:
    """Everything at once, in about two seconds."""

    ips = list(ips)
    if not ips:
        return {}
    with ThreadPoolExecutor(max_workers=24, thread_name_prefix="nw-identify") as pool:
        dns = pool.submit(dns_names, ips)
        mdns = pool.submit(mdns_names, ips)
        services = pool.submit(service_profiles, ips)
        ports = dict(zip(ips, pool.map(answers_sync_port, ips)))
        names = {**mdns.result(), **dns.result()}
        found = services.result()
    out = {}
    for ip in ips:
        own = found.get(ip, Profile())
        out[ip] = Profile(own.name or names.get(ip), own.model, own.maker, own.services, ports[ip])
    return out


def classify(name: str | None, model: str | None, services: Iterable[str], sync_port: bool) -> tuple[str, str]:
    """``(type, why)`` from what the device said; ``why`` is shown on the page."""

    for source, value in (("model", model), ("name", name)):
        compact = (value or "").lower().replace(" ", "")
        if "iphone" in compact:
            return IPHONE, f"its {source}"
        if "ipad" in compact:
            return IPAD, f"its {source}"
    if sync_port:
        return IOS, "Apple's device-sync port is open"
    services = set(services)
    low_model, low_name = (model or "").lower(), (name or "").lower()
    if low_model.startswith("appletv"):
        return "Apple TV", "its model"
    if low_model.startswith("audioaccessory"):
        return "HomePod", "its model"
    if low_model.startswith(("mac", "imac")):
        return "Mac", "its model"
    if "macbook" in low_name or "imac" in low_name:
        return "Mac", "its name"
    if "Printing" in services:
        return "Printer", "it offers printing"
    if "tv" in low_model or "tv" in low_name:
        return "TV", "its name or model"
    if "Google Cast" in services:
        return "Cast device", "it offers Google Cast"
    if low_name.startswith(("desktop-", "laptop-")):
        return "Windows PC", "its default Windows name"
    if "android" in low_name or "galaxy" in low_name or "pixel" in low_name:
        return "Android device", "its name"
    return UNKNOWN, ""
