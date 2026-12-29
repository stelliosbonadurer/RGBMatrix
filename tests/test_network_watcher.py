"""Network Watcher without a network or panel (network-watcher D-001 to D-007)."""

from __future__ import annotations

from datetime import timezone
import ipaddress
import json
from pathlib import Path
import socket
import struct
import sys
import tempfile
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "my_programs"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from matrix_controller.runtime_transport import RuntimeControlError
from network_watcher import discovery, names, render
from network_watcher.alerts import Alerts
from network_watcher.background import BackgroundWatch
from network_watcher.discovery import (
    Interface,
    Neighbor,
    Scanner,
    ScanResult,
    Sighting,
    choose_interface,
    is_present,
    is_private_mac,
    parse_default_route,
    parse_interfaces,
    parse_neighbors,
    present_in,
    probe_targets,
    scanned_network,
)
from network_watcher.history import History, open_history
from network_watcher.identity import Profile, classify, parse_records, profile_from_records
from network_watcher.live import LiveControl
from network_watcher.watcher import Watcher
from network_watcher.tracker import Device, Tracker

ADDR_JSON = json.dumps([
    {"ifname": "lo", "flags": ["LOOPBACK", "UP"], "address": "00:00:00:00:00:00",
     "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8, "scope": "host"}]},
    {"ifname": "eth0", "flags": ["BROADCAST", "MULTICAST"], "address": "aa:aa:aa:aa:aa:aa",
     "addr_info": [{"family": "inet", "local": "10.0.0.5", "prefixlen": 24, "scope": "global"}]},
    {"ifname": "wlan0", "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"], "address": "2C:CF:67:50:BF:6E",
     "addr_info": [{"family": "inet", "local": "192.168.40.204", "prefixlen": 24, "scope": "global"}]},
])
ROUTE_JSON = json.dumps([
    {"dst": "default", "gateway": "192.168.40.1", "dev": "wlan0", "metric": 600},
    {"dst": "default", "gateway": "10.0.0.1", "dev": "usb0", "metric": 900},
])
NEIGH_JSON = json.dumps([
    {"dst": "192.168.40.1", "lladdr": "36:26:e6:f0:c4:80", "confirmed": 3, "state": ["REACHABLE"]},
    {"dst": "192.168.40.197", "lladdr": "E0:85:4D:08:C9:0E", "confirmed": 2, "state": ["DELAY"]},
    {"dst": "192.168.40.252", "lladdr": "12:b4:99:6f:07:39", "confirmed": 7973, "state": ["STALE"]},
    {"dst": "192.168.40.99", "state": ["FAILED"]},
    {"dst": "192.168.40.98", "lladdr": "11:22:33:44:55:66", "confirmed": 1, "state": ["INCOMPLETE"]},
    {"dst": "fe80::1", "lladdr": "36:26:e6:f0:c4:80", "confirmed": 0, "state": ["REACHABLE"]},
    {"dst": "10.9.9.9", "lladdr": "77:77:77:77:77:77", "confirmed": 0, "state": ["REACHABLE"]},
])
WLAN = Interface("wlan0", "192.168.40.204", 24, "2c:cf:67:50:bf:6e")


