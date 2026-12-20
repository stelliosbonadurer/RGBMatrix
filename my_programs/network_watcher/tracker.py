"""Which devices are here, which were, and which arrivals deserve an alert (D-004, D-009).

Devices are keyed by MAC and never forgotten outright: one not seen for
``forget_seconds`` moves from ``devices`` (here, counted) to ``past`` (away), and
comes back with its history. Every arrival, new or back, can alert. The first ``warmup_scans``
scans of a run only set the baseline: whoever answers them was already here.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
import ipaddress
import time
from typing import Any, Callable, Iterable

from .discovery import ScanResult, is_private_mac
from .identity import IOS, IPHONE, UNKNOWN, Profile, classify, clean

WARMUP_SCANS = 2
MAX_EVENTS = 20
MAX_PAST = 500
# Ask a device who it is on its first scans, then now and then while still unsure.
QUICK_LOOKUPS = 3
LOOKUP_RETRY_SECONDS = 300.0

SELF, ROUTER, DEVICE = "self", "router", "device"


@dataclass
class Device:
    mac: str
    ip: str
    first_seen: float  # ever
    last_seen: float
    kind: str = DEVICE
    name: str | None = None
    present: bool = True  # answered the latest scan
    arrived: float = 0.0  # start of this stay
    arrival_seen: bool = False  # False: already here when the watch began
    away_before: float | None = None  # absence before this stay, when known
    departed: float | None = None  # last answer before it was seen to leave
    visits: int = 1
    network: str | None = None
    model: str | None = None
    maker: str | None = None
    services: tuple[str, ...] = ()
    sync_port: bool = False
    marked_iphone: bool = False  # the user said so on the page
    lookups: int = 0
    looked_up: float | None = None

    @property
    def private(self) -> bool:
        return is_private_mac(self.mac)

    @property
    def identity(self) -> tuple[str, str]:
        if self.marked_iphone:
            return IPHONE, "you marked it"
        if self.kind == SELF:
            return "Raspberry Pi", "it runs this watcher"
        if self.kind == ROUTER:
            return "Router", "it is the network's gateway"
        return classify(self.name, self.model, self.services, self.sync_port)

    @property
    def is_iphone(self) -> bool:
        return self.identity[0] in (IPHONE, IOS)

    def as_dict(self) -> dict:
        kind, why = self.identity
        return {
            "mac": self.mac,
            "ip": self.ip,
            "name": self.name,
            "kind": self.kind,
            "type": kind,
            "type_reason": why,
            "iphone": self.is_iphone,
            "marked_iphone": self.marked_iphone,
            "model": self.model,
            "maker": self.maker,
            "services": list(self.services),
            "private": self.private,
            "present": self.present,
            "first_seen": round(self.first_seen, 1),
            "last_seen": round(self.last_seen, 1),
            "arrived": round(self.arrived, 1),
            "arrival_seen": self.arrival_seen,
            "away_before": None if self.away_before is None else round(self.away_before),
            "visits": self.visits,
        }

    SAVED = ("ip", "first_seen", "last_seen", "kind", "name", "arrived", "arrival_seen", "away_before", "departed",
             "visits", "network", "model", "maker", "services", "sync_port", "marked_iphone")

    def saved(self) -> dict:
        return {key: getattr(self, key) for key in self.SAVED}

    @classmethod
    def restore(cls, mac: str, saved: dict[str, Any]) -> "Device":
        """Raises ``ValueError``, ``TypeError``, or ``KeyError`` for a damaged record."""

        ipaddress.IPv4Address(saved["ip"])
        away, departed = saved.get("away_before"), saved.get("departed")
        return cls(
            mac,
            saved["ip"],
            float(saved["first_seen"]),
            float(saved["last_seen"]),
            kind=saved.get("kind") if saved.get("kind") in (SELF, ROUTER) else DEVICE,
            name=clean(saved.get("name")),
            present=False,
            arrived=float(saved["arrived"]),
            arrival_seen=saved.get("arrival_seen") is True,
            away_before=None if away is None else float(away),
            departed=None if departed is None else float(departed),
            visits=max(1, int(saved.get("visits", 1))),
            network=clean(saved.get("network")),
            model=clean(saved.get("model")),
            maker=clean(saved.get("maker")),
            services=tuple(s for s in map(clean, saved.get("services") or ()) if s),
            sync_port=saved.get("sync_port") is True,
            marked_iphone=saved.get("marked_iphone") is True,
        )


@dataclass(frozen=True)
class Event:
    kind: str  # "joined" or "left"
    mac: str
    ip: str
    name: str | None
    at: float
    count: int  # devices after the event
    away: float | None = None  # a join's absence; None when never seen before
    type: str = UNKNOWN

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "mac": self.mac,
            "ip": self.ip,
            "name": self.name,
            "at": round(self.at, 1),
            "count": self.count,
            "away": None if self.away is None else round(self.away),
            "type": self.type,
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
    past: dict[str, Device] = field(default_factory=dict)
    events: deque = field(default_factory=lambda: deque(maxlen=MAX_EVENTS))
    scans: int = 0
    network: str | None = None
    ssid: str | None = None  # None when wired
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

    def away_devices(self) -> list[Device]:
        """This network's devices that are gone now, most recent first."""

        away = [d for d in self.past.values() if d.network == self.network]
        return sorted(away, key=lambda d: -d.last_seen)

    def last_change(self) -> dict | None:
        """The latest arrival or departure on this network, kept across restarts.

        A departure is when the device last answered, not when ``forget_seconds`` ran out.
        A device that is gone never shows as an arrival, even if nothing recorded it leaving.
        """

        now = self.clock()
        changes = []
        for device in (*self.devices.values(), *self.past.values()):
            if device.network != self.network:
                continue
            if device.arrival_seen:
                changes.append((device.arrived, "joined", device))
            departed = device.departed
            if departed is None and device.mac in self.past and now - device.last_seen >= self.forget_seconds:
                departed = device.last_seen  # it left while no watcher ran, or before departures were saved
            if departed is not None:
                changes.append((departed, "left", device))
        if not changes:
            return None
        at, kind, device = max(changes, key=lambda c: (c[0], c[1] == "left"))  # seen once: it left last
        return {"kind": kind, "type": device.identity[0], "name": device.name, "ip": device.ip, "at": at}

    def restore(self, saved: dict[str, dict]) -> int:
        """Load remembered devices as away; returns how many were usable."""

        for mac, record in saved.items():
            try:
                self.past[mac] = Device.restore(mac, record)
            except (KeyError, TypeError, ValueError):
                continue
        return len(self.past)

    def saved(self) -> dict[str, dict]:
        past = sorted(self.past.values(), key=lambda d: -d.last_seen)[:MAX_PAST]
        return {d.mac: d.saved() for d in [*self.devices.values(), *past]}

    def observe(self, result: ScanResult) -> list[Event]:
        """Apply one scan; returns its join and leave events."""

        now = self.clock()
        self.error = result.error
        self.last_scan_at = now
        self.last_scan_seconds = result.duration
        # A failed scan (no network) says nothing about who is still there.
        if result.interface is None:
            return []
        if self.network is not None and result.network != self.network:
            # Another network (a new Wi-Fi) starts over with a new baseline.
            self.past.update(self.devices)
            self.devices.clear()
            self.scans = 0
        self.network = result.network
        self.ssid = result.ssid
        self.interface = result.interface.name
        self.self_ip = result.interface.address
        self.probed = result.probed
        events: list[Event] = []
        seen: set[str] = set()
        for sighting in result.devices:
            seen.add(sighting.mac)
            kind = SELF if sighting.is_self else ROUTER if sighting.ip == result.gateway else DEVICE
            device = self.devices.get(sighting.mac)
            if device is None:
                device, event = self._arrive(sighting.mac, sighting.ip, kind, now)
                if event is not None:
                    events.append(event)
            device.ip, device.last_seen, device.present = sighting.ip, now, True
            device.kind, device.network = kind, self.network
        for device in list(self.devices.values()):
            if device.mac in seen:
                continue
            device.present = False
            if now - device.last_seen >= self.forget_seconds:
                device.departed = device.last_seen
                self.past[device.mac] = self.devices.pop(device.mac)
                events.append(Event("left", device.mac, device.ip, device.name, now, 0,
                                    type=device.identity[0]))
        self.scans += 1
        events = [replace(e, count=self.count) for e in events]
        self.events.extend(events)
        return events

    def _arrive(self, mac: str, ip: str, kind: str, now: float) -> tuple[Device, Event | None]:
        device = self.past.pop(mac, None)
        away: float | None = None
        if device is None:
            device = Device(mac, ip, now, now, kind, arrived=now)
        else:
            away = max(0.0, now - device.last_seen)
            device.lookups, device.looked_up, device.departed = 0, None, None
            if away < self.forget_seconds:
                # The same stay: only the watcher restarted.
                self.devices[mac] = device
                return device, None
            device.arrived, device.arrival_seen, device.away_before = now, False, None
        self.devices[mac] = device
        if self.warming_up or kind == SELF:
            return device, None  # already here; when it came is unknown
        device.arrival_seen, device.away_before = True, away
        if away is not None:
            device.visits += 1
        return device, Event("joined", mac, ip, device.name, now, 0, away, device.identity[0])

    def needs_identity(self) -> list[Device]:
        now = self.clock()

        def due(d: Device) -> bool:
            if d.lookups == 0:
                return True
            if d.name and d.identity[0] != UNKNOWN:
                return False
            return d.present and (d.lookups < QUICK_LOOKUPS or now - (d.looked_up or 0) >= LOOKUP_RETRY_SECONDS)

        return [d for d in self.devices.values() if due(d)]

    def apply_identity(self, tried: Iterable[str], profiles: dict[str, Profile]) -> None:
        """Record a lookup over the IPs ``tried``. Silence never erases an answer."""

        now = self.clock()
        tried = set(tried)
        for device in self.devices.values():
            if device.ip not in tried:
                continue
            device.lookups += 1
            device.looked_up = now
            profile = profiles.get(device.ip, Profile())
            device.name = profile.name or device.name
            device.model = profile.model or device.model
            device.maker = profile.maker or device.maker
            device.services = profile.services or device.services
            device.sync_port = profile.sync_port or device.sync_port
        self.refresh_events()

    def refresh_events(self) -> None:
        """Events show the name and type a device got after it joined."""

        for index, event in enumerate(self.events):
            device = self.devices.get(event.mac) or self.past.get(event.mac)
            if device is not None:
                self.events[index] = replace(event, name=device.name, type=device.identity[0])

    def mark_iphone(self, mac: str, marked: bool) -> bool:
        device = self.devices.get(mac) or self.past.get(mac)
        if device is None:
            return False
        device.marked_iphone = marked
        self.refresh_events()
        return True
