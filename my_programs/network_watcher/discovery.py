"""Find the devices on the local IPv4 network without root (network-watcher D-002).

The child runs as ``daemon`` after matrix init and the Pi has no arp-scan, so a
scan lets the kernel do the ARP: one UDP datagram to the discard port of every
host address makes the kernel resolve each one, and after the neighbor table
settles, ``ip -j -s neigh`` says which addresses answered. Parsing and the
presence rule are pure functions; :class:`Scanner` takes the command runner,
datagram sender, and clock so tests need no network.
"""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import socket
import subprocess
import time
from typing import Any, Callable, Iterable, Sequence

from .identity import clean

DISCARD_PORT = 9
# The kernel waits 5 s (delay_first_probe_time) before re-probing a STALE entry,
# then sends unicast probes 1 s apart; 7 s sees the first reply (D-002).
SETTLE_SECONDS = 7.0
PROBES_PER_SOCKET = 32
BATCH_PAUSE_SECONDS = 0.05
MAX_PREFIX_SCANNED = 24  # a wider subnet scans the /24 holding the Pi (D-003)
PRESENT_STATES = frozenset({"REACHABLE", "PERMANENT", "NOARP"})
IP_COMMAND = "ip"


@dataclass(frozen=True)
class Interface:
    name: str
    address: str  # the Pi's IPv4 address on it
    prefix: int
    mac: str

    @property
    def network(self) -> ipaddress.IPv4Network:
        return ipaddress.IPv4Interface(f"{self.address}/{self.prefix}").network


@dataclass(frozen=True)
class Neighbor:
    ip: str
    mac: str
    state: str
    confirmed: float | None  # seconds since the entry was last confirmed


@dataclass(frozen=True)
class Sighting:
    ip: str
    mac: str
    is_self: bool = False


def scanned_network(interface: Interface) -> ipaddress.IPv4Network:
    """The subnet itself, or the /24 holding the Pi when it is wider (D-003)."""

    network = interface.network
    if network.prefixlen >= MAX_PREFIX_SCANNED:
        return network
    return ipaddress.IPv4Interface(f"{interface.address}/{MAX_PREFIX_SCANNED}").network


def probe_targets(interface: Interface) -> list[str]:
    """Every host address of the scanned range except the Pi's own."""

    network = scanned_network(interface)
    hosts = network.hosts() if network.prefixlen < 31 else iter(network)
    return [str(host) for host in hosts if str(host) != interface.address]


def parse_default_route(route_json: str) -> tuple[str | None, str | None]:
    """``(device, gateway)`` of the lowest-metric default route in ``ip -j -4 route``."""

    try:
        routes = json.loads(route_json or "[]")
    except ValueError:
        return None, None
    best: tuple[int, str, str | None] | None = None
    for route in routes if isinstance(routes, list) else []:
        if not isinstance(route, dict) or route.get("dst") != "default":
            continue
        device = route.get("dev")
        if not isinstance(device, str):
            continue
        metric = route.get("metric") if isinstance(route.get("metric"), int) else 0
        gateway = route.get("gateway") if isinstance(route.get("gateway"), str) else None
        if best is None or metric < best[0]:
            best = (metric, device, gateway)
    return (best[1], best[2]) if best else (None, None)


def parse_interfaces(addr_json: str) -> list[Interface]:
    """Global IPv4 interfaces that are up, from ``ip -j -4 addr`` (or plain ``addr``)."""

    try:
        links = json.loads(addr_json or "[]")
    except ValueError:
        return []
    found: list[Interface] = []
    for link in links if isinstance(links, list) else []:
        if not isinstance(link, dict):
            continue
        name = link.get("ifname")
        if not isinstance(name, str) or name == "lo":
            continue
        flags = link.get("flags") or []
        if "UP" not in flags or "LOOPBACK" in flags:
            continue
        mac = link.get("address") if isinstance(link.get("address"), str) else ""
        for info in link.get("addr_info") or []:
            if not isinstance(info, dict) or info.get("family") != "inet":
                continue
            if info.get("scope", "global") != "global":
                continue
            local, prefix = info.get("local"), info.get("prefixlen")
            if isinstance(local, str) and isinstance(prefix, int):
                found.append(Interface(name, local, prefix, mac.lower()))
                break
    return found


def choose_interface(interfaces: Sequence[Interface], default_device: str | None) -> Interface | None:
    """The default route's interface, else the first global one (D-003)."""

    for interface in interfaces:
        if interface.name == default_device:
            return interface
    return interfaces[0] if interfaces else None


def parse_neighbors(neigh_json: str) -> list[Neighbor]:
    """IPv4 entries with a link-layer address, from ``ip -j -s neigh``."""

    try:
        entries = json.loads(neigh_json or "[]")
    except ValueError:
        return []
    found: list[Neighbor] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        ip, mac = entry.get("dst"), entry.get("lladdr")
        if not isinstance(ip, str) or not isinstance(mac, str):
            continue
        try:
            if ipaddress.ip_address(ip).version != 4:
                continue
        except ValueError:
            continue
        states = entry.get("state") or []
        state = states[0] if isinstance(states, list) and states else str(states or "")
        confirmed = entry.get("confirmed")
        found.append(
            Neighbor(
                ip,
                mac.lower(),
                str(state).upper(),
                float(confirmed) if isinstance(confirmed, (int, float)) else None,
            )
        )
    return found