class DiscoveryTests(unittest.TestCase):
    def test_interface_of_the_default_route(self) -> None:
        interfaces = parse_interfaces(ADDR_JSON)
        self.assertEqual([i.name for i in interfaces], ["wlan0"])  # lo and down eth0 skipped
        self.assertEqual(interfaces[0].mac, "2c:cf:67:50:bf:6e")
        self.assertEqual(parse_default_route(ROUTE_JSON), ("wlan0", "192.168.40.1"))
        self.assertEqual(choose_interface(interfaces, "wlan0"), WLAN)
        self.assertEqual(choose_interface(interfaces, "usb0"), WLAN)  # first global one
        self.assertIsNone(choose_interface([], "wlan0"))
        self.assertEqual(parse_default_route("not json"), (None, None))

    def test_a_wide_subnet_scans_the_pis_slash_24(self) -> None:
        wide = Interface("wlan0", "10.1.2.3", 16, "")
        self.assertEqual(scanned_network(wide), ipaddress.ip_network("10.1.2.0/24"))
        narrow = Interface("wlan0", "10.1.2.3", 28, "")
        self.assertEqual(scanned_network(narrow), ipaddress.ip_network("10.1.2.0/28"))
        targets = probe_targets(WLAN)
        self.assertEqual(len(targets), 253)
        self.assertNotIn("192.168.40.204", targets)
        self.assertNotIn("192.168.40.0", targets)
        self.assertNotIn("192.168.40.255", targets)

    def test_presence(self) -> None:
        neighbors = parse_neighbors(NEIGH_JSON)
        self.assertEqual(len(neighbors), 5)  # no lladdr and IPv6 dropped
        found = present_in(neighbors, ipaddress.ip_network("192.168.40.0/24"), elapsed=7.0)
        self.assertEqual(
            [(s.ip, s.mac) for s in found],
            [("192.168.40.1", "36:26:e6:f0:c4:80"), ("192.168.40.197", "e0:85:4d:08:c9:0e")],
        )
        # A stale entry confirmed long ago did not answer; one confirmed during the sweep did.
        self.assertFalse(is_present(Neighbor("x", "m", "STALE", 7973.0), 7.0))
        self.assertTrue(is_present(Neighbor("x", "m", "STALE", 6.0), 7.0))
        self.assertFalse(is_present(Neighbor("x", "m", "FAILED", 0.0), 7.0))

    def test_private_mac(self) -> None:
        self.assertTrue(is_private_mac("7a:c1:17:1a:c8:68"))
        self.assertFalse(is_private_mac("e0:85:4d:08:c9:0e"))
        self.assertFalse(is_private_mac("bogus"))

    def test_scan_adds_the_pi_and_waits_for_the_table_to_settle(self) -> None:
        calls, sent, slept = [], [], []
        replies = {"route": ROUTE_JSON, "addr": ADDR_JSON, "neigh": NEIGH_JSON}

        def run(*args: str) -> str:
            calls.append(args)
            return next(v for k, v in replies.items() if k in args)

        clock = iter([0.0, 7.2, 7.3])
        scanner = Scanner(run_command=run, send=lambda t: sent.append(t) or len(t),
                          sleep=slept.append, clock=lambda: next(clock), wifi=lambda name: f"{name} net")
        result = scanner.scan()
        self.assertEqual(slept, [3.5, 3.5])
        self.assertEqual([len(targets) for targets in sent], [253, 253])
        self.assertIsNone(result.error)
        self.assertEqual(result.network, "192.168.40.0/24")
        self.assertEqual(result.gateway, "192.168.40.1")
        self.assertEqual(result.ssid, "wlan0 net")
        self.assertEqual(result.devices[0], Sighting("192.168.40.204", "2c:cf:67:50:bf:6e", is_self=True))
        self.assertEqual(len(result.devices), 3)
        self.assertIn(("-s", "neigh", "show", "dev", "wlan0"), calls)

    def test_every_address_is_probed_though_unanswered_probes_fill_a_socket(self) -> None:
        # As on the Pi: datagrams waiting for ARP stay in the send buffer, which
        # takes about 224. With one socket, .225 and up were never probed.
        probed = []

        class Socket:
            def __init__(self, *_args) -> None:
                self.waiting = 0

            def __enter__(self):
                return self

            def __exit__(self, *_args) -> None:
                pass

            def setblocking(self, _flag) -> None:
                pass

            def sendto(self, _data, address) -> None:
                if self.waiting >= 224:
                    raise BlockingIOError(11, "Resource temporarily unavailable")
                self.waiting += 1
                probed.append(address[0])

        targets = probe_targets(WLAN)
        with mock.patch.object(socket, "socket", Socket), mock.patch.object(discovery.time, "sleep"):
            self.assertEqual(discovery.send_probes(targets), 253)
        self.assertEqual(probed, targets)

    def test_refused_probes_are_reported(self) -> None:
        replies = {"route": ROUTE_JSON, "addr": ADDR_JSON, "neigh": NEIGH_JSON}
        scanner = Scanner(run_command=lambda *a: next(v for k, v in replies.items() if k in a),
                          send=lambda t: 223, sleep=lambda s: None, wifi=lambda name: None)
        result = scanner.scan()
        self.assertEqual(result.error, "only 223 of 253 addresses probed")
        self.assertEqual([d.ip for d in result.devices], [WLAN.address, "192.168.40.1"])  # still useful

    def test_wifi_name(self) -> None:
        def reply(stdout: str, code: int = 0):
            return mock.patch.object(discovery.subprocess, "run",
                                     return_value=mock.Mock(stdout=stdout, returncode=code))

        with reply("home wifi\n"):
            self.assertEqual(discovery.wifi_name("wlan0"), "home wifi")
        with reply("", 255):  # wired
            self.assertIsNone(discovery.wifi_name("eth0"))
        with mock.patch.object(discovery.subprocess, "run", side_effect=FileNotFoundError):
            self.assertIsNone(discovery.wifi_name("wlan0"))

    def test_no_network(self) -> None:
        scanner = Scanner(run_command=lambda *a: "[]", send=lambda t: 0, sleep=lambda s: None)
        result = scanner.scan()
        self.assertEqual(result.error, "no network")
        self.assertEqual(result.devices, [])


def scan(*devices: tuple[str, str], gateway: str = "192.168.40.1", network: str = "192.168.40.0/24") -> ScanResult:
    sightings = [Sighting(WLAN.address, WLAN.mac, is_self=True)]
    sightings += [Sighting(ip, mac) for ip, mac in devices]
    return ScanResult(WLAN, network, 253, sightings, 7.0, gateway=gateway)


