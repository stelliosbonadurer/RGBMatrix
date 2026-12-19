"""Which devices are on the network, and which just joined or left (D-004).

Devices are keyed by MAC. The first ``warmup_scans`` scans set the baseline
without join events, because a phone in power save can miss one ARP. A device
not seen for ``forget_seconds`` leaves; if it comes back it joins again. The
count is every device not yet forgotten, so a sleeping phone still counts.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import ipaddress
import time
from typing import Callable, Iterable

from .discovery import ScanResult, is_private_mac

WARMUP_SCANS = 2
MAX_EVENTS = 20
NAME_RETRY_SECONDS = 300.0

SELF, ROUTER, DEVICE = "self", "router", "device"


@dataclass
class Device:
    mac: str
    ip: str
    first_seen: float
    last_seen: float
    kind: str = DEVICE
    name: str | None = None
    present: bool = True  # answered the latest scan
    name_tried: float | None = None

    @property
    def private(self) -> bool:
        return is_private_mac(self.mac)

    @property
    def label(self) -> str:
        if self.name:
            return self.name
        if self.kind == ROUTER:
            return "router"
        return "unknown"

    def as_dict(self) -> dict:
        return {
            "mac": self.mac,
            "ip": self.ip,
            "name": self.name,
            "kind": self.kind,
            "private": self.private,
            "present": self.present,
            "first_seen": round(self.first_seen, 1),
            "last_seen": round(self.last_seen, 1),
        }


@dataclass(frozen=True)
class Event:
    kind: str  # "joined" or "left"
    mac: str
    ip: str
    name: str | None
    at: float
    count: int  # devices after the event

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "mac": self.mac,
            "ip": self.ip,
            "name": self.name,
            "at": round(self.at, 1),
            "count": self.count,
        }


def ip_sort_key(ip: str) -> int:
    try:
        return int(ipaddress.ip_address(ip))
    except ValueError:
        return 0


@dataclass
class Tracker:
    forget_seconds: float
    warmup_scans: int = WARMUP_SCANS
    clock: Callable[[], float] = time.time
    devices: dict[str, Device] = field(default_factory=dict)
    events: deque = field(default_factory=lambda: deque(maxlen=MAX_EVENTS))
    scans: int = 0
    network: str | None = None
    interface: str | None = None
    self_ip: str | None = None
    probed: int = 0
    error: str | None = None
    last_scan_at: float | None = None
    last_scan_seconds: float | None = None

    @property
    def warming_up(self) -> bool:
        return self.scans < self.warmup_scans

    @property
    def count(self) -> int:
        return len(self.devices)

    def sorted_devices(self) -> list[Device]:
        return sorted(self.devices.values(), key=lambda d: ip_sort_key(d.ip))

    def observe(self, result: ScanResult) -> list[Event]:
        """Apply one scan; returns its join and leave events."""

        now = self.clock()
        self.error = result.error
        self.last_scan_at = now
        self.last_scan_seconds = result.duration
        if result.interface is not None:
            # A different network (a new Wi-Fi) starts over with a new baseline.
            if self.network is not None and result.network != self.network:
                self.devices.clear()
                self.scans = 0
            self.network = result.network
            self.interface = result.interface.name
            self.self_ip = result.interface.address
            self.probed = result.probed
        alerts_on = not self.warming_up
        events: list[Event] = []
        seen: set[str] = set()
        for sighting in result.devices:
            seen.add(sighting.mac)
            kind = SELF if sighting.is_self else ROUTER if sighting.ip == result.gateway else DEVICE
            device = self.devices.get(sighting.mac)
            if device is None:
                device = Device(sighting.mac, sighting.ip, now, now, kind)
                self.devices[sighting.mac] = device
                if alerts_on and kind != SELF:
                    events.append(Event("joined", device.mac, device.ip, None, now, 0))
            else:
                device.ip, device.last_seen, device.present, device.kind = sighting.ip, now, True, kind
        # A failed scan (no network) says nothing about who is still there.
        if result.interface is not None:
            for device in list(self.devices.values()):
                if device.mac in seen:
                    continue
                device.present = False
                if now - device.last_seen >= self.forget_seconds:
                    del self.devices[device.mac]
                    events.append(Event("left", device.mac, device.ip, device.name, now, 0))
            self.scans += 1
        count = self.count
        events = [Event(e.kind, e.mac, e.ip, e.name, e.at, count) for e in events]
        self.events.extend(events)
        return events

    def needs_names(self) -> list[Device]:
        now = self.clock()
        return [
            d
            for d in self.devices.values()
            if d.name is None and (d.name_tried is None or now - d.name_tried >= NAME_RETRY_SECONDS)
        ]

    def apply_names(self, tried: Iterable[str], names: dict[str, str]) -> list[Device]:
        """Record a lookup over the IPs ``tried``; returns devices that got a name."""

        now = self.clock()
        tried = set(tried)
        named: list[Device] = []
        for device in self.devices.values():
            if device.ip not in tried:
                continue
            device.name_tried = now
            name = names.get(device.ip)
            if name and device.name is None:
                device.name = name
                named.append(device)
        # Events keep the name a device got after it joined.
        for index, event in enumerate(self.events):
            device = self.devices.get(event.mac)
            if event.name is None and device is not None and device.name:
                self.events[index] = Event(event.kind, event.mac, event.ip, device.name, event.at, event.count)
        return named