def is_present(neighbor: Neighbor, elapsed: float) -> bool:
    """Answered this scan: reachable now, or confirmed since the sweep began."""

    if neighbor.state in PRESENT_STATES:
        return True
    if neighbor.state in ("FAILED", "INCOMPLETE"):
        return False
    return neighbor.confirmed is not None and neighbor.confirmed <= elapsed


def present_in(
    neighbors: Iterable[Neighbor],
    network: ipaddress.IPv4Network,
    elapsed: float,
) -> list[Sighting]:
    seen: dict[str, Sighting] = {}
    for neighbor in neighbors:
        if ipaddress.ip_address(neighbor.ip) not in network:
            continue
        if neighbor.mac in ("", "00:00:00:00:00:00") or not is_present(neighbor, elapsed):
            continue
        seen.setdefault(neighbor.mac, Sighting(neighbor.ip, neighbor.mac))
    return list(seen.values())


def is_private_mac(mac: str) -> bool:
    """A locally administered address, as phones use for per-network privacy."""

    try:
        return bool(int(mac.split(":")[0], 16) & 0x02)
    except (ValueError, IndexError):
        return False


def run_ip(*args: str) -> str:
    result = subprocess.run(
        [IP_COMMAND, "-j", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    return result.stdout if result.returncode == 0 else ""


def wifi_name(interface: str) -> str | None:
    """The Wi-Fi network this interface is on; None when wired or unknown."""

    try:
        result = subprocess.run(["iwgetid", interface, "-r"], check=False, capture_output=True,
                                text=True, errors="replace", timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return clean(result.stdout) if result.returncode == 0 else None


def send_probes(targets: Sequence[str]) -> int:
    """One empty UDP datagram per address; returns how many the kernel accepted.

    A datagram to an address that hasn't answered ARP yet stays in the socket's send
    buffer, and about 224 fill it. One socket for a whole /24 therefore never probed
    the last 30 addresses, so each small batch gets its own.
    """

    sent = 0
    for start in range(0, len(targets), PROBES_PER_SOCKET):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            for target in targets[start:start + PROBES_PER_SOCKET]:
                try:
                    sock.sendto(b"", (target, DISCARD_PORT))
                    sent += 1
                except OSError:
                    pass  # the caller compares the count
        time.sleep(BATCH_PAUSE_SECONDS)  # a burst of broadcasts gets lost on Wi-Fi
    return sent


@dataclass(frozen=True)
class ScanResult:
    interface: Interface | None
    network: str | None
    probed: int
    devices: list[Sighting]
    duration: float
    error: str | None = None
    gateway: str | None = None
    ssid: str | None = None


class Scanner:
    """One full scan per :meth:`scan` call; injectable for tests."""

    def __init__(
        self,
        *,
        run_command: Callable[..., str] = run_ip,
        send: Callable[[Sequence[str]], int] = send_probes,
        wifi: Callable[[str], str | None] = wifi_name,
        sleep: Callable[[float], Any] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        settle_seconds: float = SETTLE_SECONDS,
    ) -> None:
        self._run = run_command
        self._send = send
        self._wifi = wifi
        self._sleep = sleep
        self._clock = clock
        self.settle_seconds = settle_seconds

    def find_interface(self) -> tuple[Interface | None, str | None]:
        device, gateway = parse_default_route(self._run("-4", "route", "show", "default"))
        interface = choose_interface(parse_interfaces(self._run("-4", "addr", "show")), device)
        if interface is None or interface.name != device:
            gateway = None
        return interface, gateway

    def scan(self) -> ScanResult:
        started = self._clock()
        interface, gateway = self.find_interface()
        if interface is None:
            return ScanResult(None, None, 0, [], 0.0, "no network")
        # The Pi's MAC is on the link, not in the -4 address listing on every iproute2.
        if not interface.mac:
            for link in parse_interfaces(self._run("addr", "show", "dev", interface.name)):
                interface = Interface(interface.name, interface.address, interface.prefix, link.mac)
        network = scanned_network(interface)
        targets = probe_targets(interface)
        # Twice: a sleeping phone can miss the kernel's three ARP tries.
        accepted = self._send(targets)
        self._sleep(self.settle_seconds / 2)
        accepted = max(accepted, self._send(targets))
        self._sleep(self.settle_seconds / 2)
        elapsed = self._clock() - started
        neighbors = parse_neighbors(self._run("-s", "neigh", "show", "dev", interface.name))
        devices = [Sighting(interface.address, interface.mac, is_self=True)]
        devices += [d for d in present_in(neighbors, network, elapsed) if d.mac != interface.mac]
        return ScanResult(
            interface,
            str(network),
            len(targets),
            devices,
            self._clock() - started,
            error=None if accepted == len(targets) else f"only {accepted} of {len(targets)} addresses probed",
            gateway=gateway,
            ssid=self._wifi(interface.name),
        )