ROUTER = ("192.168.40.1", "36:26:e6:f0:c4:80")
TV = ("192.168.40.197", "e0:85:4d:08:c9:0e")
PHONE = ("192.168.40.203", "7a:c1:17:1a:c8:68")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class TrackerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.tracker = Tracker(forget_seconds=600, clock=self.clock)

    def test_warmup_sets_the_baseline_without_joins(self) -> None:
        self.assertEqual(self.tracker.observe(scan(ROUTER)), [])
        self.assertTrue(self.tracker.warming_up)
        # The phone missed the first ARP but is part of the baseline.
        self.assertEqual(self.tracker.observe(scan(ROUTER, PHONE)), [])
        self.assertFalse(self.tracker.warming_up)
        self.assertEqual(self.tracker.count, 3)
        kinds = {d.mac: d.kind for d in self.tracker.devices.values()}
        self.assertEqual(kinds, {WLAN.mac: "self", ROUTER[1]: "router", PHONE[1]: "device"})

    def test_join_then_leave_then_rejoin(self) -> None:
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER))
        self.clock.now += 30
        events = self.tracker.observe(scan(ROUTER, TV))
        self.assertEqual([(e.kind, e.ip, e.count) for e in events], [("joined", TV[0], 3)])
        # Missing for less than forget_seconds: still counted, marked absent.
        self.clock.now += 300
        self.assertEqual(self.tracker.observe(scan(ROUTER)), [])
        self.assertEqual(self.tracker.count, 3)
        self.assertFalse(self.tracker.devices[TV[1]].present)
        self.clock.now += 301
        events = self.tracker.observe(scan(ROUTER))
        self.assertEqual([(e.kind, e.ip, e.count) for e in events], [("left", TV[0], 2)])
        self.clock.now += 30
        events = self.tracker.observe(scan(ROUTER, TV))
        self.assertEqual([e.kind for e in events], ["joined"])

    def test_a_failed_scan_changes_nobody(self) -> None:
        self.tracker.observe(scan(ROUTER, TV))
        self.clock.now += 10_000
        self.tracker.observe(ScanResult(None, None, 0, [], 0.0, "no network"))
        self.assertEqual(self.tracker.count, 3)
        self.assertEqual(self.tracker.error, "no network")

    def test_a_new_network_starts_a_new_baseline(self) -> None:
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER))
        events = self.tracker.observe(scan(("10.0.0.1", "aa:bb:cc:00:00:01"), gateway="10.0.0.1", network="10.0.0.0/24"))
        self.assertEqual(events, [])
        self.assertTrue(self.tracker.warming_up)
        self.assertEqual(self.tracker.count, 2)

    def test_names_apply_and_reach_the_events(self) -> None:
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER, TV))
        wanted = [d.ip for d in self.tracker.needs_identity()]
        self.assertIn(TV[0], wanted)
        self.tracker.apply_identity(wanted, {TV[0]: Profile(name="LGwebOSTV")})
        self.assertEqual((self.tracker.events[-1].name, self.tracker.events[-1].type), ("LGwebOSTV", "TV"))
        # A known device isn't asked again; an unknown one is, quickly at first, then rarely.
        self.tracker.observe(scan(ROUTER, TV, PHONE))
        for _ in range(3):
            self.assertEqual([d.ip for d in self.tracker.needs_identity() if d.ip in (TV[0], PHONE[0])], [PHONE[0]])
            self.tracker.apply_identity([PHONE[0]], {})
        self.assertNotIn(PHONE[0], [d.ip for d in self.tracker.needs_identity()])
        self.clock.now += 301
        self.assertIn(PHONE[0], [d.ip for d in self.tracker.needs_identity()])
        # A later silent lookup keeps what was learned.
        self.tracker.apply_identity([TV[0]], {TV[0]: Profile()})
        self.assertEqual(self.tracker.devices[TV[1]].name, "LGwebOSTV")

    def test_the_forget_time_alone_decides_a_return(self) -> None:
        self.tracker.forget_seconds = 60
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER))
        self.assertIsNone(self.tracker.observe(scan(ROUTER, PHONE))[0].away)
        self.clock.now += 40  # missed one scan: still here
        self.assertEqual(self.tracker.observe(scan(ROUTER)), [])
        self.assertEqual(self.tracker.observe(scan(ROUTER, PHONE)), [])
        self.clock.now += 70
        self.assertEqual([e.kind for e in self.tracker.observe(scan(ROUTER))], ["left"])
        self.assertEqual([d.mac for d in self.tracker.away_devices()], [PHONE[1]])
        self.clock.now += 20
        event = self.tracker.observe(scan(ROUTER, PHONE))[0]
        self.assertEqual((event.kind, event.away), ("joined", 90))
        self.assertEqual(self.tracker.devices[PHONE[1]].visits, 2)
        self.assertEqual(self.tracker.devices[PHONE[1]].first_seen, 1000.0)

    def restarted(self) -> Tracker:
        after = Tracker(forget_seconds=600, clock=self.clock)
        after.restore(json.loads(json.dumps(self.tracker.saved())))
        return after

    def test_history_survives_a_restart(self) -> None:
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER))
        self.tracker.observe(scan(ROUTER, PHONE))
        self.tracker.mark_iphone(PHONE[1], True)
        # A quick restart continues the stay, even when the phone misses the baseline.
        self.clock.now += 60
        after = self.restarted()
        after.observe(scan(ROUTER))
        after.observe(scan(ROUTER))
        self.assertEqual(after.observe(scan(ROUTER, PHONE)), [])
        phone = after.devices[PHONE[1]]
        self.assertEqual((phone.arrived, phone.arrival_seen, phone.visits, phone.is_iphone), (1000.0, True, 1, True))
        # After a long stop, whoever is here at the start came at an unknown time...
        self.clock.now += 20_000
        after = self.restarted()
        self.assertEqual(after.observe(scan(ROUTER, PHONE)), [])
        self.assertFalse(after.devices[PHONE[1]].arrival_seen)
        # ...but a phone that comes later alerts with its real absence.
        after = self.restarted()
        after.observe(scan(ROUTER))
        after.observe(scan(ROUTER))
        event = after.observe(scan(ROUTER, PHONE))[0]
        self.assertEqual((event.away, event.type), (20_060, "iPhone"))

    def test_last_change_is_the_last_answer_and_survives_a_restart(self) -> None:
        clock = Clock()
        tracker = Tracker(forget_seconds=60, clock=clock)
        for _ in range(2):
            tracker.observe(scan(ROUTER))
        self.assertIsNone(tracker.last_change())  # the baseline is no change
        tracker.observe(scan(ROUTER, PHONE))
        joined = clock.now
        self.assertEqual((tracker.last_change()["kind"], tracker.last_change()["at"]), ("joined", joined))
        clock.now += 70
        tracker.observe(scan(ROUTER))
        change = tracker.last_change()
        self.assertEqual((change["kind"], change["at"], change["ip"]), ("left", joined, PHONE[0]))
        again = Tracker(forget_seconds=60, clock=clock)
        again.restore(json.loads(json.dumps(tracker.saved())))
        again.observe(scan(ROUTER))
        self.assertEqual(again.last_change(), change)

    def test_a_device_that_is_gone_never_shows_as_an_arrival(self) -> None:
        clock = Clock()
        tracker = Tracker(forget_seconds=60, clock=clock)
        for found in ((ROUTER,), (ROUTER,), (ROUTER, PHONE)):
            tracker.observe(scan(*found))
        joined = clock.now
        saved = json.loads(json.dumps(tracker.saved()))  # no departure: the watcher stopped first

        def after(gap: float) -> tuple:
            clock.now = joined + gap
            again = Tracker(forget_seconds=60, clock=clock)
            again.restore(saved)
            again.observe(scan(ROUTER))
            return again.last_change()["kind"], again.last_change()["at"]

        self.assertEqual(after(30), ("joined", joined))  # may only have missed a scan
        self.assertEqual(after(5000), ("left", joined))

    def test_damaged_records_are_skipped(self) -> None:
        good = Device(TV[1], TV[0], 1.0, 2.0, arrived=1.0).saved()
        self.assertEqual(self.tracker.restore({"a": {}, "b": {**good, "ip": "x"}, TV[1]: good}), 1)


class IdentityTests(unittest.TestCase):
    def test_classify(self) -> None:
        for expected, args in {
            "iPhone": ("Sam\u2019s iPhone", None, (), True),
            "iPad": ("iPad", None, (), True),
            "iPhone or iPad": (None, None, (), True),
            "Mac": ("Stellios's Air", "Mac16,12", ("AirPlay",), False),
            "Printer": ("HP4BDB8", "HP ENVY", ("Printing",), False),
            "TV": ("LGwebOSTV", None, ("Google Cast",), False),
            "Windows PC": ("DESKTOP-O6CIVC7", None, (), False),
            "Unknown": (None, None, (), False),
        }.items():
            with self.subTest(expected):
                self.assertEqual(classify(*args)[0], expected)

    def test_service_records_give_the_model_and_friendly_name(self) -> None:
        def record(owner: str, kind: int, data: bytes) -> bytes:
            return names.encode_name(owner) + struct.pack("!HHIH", kind, 1, 120, len(data)) + data

        instance = "Sam\u2019s Mac._companion-link._tcp.local"
        packet = struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 1)
        packet += record("_companion-link._tcp.local", 12, names.encode_name(instance))
        packet += record("Sam\u2019s Mac._device-info._tcp.local", 16, b"\x0emodel=Mac16,12")
        profile = profile_from_records(parse_records(packet))
        self.assertEqual((profile.name, profile.model, profile.services),
                         ("Sam\u2019s Mac", "Mac16,12", ("Apple Continuity",)))
        for length in range(len(packet)):  # a cut-off packet never raises
            parse_records(packet[:length])


class HistoryTests(unittest.TestCase):
    def test_round_trip_and_an_unusable_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            lines: list[str] = []
            history = open_history(lines.append, directory)
            self.assertEqual(history.load(), {})
            self.assertTrue(history.save({"m": {"ip": "1.2.3.4"}}))
            self.assertEqual(open_history(lines.append, directory).load(), {"m": {"ip": "1.2.3.4"}})
            path = Path(directory) / "network-watcher" / "devices.json"
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            path.write_text("{broken")
            self.assertEqual(history.load(), {})
            self.assertEqual(path.with_name("devices.json.unusable").read_text(), "{broken")
            self.assertEqual(len(lines), 1)

    def test_without_a_state_directory_nothing_is_kept(self) -> None:
        history = open_history(lambda line: None, "/nonexistent/state")
        self.assertFalse(history.available)
        self.assertFalse(history.save({}))


class NamesTests(unittest.TestCase):
    def test_query_asks_for_a_unicast_ptr(self) -> None:
        packet = names.build_query("192.168.40.197", 5)
        self.assertEqual(struct.unpack("!HHHHHH", packet[:12]), (5, 0, 1, 0, 0, 0))
        self.assertIn(b"\x03197\x0240\x03168\x03192\x07in-addr\x04arpa\x00", packet)
        self.assertEqual(packet[-4:], struct.pack("!HH", 12, 0x8001))

    def test_parse_a_compressed_ptr_answer(self) -> None:
        owner = names.encode_name("197.40.168.192.in-addr.arpa")
        header = struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 0)
        target = b"\x0eLGwebOSTV-Ml6e\x05local\x00"
        # The answer's owner is written out; a second record points back at it.
        answer = owner + struct.pack("!HHIH", 12, 0x8001, 120, len(target)) + target
        pointer = struct.pack("!H", 0xC000 | 12)
        second = pointer + struct.pack("!HHIH", 1, 1, 120, 4) + bytes([192, 168, 40, 197])
        packet = header[:6] + struct.pack("!H", 2) + header[8:] + answer + second
        self.assertEqual(names.parse_ptr_answers(packet), {"197.40.168.192.in-addr.arpa": "LGwebOSTV-Ml6e.local"})
        self.assertEqual(names.short_name("LGwebOSTV-Ml6e.local"), "LGwebOSTV-Ml6e")
        self.assertEqual(names.short_name("tv\nfake log\x1b[2J.local"), "tvfake log[2J")
        # A query (not a response), garbage, and a pointer loop are ignored.
        self.assertEqual(names.parse_ptr_answers(names.build_query("1.2.3.4")), {})
        self.assertEqual(names.parse_ptr_answers(b"\x00" * 5), {})
        loop = struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 0) + struct.pack("!H", 0xC000 | 12)
        self.assertEqual(names.parse_ptr_answers(loop), {})

    def test_dns_names_drop_answers_that_are_just_the_address(self) -> None:
        found = names.dns_names(["1.1.1.1", "2.2.2.2", "3.3.3.3"],
                                lookup=lambda ip: {"1.1.1.1": "one", "2.2.2.2": "2.2.2.2"}.get(ip))
        self.assertEqual(found, {"1.1.1.1": "one"})


NOON = 1797681600.0  # Saturday 2026-12-19 12:00 UTC


class RenderTests(unittest.TestCase):
    def assert_fits(self, ops: list) -> None:
        for op in ops:
            if isinstance(op, render.Text):
                with self.subTest(text=op.text):
                    self.assertLessEqual(op.x + len(op.text) * render.CHAR_WIDTH[op.font], 64)
                    self.assertLessEqual(op.baseline, 64)
            elif isinstance(op, render.Rect):
                self.assertTrue(0 <= op.x0 <= op.x1 < 64 and 0 <= op.y0 <= op.y1 < 64, op)

    def view(self, count: int = 7, **extra) -> dict:
        return {"devices": [{"ip": f"192.168.40.{i}"} for i in range(count)], "scans": 3,
                "ssid": "home wifi", "network": "192.168.40.0/24", "warming_up": False, "last_change": {
                    "kind": "left", "type": "iPhone", "ip": "192.168.40.197", "name": "iPhone-224",
                    "at": NOON - 600}, **extra}

    def texts(self, view: dict, now: float) -> list[str]:
        ops = render.home(view, now, zone=timezone.utc)
        self.assert_fits(ops)
        self.assertFalse([op for op in ops if isinstance(op, render.Rect)])
        return [op.text for op in ops]

    def test_home_reads_top_to_bottom(self) -> None:
        self.assertEqual(self.texts(self.view(), NOON),
                         ["home wifi", "7", "DEVICES", "12:00 PM", "iPhone", "LEFT 10M AGO", "11:50 AM"])
        baselines = [op.baseline for op in render.home(self.view(), NOON)]
        self.assertEqual(baselines, sorted(baselines))
        # A type nobody could tell falls back to the name, then the address.
        change = {"kind": "joined", "type": "Unknown", "ip": "192.168.40.197", "name": "Stellios-s-S25", "at": NOON}
        self.assertEqual(self.texts(self.view(last_change=change), NOON)[4:],
                         ["Stellios-s-S25", "JOINED JUST NOW", "12:00 PM"])
        change["name"] = None
        self.assertIn("192.168.40.197", self.texts(self.view(last_change=change), NOON))

    def test_an_old_change_reads_as_history(self) -> None:
        def shown(kind: str, age: float) -> tuple[str, set]:
            change = {"kind": kind, "type": "iPhone", "ip": "192.168.40.197", "name": None, "at": NOON - age}
            ops = render.home(self.view(last_change=change), NOON, zone=timezone.utc)
            self.assert_fits(ops)
            return ops[-2].text, {op.color for op in ops[-3:-1]}

        self.assertEqual(shown("joined", 299), ("JOINED 4M AGO", {render.GREEN}))
        self.assertEqual(shown("left", 299), ("LEFT 4M AGO", {render.ORANGE}))
        self.assertEqual(shown("joined", 300), ("JOINED 5M AGO", {render.GREY}))
        self.assertEqual(shown("joined", 6 * 3600), ("JOINED 6H AGO", {render.GREY}))

    def test_home_without_a_wifi_name_shows_the_subnet(self) -> None:
        self.assertEqual(self.texts(self.view(ssid=None), NOON)[0], "192.168.40.0/24")
        self.assertEqual(self.texts(self.view(ssid="a" * 32), NOON)[0], "a" * 16)

    def test_dots_spin_in_the_corner_only_during_a_scan(self) -> None:
        def dots(scanning: bool, now: float) -> list:
            ops = render.home(self.view(scanning=scanning), now, zone=timezone.utc)
            self.assert_fits(ops)
            return [op for op in ops if isinstance(op, render.Rect)]

        self.assertEqual(dots(False, NOON), [])
        turn = [dots(True, NOON + (i + 0.5) * render.SPIN_PERIOD / 8) for i in range(9)]
        heads = [(frame[0].x0, frame[0].y0) for frame in turn]
        self.assertEqual((len(set(heads)), heads[8]), (8, heads[0]))  # once around, then again
        # Clear of the longest date line above and beside it.
        widest = render.centered("SAT 12:01 PM", render.SMALL, 62, render.GREY)
        self.assertTrue(all(op.x0 >= widest.x + 12 * 4 and op.y0 >= 57 for frame in turn for op in frame))

    def test_clock_time(self) -> None:
        def shown(at: float, zone=timezone.utc) -> str:
            return render.clock_time(at, NOON, zone)

        self.assertEqual(shown(NOON - 12 * 3600), "12:00 AM")
        self.assertEqual(shown(NOON - 13 * 3600), "FRI 11:00 PM")
        self.assertEqual(shown(NOON - 9 * 86400), "DEC 10")
        self.assertEqual(shown(NOON, ZoneInfo("America/Denver")), "5:00 AM")

    def test_home_states(self) -> None:
        self.assertIn("DEVICE", self.texts(self.view(count=1), NOON))
        self.assertIn("SCANNING", self.texts({"devices": [], "scans": 0}, NOON))
        self.assertIn("NO", self.texts({"devices": [], "scans": 2, "error": "no network"}, NOON))
        self.assertIn("LEARNING...", self.texts(self.view(warming_up=True, last_change=None), NOON))
        self.assertIn("NO CHANGES YET", self.texts(self.view(last_change=None), NOON))

    def test_the_border_breathes_softly(self) -> None:
        # D-012: no flashing. It starts dark and never jumps or gets bright.
        frames = [render.breath(i * 0.05) for i in range(151)]
        self.assertEqual((frames[0], frames[50], frames[150]), ((0, 0, 0),) * 3)
        self.assertEqual(frames[25], render.SOFT_BLUE)
        self.assertLess(max(abs(a - b) for x, y in zip(frames, frames[1:]) for a, b in zip(x, y)), 12)
        device = {"ip": "1.2.3.4", "mac": ""}
        resting, pulsing = (render.card(device, 2, 30, 30, pulse) for pulse in (None, 1.25))
        self.assertEqual(len(pulsing) - len(resting), 4)
        self.assert_fits(pulsing)

    def test_card_shows_the_device(self) -> None:
        device = {"ip": "192.168.40.197", "mac": "7a:c1:17:1a:c8:68", "name": "Zo\u00eb\u2019s iPhone Fifteen Pro",
                  "private": True, "kind": "device", "type": "iPhone or iPad", "iphone": True, "away": 18000.0}
        ops = render.card(device, 8, remaining=15, hold=30, pulse=0.5)
        texts = [op.text for op in ops if isinstance(op, render.Text)]
        self.assertIn("IPHONE IS BACK", texts)
        self.assertIn("192.168.40.197", texts)
        self.assertIn("7AC117-1AC868", texts)
        self.assertIn("IPHONE OR IPAD", texts)
        self.assertIn("AWAY 5H", texts)
        self.assertIn("NOW 8 DEVICES", texts)
        self.assertIn("Zoe's iPhone Fi", texts)
        self.assert_fits(ops)
        unknown = render.card({"ip": "1.2.3.4", "mac": "", "test": True}, 1, 0, 30)
        self.assertIn("TEST ALERT", [op.text for op in unknown if isinstance(op, render.Text)])
        self.assertIn("unknown", [op.text for op in unknown if isinstance(op, render.Text)])


class AlertTests(unittest.TestCase):
    def test_each_alert_pulses_then_holds_its_card(self) -> None:
        clock = Clock()
        alerts = Alerts(5, 30, clock=clock)
        self.assertIsNone(alerts.phase())
        alerts.push({"ip": "a"}, 1.0)
        alerts.push({"ip": "b"}, 2.0)
        self.assertEqual((alerts.phase().name, alerts.phase().alert.device["ip"]), ("pulse", "a"))
        clock.now += 6
        self.assertEqual(alerts.phase().name, "card")
        clock.now += 30
        phase = alerts.phase()
        self.assertEqual((phase.name, phase.alert.device["ip"], phase.elapsed), ("pulse", "b", 0.0))
        clock.now += 40
        self.assertIsNone(alerts.phase())

    def test_no_pulse_goes_straight_to_the_card(self) -> None:
        alerts = Alerts(0, 30, clock=Clock())
        alerts.push({"ip": "a"}, 1.0)
        self.assertEqual(alerts.phase().name, "card")


class FakeScanner:
    def __init__(self, results: list[ScanResult]) -> None:
        self.results = results

    def scan(self) -> ScanResult:
        return self.results.pop(0)


class WatcherTests(unittest.TestCase):
    answers: dict = {}

    def make(self, *results: ScanResult, **options) -> tuple[Watcher, list[str]]:
        lines: list[str] = []
        clock = Clock()
        watcher = Watcher(
            Tracker(forget_seconds=600, clock=clock),
            Alerts(5, 30, clock=clock),
            FakeScanner(list(results)),
            interval=30,
            identify=lambda ips: {TV[0]: Profile(name="LGwebOSTV"), **self.answers},
            clock=clock,
            wall=clock,
            out=lines.append,
            **options,
        )
        return watcher, lines

    def test_a_join_alerts_and_logs_with_its_name(self) -> None:
        watcher, lines = self.make(scan(ROUTER), scan(ROUTER), scan(ROUTER, TV))
        for _ in range(3):
            watcher.scan_once()
        self.assertTrue(any(line.startswith("2 devices on 192.168.40.0/24") for line in lines))
        self.assertIn(f"ARRIVED never seen before: {TV[0]} {TV[1]} LGwebOSTV (TV); now 3 devices", lines)
        texts = [op.text for op in watcher.frame() if isinstance(op, render.Text)]
        self.assertIn("LGwebOSTV", texts)

    def test_a_phone_that_reconnects_is_shown(self) -> None:
        here, gone = scan(ROUTER, PHONE), scan(ROUTER)
        watcher, lines = self.make(here, here, gone, here)
        watcher.tracker.forget_seconds = 60
        for wait in (0, 20, 70, 20):
            watcher._clock.now += wait
            watcher.scan_once()
        texts = [op.text for op in watcher.frame() if isinstance(op, render.Text)]
        self.assertIn("DEVICE IS BACK", texts)
        self.assertIn("AWAY 1M", texts)
        self.assertTrue(any(line.startswith("ARRIVED away 1m:") for line in lines))

    def test_iphones_only_waits_until_the_phone_is_recognized(self) -> None:
        watcher, _ = self.make(*[scan(ROUTER)] * 2, *[scan(ROUTER, TV, PHONE)] * 2, iphones_only=True)
        for _ in range(3):
            watcher.scan_once()
        self.assertIsNone(watcher.alerts.phase())  # the TV never alerts; the phone isn't known yet
        self.answers = {PHONE[0]: Profile(sync_port=True)}
        watcher.scan_once()
        device = watcher.alerts.phase().alert.device
        self.assertEqual((device["mac"], device["type"]), (PHONE[1], "iPhone or iPad"))
        self.assertEqual(watcher.alerts.waiting, 0)

    def test_history_is_saved_on_a_change(self) -> None:
        saved = []
        history = History(None)
        history.save = lambda devices: saved.append(devices) or True
        watcher, _ = self.make(scan(ROUTER), scan(ROUTER), scan(ROUTER), scan(ROUTER, PHONE), history=history)
        for expected in (0, 1, 1, 2):  # the baseline, a quiet scan, an arrival
            watcher.scan_once()
            self.assertEqual(len(saved), expected)
        self.assertIn(PHONE[1], saved[-1])

    def test_a_crowded_snapshot_fits_the_relay_and_keeps_iphones(self) -> None:
        crowd = [(f"192.168.40.{i}", f"aa:aa:aa:aa:aa:{i:02x}") for i in range(2, 200)]
        self.answers = {ip: Profile("\u2019" * 63, "m" * 63, "k" * 63, ("Apple Continuity",) * 8) for ip, _ in crowd}
        self.answers["192.168.40.199"] = Profile(sync_port=True)
        watcher, _ = self.make(scan(*crowd))
        watcher.scan_once()
        view = watcher.view()
        self.assertEqual((view["count"], view["devices"][0]["ip"]), (199, "192.168.40.199"))
        self.assertLess(len(json.dumps(view)), 63 * 1024)

    def test_live_snapshot_and_test_alert(self) -> None:
        watcher, _ = self.make(scan(ROUTER, TV))
        watcher.scan_once()
        live = LiveControl(watcher.view, watcher.test_alert, watcher.mark_iphone, run_id="r1")
        state = live.apply("snapshot", {})["state"]
        self.assertEqual(state["count"], 3)
        self.assertEqual([d["ip"] for d in state["devices"]], [ROUTER[0], TV[0], WLAN.address])
        self.assertTrue(state["warming_up"])
        json.dumps(state)  # the relay sends it as JSON
        reply = live.apply("command", {"command": {"operation": "action", "action": "test_alert"}})
        self.assertEqual(reply["revision"], 1)
        self.assertEqual(reply["state"]["alert"], WLAN.address)
        def mark(mac: object) -> dict:
            args = {"mac": mac, "iphone": True}
            return live.apply("command", {"command": {"operation": "action", "action": "mark_iphone", "args": args}})

        self.assertEqual([d["ip"] for d in mark(TV[1])["state"]["devices"] if d["iphone"]], [TV[0]])
        for bad in ("nope", None):
            with self.assertRaises(RuntimeControlError):
                mark(bad)
        with self.assertRaises(RuntimeControlError):
            live.apply("stats", {})
        with self.assertRaises(RuntimeControlError):
            live.apply("command", {"command": {"operation": "action", "action": "pause"}})


class BackgroundTests(unittest.TestCase):
    def test_results_pop_up_every_five_minutes_and_arrivals_at_once(self) -> None:
        clock = Clock()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "snapshot.json"
        watch = BackgroundWatch(popup_seconds=5, time_zone="America/Denver",
                                path=path, clock=clock, wall=clock)
        state = {"count": 2, "scans": 0, "devices": [{"mac": "router"}, {"mac": "self"}], "events": []}

        def publish(arrival: bool = False) -> None:
            state["scans"] += 1
            if arrival:
                state["count"] = 3
                state["devices"].append({"mac": "phone", "ip": "192.0.2.3"})
                state["events"].append({"kind": "joined", "mac": "phone", "at": clock.now})
            path.write_text(json.dumps({"version": 1, "published_at": clock.now, "state": state}))
            watch.watcher.poll_once()

        def shown(at: float) -> str | None:
            clock.now = at
            ops = watch.frame(64, 64)
            texts = [op.text for op in ops or [] if isinstance(op, render.Text)]
            return None if ops is None else "card" if "NEW DEVICE" in texts else "home" if "DEVICES" in texts else "?"

        def badge() -> str:
            patch, text = watch.badge(64, 64)
            RenderTests.assert_fits(self, [patch, text])
            self.assertEqual((patch.color, text.color), (render.BLACK, render.YELLOW))
            self.assertTrue(patch.x0 < text.x and patch.y0 <= text.baseline - 6)  # all of it backed
            return text.text

        self.assertIsNone(shown(1000.0))  # nothing before the first scan ends
        self.assertEqual(badge(), "..")
        for start in (1000.0, 1060.0, 1120.0, 1180.0, 1240.0, 1300.0, 1360.0):
            clock.now = start
            publish()
            first = "home" if start in (1000.0, 1300.0) else None  # the rest are too soon
            self.assertEqual([shown(start + t) for t in (0, 4.9, 5, 50)], [first, first, None, None])
        self.assertEqual(badge(), "2")
        publish(arrival=True)
        self.assertEqual(badge(), "3")
        at = clock.now
        self.assertEqual([shown(at + t / 10) for t in range(0, 101, 20)],
                         ["card", "card", "card", "home", "home", None])
        clock.now = at + 60
        publish()
        self.assertIsNone(shown(at + 60))  # an arrival's pop-up restarts the five minutes
        self.assertEqual(shown(at + 310), "home")


if __name__ == "__main__":
    unittest.main()
