"""Flight Tracker without the network or a panel (flight-tracker M1 to M3, D-004 to D-018).

Every answer here is made up: adsbdb's route data may not be republished, and no
real location belongs in this repository. ``urlopen`` is replaced for the whole
module, so a test that reaches the network fails.
"""

from __future__ import annotations

import contextlib
import dataclasses
from datetime import datetime, timezone
import io
import signal
from pathlib import Path
import sys
import threading
import types
import unittest
from unittest import mock
import urllib.error
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "my_programs"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import json

from flight_tracker import adsb, display, fetch, filters, geo, home as ft_home, live, panel, poller, probe, render, routes
from flight_tracker import main as ft_main
from flight_tracker.fetch import FetchError, NotFound
from flight_tracker.filters import Filters
from flight_tracker.geo import Home
from flight_tracker.poller import Poller, Snapshot
from matrix_controller.definitions import NETWORK_TIME_ZONE, application_parameters

HOME = Home(10.04, 20.07)  # made up; rounds to 10.0, 20.1
EXACT = ("10.04", "20.07")
KM_PER_DEGREE = 111.195
REMOVE = object()
_network_guard = mock.patch("urllib.request.urlopen", side_effect=AssertionError("a test reached the network"))


def setUpModule() -> None:
    _network_guard.start()


def tearDownModule() -> None:
    _network_guard.stop()


def record(hex_code: str = "abc123", north_km: float = 0.0, east_km: float = 0.0, **fields) -> dict:
    """One readsb aircraft record ``north_km``/``east_km`` from home."""

    import math

    base = {
        "hex": hex_code,
        "type": "adsb_icao",
        "flight": "TST123  ",
        "r": "N12345",
        "t": "B738",
        "alt_baro": 12000,
        "gs": 250.5,
        "track": 90.0,
        "baro_rate": -640,
        "lat": HOME.lat + north_km / KM_PER_DEGREE,
        "lon": HOME.lon + east_km / (KM_PER_DEGREE * math.cos(math.radians(HOME.lat))),
        "seen_pos": 0.5,
        "seen": 0.2,
        "dst": 99.0,
        "dir": 0.0,
        "category": "A3",
    }
    base.update(fields)
    return {k: v for k, v in base.items() if v is not REMOVE}


def point(*records: dict) -> dict:
    return {"ac": list(records), "msg": "No error", "now": 1, "total": len(records), "ctime": 1, "ptime": 0}


def route_doc(callsign: str = "TST123", iata: str = "TS123", origin: str = "AAA", destination: str = "BBB") -> dict:
    def airport(code: str) -> dict:
        return {
            "iata_code": code,
            "icao_code": "K" + code,
            "name": f"{code} Field",
            "municipality": f"{code.title()}ville",
            "country_name": "Nowhere",
        }

    return {
        "response": {
            "flightroute": {
                "callsign": callsign,
                "callsign_icao": callsign,
                "callsign_iata": iata,
                "airline": {"name": "Test Air", "icao": callsign[:3], "iata": iata[:2]},
                "origin": airport(origin),
                "destination": airport(destination),
            }
        }
    }


class FakeApi:
    """Answers by URL; a value that is an exception is raised."""

    def __init__(self, positions=None, route_answers: dict | None = None) -> None:
        self.positions = point() if positions is None else positions
        self.route_answers = route_answers or {}
        self.urls: list[str] = []

    def __call__(self, url: str):
        self.urls.append(url)
        if url.startswith(adsb.BASE_URL):
            answer = self.positions
        elif url.startswith(routes.BASE_URL):
            answer = self.route_answers.get(url.rsplit("/", 1)[1], NotFound("not found"))
        else:
            raise AssertionError(f"unexpected URL {url}")
        if isinstance(answer, Exception):
            raise answer
        return answer

    def route_urls(self) -> list[str]:
        return [u for u in self.urls if u.startswith(routes.BASE_URL)]


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def read(self, limit: int) -> bytes:
        return self.body[:limit]


class GeoTests(unittest.TestCase):
    def test_distance_and_bearing(self) -> None:
        self.assertAlmostEqual(geo.distance_km(0, 0, 1, 0), KM_PER_DEGREE, delta=0.01)
        self.assertAlmostEqual(geo.bearing_deg(0, 0, 1, 0), 0.0, places=6)
        self.assertAlmostEqual(geo.bearing_deg(0, 0, 0, 1), 90.0, places=6)
        self.assertAlmostEqual(geo.bearing_deg(0, 0, -1, 0), 180.0, places=6)
        self.assertAlmostEqual(geo.bearing_deg(0, 0, 0, -1), 270.0, places=6)

    def test_compass(self) -> None:
        self.assertEqual([geo.compass(b) for b in (0, 22, 23, 90, 180, 270, 337, 338, 360)],
                         ["N", "N", "NE", "E", "S", "W", "NW", "N", "N"])

    def test_rounding_and_query_radius(self) -> None:
        self.assertEqual(geo.rounded(HOME), (10.0, 20.1))
        self.assertEqual(geo.rounded(Home(-33.86, 151.21)), (-33.9, 151.2))
        self.assertEqual(geo.query_radius_nm(15), 13)  # ceil(23 / 1.852)
        self.assertEqual(geo.query_radius_nm(500), geo.MAX_QUERY_NM)

    def test_the_largest_radius_is_never_cut_short_by_the_cap(self) -> None:
        nm = geo.query_radius_nm(filters.MAX_RADIUS_KM)
        self.assertLess(nm, geo.MAX_QUERY_NM)
        self.assertGreaterEqual(nm * geo.KM_PER_NM, filters.MAX_RADIUS_KM + geo.GRID_MARGIN_KM)

    def test_margin_covers_the_worst_rounding_at_any_latitude(self) -> None:
        for base in range(-85, 90, 5):
            for dlat in (-0.0499, 0.0499):
                for dlon in (-0.0499, 0.0499):
                    home = Home(base + dlat, 20 + dlon)
                    lat, lon = geo.rounded(home)
                    self.assertLessEqual(geo.distance_km(home.lat, home.lon, lat, lon), geo.GRID_MARGIN_KM)

    def test_home_is_checked(self) -> None:
        for lat, lon in ((91, 0), (0, -181), (float("nan"), 0), (True, 0)):
            with self.assertRaises(ValueError):
                Home(lat, lon)


URL = "https://example.invalid/x"


class FetchTests(unittest.TestCase):
    def opener(self, outcome):
        calls = []

        def open_url(request, timeout):
            calls.append((request, timeout))
            if isinstance(outcome, BaseException):
                raise outcome
            return FakeResponse(outcome)

        return open_url, calls

    def test_request_is_a_plain_get_with_a_generic_user_agent(self) -> None:
        open_url, calls = self.opener(b'{"ok": true}')
        self.assertEqual(fetch.get_json(URL, opener=open_url), {"ok": True})
        request, timeout = calls[0]
        self.assertEqual(timeout, fetch.TIMEOUT_SECONDS)
        self.assertIsNone(request.data)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(dict(request.header_items()),
                         {"User-agent": "rgb-matrix-flight-tracker", "Accept": "application/json"})

    def test_failures_become_fetch_errors(self) -> None:
        cases = {
            urllib.error.HTTPError("u", 404, "no", {}, None): NotFound,
            urllib.error.HTTPError("u", 503, "busy", {}, None): FetchError,
            urllib.error.URLError("no route"): FetchError,
            TimeoutError(): FetchError,
            ConnectionResetError(): FetchError,
        }
        for outcome, expected in cases.items():
            open_url, _ = self.opener(outcome)
            with self.subTest(outcome=type(outcome).__name__), self.assertRaises(expected):
                fetch.get_json(URL, opener=open_url)
        with self.assertRaisesRegex(FetchError, "HTTP 503"):
            fetch.get_json(URL, opener=self.opener(urllib.error.HTTPError(URL, 503, "busy", {}, None))[0])

    def test_oversize_and_bad_bodies(self) -> None:
        with self.assertRaisesRegex(FetchError, "too large"):
            fetch.get_json(URL, max_bytes=4, opener=self.opener(b'"12345"')[0])
        for body in (b"<html>", b"\xff\xfe", b"[" * 200_000):
            with self.assertRaisesRegex(FetchError, "not JSON"):
                fetch.get_json(URL, opener=self.opener(body)[0])
        with self.assertRaisesRegex(FetchError, "too large"):
            fetch.get_json(URL, opener=self.opener(b" " * (fetch.MAX_BYTES + 1))[0])

    def test_without_an_opener_it_uses_urlopen(self) -> None:
        # urlopen is the module guard here, so this proves the default path is guarded.
        with self.assertRaisesRegex(AssertionError, "reached the network"):
            fetch.get_json("https://example.invalid/x")


class PositionTests(unittest.TestCase):
    def test_point_url_carries_only_the_rounded_point(self) -> None:
        url = adsb.point_url(HOME, 15)
        self.assertEqual(url, "https://api.adsb.lol/v2/point/10.0/20.1/13")
        self.assertFalse(any(text in url for text in EXACT))

    def test_a_full_record(self) -> None:
        (plane,) = adsb.parse_point(point(record(hex_code="ABC123")))
        self.assertEqual(plane.hex, "abc123")
        self.assertEqual(plane.callsign, "TST123")
        self.assertEqual((plane.registration, plane.type_code, plane.category), ("N12345", "B738", "A3"))
        self.assertEqual((plane.altitude_ft, plane.on_ground), (12000, False))
        self.assertEqual((plane.ground_speed_kt, plane.heading_deg, plane.vertical_rate_fpm), (250.5, 90.0, -640))

    def test_ground_heading_and_rate_fallbacks(self) -> None:
        (plane,) = adsb.parse_point(point(record(alt_baro="ground", track=REMOVE, true_heading=370.0,
                                                 baro_rate=REMOVE, geom_rate=320)))
        self.assertTrue(plane.on_ground)
        self.assertIsNone(plane.altitude_ft)
        self.assertEqual(plane.heading_deg, 10.0)
        self.assertEqual(plane.vertical_rate_fpm, 320)
        (bare,) = adsb.parse_point(point(record(track=REMOVE, baro_rate=REMOVE, gs=None, alt_baro=REMOVE,
                                                flight=REMOVE, r="  ", t=REMOVE)))
        self.assertEqual((bare.heading_deg, bare.vertical_rate_fpm, bare.ground_speed_kt), (None, None, None))
        self.assertEqual((bare.altitude_ft, bare.on_ground, bare.callsign), (None, False, None))
        self.assertEqual((bare.registration, bare.type_code), (None, None))

    def test_unusable_records_are_skipped_not_fatal(self) -> None:
        good = record(hex_code="good01")
        bad = [
            record(hex_code="old001", seen_pos=61.0),
            record(hex_code="noage1", seen_pos=REMOVE, seen=REMOVE),
            record(hex_code="nolat1", lat=REMOVE),
            record(hex_code="boolat", lat=True),
            record(hex_code="nanlat", lat=float("nan")),
            record(hex_code="offmap", lon=181.0),
            record(hex_code=7),
            "not a record",
            None,
        ]
        self.assertEqual([p.hex for p in adsb.parse_point(point(*bad, good))], ["good01"])

    def test_age_comes_only_from_seen_pos(self) -> None:
        # ``seen`` counts any message, so it can't vouch for the position.
        self.assertEqual(adsb.parse_point(point(record(seen_pos=REMOVE, seen=0.1))), [])

    def test_a_number_too_large_for_a_float_skips_only_that_field(self) -> None:
        (plane,) = adsb.parse_point(point(record(gs=10**400), record(hex_code="huge01", lat=10**400)))
        self.assertEqual((plane.hex, plane.ground_speed_kt), ("abc123", None))

    def test_altitude_falls_back_to_geometric(self) -> None:
        (plane,) = adsb.parse_point(point(record(alt_baro=REMOVE, alt_geom=12475.0)))
        self.assertEqual((plane.altitude_ft, plane.on_ground), (12475, False))
        (ground,) = adsb.parse_point(point(record(alt_baro="ground", alt_geom=150)))
        self.assertEqual((ground.altitude_ft, ground.on_ground), (None, True))

    def test_callsigns_that_cannot_go_in_a_url_are_dropped(self) -> None:
        for flight in ("../x", "AB CD", "TOOLONG123", "é1"):
            with self.subTest(flight=flight):
                (plane,) = adsb.parse_point(point(record(flight=flight)))
                self.assertIsNone(plane.callsign)
        (plane,) = adsb.parse_point(point(record(flight="tst9 ")))
        self.assertEqual(plane.callsign, "TST9")

    def test_an_answer_without_aircraft_is_an_error(self) -> None:
        for document in ({}, {"ac": None}, [], "x"):
            with self.assertRaises(FetchError):
                adsb.parse_point(document)
        self.assertEqual(adsb.parse_point(point()), [])


class RouteTests(unittest.TestCase):
    def test_parse_a_route(self) -> None:
        route = routes.parse_callsign(route_doc())
        self.assertEqual((route.flight_number, route.airline), ("TS123", "Test Air"))
        self.assertEqual(route.origin, routes.Airport("AAA", "KAAA", "AAA Field", "Aaaville"))
        self.assertEqual(route.destination.iata, "BBB")

    def test_partial_and_empty_answers(self) -> None:
        doc = route_doc()
        flightroute = doc["response"]["flightroute"]
        del flightroute["airline"], flightroute["callsign_iata"]
        flightroute["destination"] = {"iata_code": None}
        route = routes.parse_callsign(doc)
        self.assertEqual((route.flight_number, route.airline, route.destination), (None, None, None))
        self.assertIsNone(routes.parse_callsign({"response": "unknown callsign"}))
        self.assertIsNone(routes.parse_callsign({"response": {"flightroute": {"origin": {}, "airline": 3}}}))
        self.assertIsNone(routes.parse_callsign({"response": {"aircraft": {}}}))
        for document in ({}, [], None):
            with self.assertRaises(FetchError):
                routes.parse_callsign(document)

    def test_callsign_url_refuses_anything_but_a_callsign(self) -> None:
        self.assertEqual(routes.callsign_url("TST123"), "https://api.adsbdb.com/v0/callsign/TST123")
        with self.assertRaises(ValueError):
            routes.callsign_url("../aircraft")

    def test_cache_lifetimes(self) -> None:
        clock = FakeClock()
        cache = routes.RouteCache(clock=clock)
        route = routes.parse_callsign(route_doc())
        cache.put("KNOWN1", route)
        cache.put("UNKNWN", None)
        self.assertEqual(cache.get("KNOWN1"), (True, route))
        self.assertEqual(cache.get("UNKNWN"), (True, None))
        self.assertEqual(cache.get("NEVER1"), (False, None))
        clock.now += routes.UNKNOWN_SECONDS
        self.assertEqual(cache.get("UNKNWN"), (False, None))
        self.assertTrue(cache.get("KNOWN1")[0])
        clock.now += routes.KNOWN_SECONDS - routes.UNKNOWN_SECONDS
        self.assertEqual(cache.get("KNOWN1"), (False, None))
        self.assertEqual(len(cache), 0)

    def test_cache_drops_the_oldest_past_its_limit(self) -> None:
        cache = routes.RouteCache(clock=FakeClock())
        for n in range(routes.MAX_ENTRIES + 3):
            cache.put(f"C{n}", None)
        self.assertEqual(len(cache), routes.MAX_ENTRIES)
        self.assertFalse(cache.get("C0")[0])
        self.assertFalse(cache.get("C2")[0])
        self.assertTrue(cache.get("C3")[0])
        self.assertTrue(cache.get(f"C{routes.MAX_ENTRIES + 2}")[0])

    def test_lookups_use_the_budget_in_order_and_skip_cached(self) -> None:
        api = FakeApi(route_answers={f"CS{n}": route_doc(f"CS{n}") for n in range(8)})
        cache = routes.RouteCache(clock=FakeClock())
        cache.put("CS1", None)
        error = routes.look_up([f"CS{n}" for n in range(8)], cache, api, budget=4)
        self.assertIsNone(error)
        self.assertEqual([u.rsplit("/", 1)[1] for u in api.route_urls()], ["CS0", "CS2", "CS3", "CS4"])
        self.assertEqual(cache.get("CS1"), (True, None))  # the cached unknown is not asked again

    def test_a_failing_callsign_waits_and_does_not_block_the_rest(self) -> None:
        clock = FakeClock()
        api = FakeApi(route_answers={"CS0": FetchError("HTTP 500"), "CS1": route_doc("CS1"), "CS2": route_doc("CS2")})
        cache = routes.RouteCache(clock=clock)
        order = ["CS0", "CS1", "CS2"]
        self.assertEqual(routes.look_up(order, cache, api), "HTTP 500")
        self.assertIsNone(routes.look_up(order, cache, api))  # CS0 waits; CS1 and CS2 go ahead
        self.assertEqual([u.rsplit("/", 1)[1] for u in api.route_urls()], ["CS0", "CS1", "CS2"])
        clock.now += routes.FAILED_RETRY_SECONDS
        api.route_answers["CS0"] = route_doc("CS0")
        self.assertIsNone(routes.look_up(order, cache, api))
        self.assertTrue(cache.get("CS0")[0])
        self.assertFalse(cache.waiting("CS0"))

    def test_404_is_cached_unknown_and_failure_is_not_cached(self) -> None:
        api = FakeApi(route_answers={"BROKEN": FetchError("HTTP 500"), "LATER1": route_doc("LATER1")})
        cache = routes.RouteCache(clock=FakeClock())
        self.assertIsNone(routes.look_up(["NOSUCH"], cache, api))
        self.assertEqual(cache.get("NOSUCH"), (True, None))
        self.assertEqual(routes.look_up(["BROKEN", "LATER1"], cache, api), "HTTP 500")
        self.assertFalse(cache.get("BROKEN")[0])
        self.assertFalse(cache.get("LATER1")[0])  # stopped at the first failure


class FilterTests(unittest.TestCase):
    def planes(self, *records: dict):
        return adsb.parse_point(point(*records))

    def test_radius_uses_the_exact_home_and_sorts_nearest_first(self) -> None:
        planes = self.planes(
            record("far001", north_km=14.0),
            record("near01", east_km=-2.0),
            record("out001", north_km=-16.0, dst=0.1),  # adsb.lol's dst is ignored
        )
        found = filters.candidates(HOME, planes, Filters(radius_km=15))
        self.assertEqual([c.aircraft.hex for c in found], ["near01", "far001"])
        self.assertAlmostEqual(found[0].distance_km, 2.0, delta=0.01)
        self.assertAlmostEqual(found[0].bearing_deg, 270.0, delta=0.1)
        shown = filters.flights(found, lambda _c: (False, None), Filters())
        self.assertEqual(shown[0].direction, "W")

    def test_altitude_band_and_ground(self) -> None:
        planes = self.planes(
            record("low001", north_km=1, alt_baro=900),
            record("mid001", north_km=2, alt_baro=5000),
            record("high01", north_km=3, alt_baro=40000),
            record("ground", north_km=4, alt_baro="ground"),
            record("noalt1", north_km=5, alt_baro=REMOVE),
        )
        hexes = lambda f: [c.aircraft.hex for c in filters.candidates(HOME, planes, f)]
        self.assertEqual(hexes(Filters()), ["low001", "mid001", "high01", "noalt1"])
        self.assertEqual(hexes(Filters(hide_ground=False)), ["low001", "mid001", "high01", "ground", "noalt1"])
        self.assertEqual(hexes(Filters(min_altitude_ft=1000, max_altitude_ft=30000)), ["mid001"])
        self.assertEqual(hexes(Filters(max_altitude_ft=1000, hide_ground=False)), ["low001", "ground"])

    def test_hide_unknown_routes_counts_pending_as_unknown(self) -> None:
        planes = self.planes(
            record("known1", north_km=1, flight="KNOWN1"),
            record("pend01", north_km=2, flight="PEND01"),
            record("nocs01", north_km=3, flight=REMOVE),
        )
        route = routes.parse_callsign(route_doc("KNOWN1"))
        answers = {"KNOWN1": (True, route)}
        route_for = lambda cs: answers.get(cs, (False, None))
        nearby = filters.candidates(HOME, planes, Filters())
        self.assertEqual([f.aircraft.hex for f in filters.flights(nearby, route_for, Filters())],
                         ["known1", "pend01", "nocs01"])
        hidden = filters.flights(nearby, route_for, Filters(hide_unknown_routes=True))
        self.assertEqual([(f.aircraft.hex, f.route) for f in hidden], [("known1", route)])

    def test_lookups_come_from_the_rounded_circle_not_the_exact_home(self) -> None:
        # D-007: home is 5.5 km from its rounded point (10.0, 20.1); "atgrid" sits on that
        # point and "athome" 1 km north of home, so their orders differ by reference.
        lat, lon = geo.rounded(HOME)
        planes = adsb.parse_point(point(
            record("athome", north_km=1, flight="HOME1"),
            record("atgrid", lat=lat, lon=lon, flight="GRID1"),
            record("edge01", north_km=-20, flight="EDGE1"),  # outside 15 km of home, inside the request
            record("beyond", north_km=40, flight="FAR1"),
            record("nocall", north_km=2, flight=REMOVE),
            record("ground", north_km=3, flight="GND1", alt_baro="ground"),
        ))
        self.assertEqual(filters.lookup_order(HOME, planes, Filters()), ["GRID1", "HOME1", "EDGE1"])
        self.assertEqual(filters.lookup_order(HOME, planes, Filters(hide_ground=False)),
                         ["GRID1", "HOME1", "GND1", "EDGE1"])
        self.assertNotIn("edge01", [c.aircraft.hex for c in filters.candidates(HOME, planes, Filters())])

    def test_filters_are_checked(self) -> None:
        for kwargs in ({"radius_km": 0}, {"radius_km": 451}, {"min_altitude_ft": 5, "max_altitude_ft": 4}):
            with self.assertRaises(ValueError):
                Filters(**kwargs)


class PollerTests(unittest.TestCase):
    def make(self, api: FakeApi, **kwargs) -> tuple[Poller, FakeClock, list[str]]:
        clock = FakeClock()
        logged: list[str] = []
        return Poller(HOME, Filters(), get_json=api, clock=clock, out=logged.append, **kwargs), clock, logged

    def test_a_poll_publishes_flights_with_routes(self) -> None:
        api = FakeApi(point(record("a1", north_km=3, flight="FAR1"), record("a2", north_km=1, flight="NEAR1"),
                            record("a3", north_km=50, flight="AWAY1")),
                      {"NEAR1": route_doc("NEAR1", "NR1"), "FAR1": route_doc("FAR1", "FR1")})
        poll, clock, _ = self.make(api)
        self.assertEqual(poll.poll_once(), poller.POLL_SECONDS)
        snap = poll.snapshot()
        self.assertEqual([(f.aircraft.hex, f.route.flight_number) for f in snap.flights], [("a2", "NR1"), ("a1", "FR1")])
        self.assertEqual((snap.fetched_at, snap.last_error, snap.route_error), (clock.now, None, None))
        self.assertEqual([u.rsplit("/", 1)[1] for u in api.route_urls()], ["NEAR1", "FAR1"])  # never AWAY1
        self.assertIsInstance(snap.flights, tuple)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            snap.last_error = "x"  # type: ignore[misc]

    def test_no_request_carries_the_exact_location(self) -> None:
        # Through the real get_json: every URL, header, and body that reaches urlopen.
        api = FakeApi(point(record("a1", north_km=1)), {"TST123": route_doc()})
        sent = []

        def urlopen(request, timeout):
            sent.append(request)
            import json
            return FakeResponse(json.dumps(api(request.full_url)).encode())

        with mock.patch("urllib.request.urlopen", urlopen):
            poll = Poller(HOME, Filters(), clock=FakeClock(), out=lambda _m: None)
            poll.poll_once()
        self.assertEqual(len(sent), 2)  # positions, then the route
        self.assertEqual(poll.snapshot().flights[0].route.flight_number, "TS123")
        for request in sent:
            exposed = [request.full_url, *(v for _k, v in request.header_items()), repr(request.data)]
            self.assertFalse([e for e in exposed for text in EXACT if text in e], request.full_url)

    def test_lookups_are_budgeted_per_poll_and_fill_in_over_polls(self) -> None:
        records = [record(f"h{n}", north_km=n + 1, flight=f"CS{n}") for n in range(6)]
        api = FakeApi(point(*records), {f"CS{n}": route_doc(f"CS{n}", f"C{n}") for n in range(6)})
        poll, _, _ = self.make(api)
        poll.poll_once()
        self.assertEqual(len(api.route_urls()), 4)
        self.assertEqual([f.route is not None for f in poll.snapshot().flights], [True] * 4 + [False] * 2)
        poll.poll_once()
        self.assertEqual(len(api.route_urls()), 6)
        self.assertTrue(all(f.route for f in poll.snapshot().flights))
        poll.poll_once()
        self.assertEqual(len(api.route_urls()), 6)  # all cached now

    def test_position_failures_keep_the_last_flights_and_back_off(self) -> None:
        api = FakeApi(point(record("a1", north_km=1)), {"TST123": route_doc()})
        poll, clock, logged = self.make(api)
        poll.poll_once()
        good_at = clock.now
        api.positions = FetchError("timed out")
        delays = []
        for _ in range(7):
            clock.now += 30
            delays.append(poll.poll_once())
        self.assertEqual(delays, [20.0, 40.0, 80.0, 160.0, 300.0, 300.0, 300.0])
        snap = poll.snapshot()
        self.assertEqual([f.aircraft.hex for f in snap.flights], ["a1"])
        self.assertEqual((snap.fetched_at, snap.last_error), (good_at, "timed out"))
        self.assertEqual(snap.age(clock.now), 210.0)
        self.assertEqual(logged, ["positions failed: timed out"])  # once, not every poll
        api.positions = point(record("a2", north_km=2, flight="TST123"))
        self.assertEqual(poll.poll_once(), poller.POLL_SECONDS)
        snap = poll.snapshot()
        self.assertEqual(([f.aircraft.hex for f in snap.flights], snap.last_error), (["a2"], None))
        self.assertEqual(logged[-1], "positions back")

    def test_a_long_outage_stays_at_the_longest_wait(self) -> None:
        api = FakeApi(FetchError("unreachable"))
        poll, _, _ = self.make(api)
        delays = {poll.poll_once() for _ in range(5000)}
        self.assertEqual(max(delays), poller.MAX_BACKOFF_SECONDS)
        self.assertEqual(poll.poll_once(), poller.MAX_BACKOFF_SECONDS)

    def test_a_cache_passed_in_is_the_one_used(self) -> None:
        cache = routes.RouteCache(clock=FakeClock())
        poll, _, _ = self.make(FakeApi(point(record("a1", north_km=1)), {"TST123": route_doc()}), cache=cache)
        self.assertIs(poll.cache, cache)
        poll.poll_once()
        self.assertTrue(cache.get("TST123")[0])

    def test_a_route_failure_keeps_the_positions(self) -> None:
        api = FakeApi(point(record("a1", north_km=1)), {"TST123": FetchError("HTTP 502")})
        poll, clock, logged = self.make(api)
        self.assertEqual(poll.poll_once(), poller.POLL_SECONDS)
        snap = poll.snapshot()
        self.assertEqual(([f.aircraft.hex for f in snap.flights], snap.flights[0].route), (["a1"], None))
        self.assertEqual((snap.last_error, snap.route_error, snap.fetched_at), (None, "HTTP 502", clock.now))
        self.assertEqual(logged, ["route lookup failed: HTTP 502"])

    def test_an_unexpected_error_does_not_end_the_thread(self) -> None:
        stop = threading.Event()
        logged: list[str] = []

        def boom(_url: str):
            raise RuntimeError("bug")

        def out(message: str) -> None:
            logged.append(message)
            stop.set()

        poll = Poller(HOME, Filters(), get_json=boom, out=out)
        thread = threading.Thread(target=poll.run, args=(stop,))
        thread.start()
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(logged, ["poll failed: RuntimeError: bug"])
        self.assertEqual(poll.snapshot().last_error, "unexpected error (RuntimeError)")

    def test_snapshot_age(self) -> None:
        self.assertIsNone(poller.Snapshot().age(5.0))
        self.assertEqual(poller.Snapshot(fetched_at=10.0).age(4.0), 0.0)


class ProbeTests(unittest.TestCase):
    def test_probe_prints_the_flights(self) -> None:
        api = FakeApi(point(record("a1", north_km=1, flight="TST123")), {"TST123": route_doc()})
        out = io.StringIO()
        with mock.patch.object(fetch, "get_json", api), contextlib.redirect_stdout(out):
            code = probe.main(["--lat", "10.04", "--lon", "20.07"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        for expected in ("TS123", "Test Air", "AAA-BBB", "B738", "N12345", "12000", "1 flight in"):
            self.assertIn(expected, text)

    def test_probe_reports_a_position_failure(self) -> None:
        out = io.StringIO()
        with mock.patch.object(fetch, "get_json", FakeApi(FetchError("timed out"))), contextlib.redirect_stdout(out):
            code = probe.main(["--lat", "10.04", "--lon", "20.07"])
        self.assertEqual(code, 1)
        self.assertIn("positions error: timed out", out.getvalue())


def flight(hex_code: str = "a1", distance_km: float = 12.0, bearing: float = 90.0, *,
           route: routes.Route | None | object = REMOVE, **fields) -> filters.Flight:
    """A flight as the poller publishes it; ``route=None`` means no known route."""

    base = dict(hex=hex_code, callsign="TST123", registration="N12345", type_code="B738",
                altitude_ft=12000, on_ground=False, ground_speed_kt=250.4, heading_deg=90.0,
                vertical_rate_fpm=-640, lat=0.0, lon=0.0, category="A3")
    base.update(fields)
    if route is REMOVE:
        route = routes.parse_callsign(route_doc())
    return filters.Flight(adsb.Aircraft(**base), route, distance_km, bearing)


def texts(ops: list[render.Op]) -> dict[int, str]:
    """Baseline -> the text on it, pieces joined by a space."""

    lines: dict[int, list[str]] = {}
    for op in sorted((o for o in ops if isinstance(o, render.Text)), key=lambda o: (o.baseline, o.x)):
        lines.setdefault(op.baseline, []).append(op.text)
    return {baseline: " ".join(parts) for baseline, parts in lines.items()}


def at(text: str, ops: list[render.Op]) -> render.Text:
    return next(o for o in ops if isinstance(o, render.Text) and o.text == text)


# 2026-12-26 15:42 UTC, a Saturday.
WALL = datetime(2026, 12, 26, 15, 42, tzinfo=timezone.utc).timestamp()


class RenderTests(unittest.TestCase):
    def assert_fits(self, ops: list[render.Op], width: int = 64, height: int = 64) -> None:
        for op in ops:
            if isinstance(op, render.Rect):
                self.assertTrue(0 <= op.x0 <= op.x1 < width and 0 <= op.y0 <= op.y1 < height, op)
                continue
            self.assertGreaterEqual(op.x, 0, op)
            self.assertLessEqual(op.x + len(op.text) * render.CHAR_WIDTH[op.font], width, op)
            # rgbmatrix's DrawGlyph puts rows baseline - ascent .. baseline + descent - 1.
            self.assertGreaterEqual(op.baseline - render.ASCENT[op.font], 0, op)
            self.assertLessEqual(op.baseline + render.DESCENT[op.font] - 1, height - 1, op)
            for char in op.text:
                self.assertTrue(char in render.SYMBOLS or (char.isascii() and char.isprintable()), op)
                self.assertFalse(char.islower(), op)

    def test_card_reads_top_to_bottom(self) -> None:
        ops = render.card(flight(), 2, 5, 5.0, 5.0)
        self.assertEqual(texts(ops), {
            7: "TS123", 6: "2/5", 16: "AAA\u2192BBB", 24: "TEST AIR", 31: "B738 N12345",
            38: "12000FT \u2193640", 45: "250KT 90\u00b0", 52: "6.5NM E",
        })
        self.assertEqual(at("TS123", ops).font, render.MEDIUM)
        self.assertEqual(at("TS123", ops).color, render.YELLOW)
        self.assertEqual(at("2/5", ops).x + 3 * render.CHAR_WIDTH[render.SMALL], 64)  # right edge
        self.assertEqual(at("\u2193640", ops).color, render.ORANGE)
        self.assertEqual(at("B738 N12345", ops).color, render.PINK)
        self.assert_fits(ops)

    def test_card_fallbacks(self) -> None:
        no_route = texts(render.card(flight(route=None), 1, 1, 1, 5))
        self.assertEqual((no_route[7], no_route[16]), ("TST123", "---"))
        self.assertNotIn(24, no_route)  # no airline line
        self.assertEqual(texts(render.card(flight(route=None, callsign=None), 1, 1, 1, 5))[7], "N12345")
        self.assertEqual(texts(render.card(flight(route=None, callsign=None, registration=None), 1, 1, 1, 5))[7], "a1".upper())
        half = routes.Route("TS9", None, None, routes.Airport("BBB", None, None, None))
        self.assertEqual(texts(render.card(flight(route=half), 1, 1, 1, 5))[16], "?\u2192BBB")
        self.assertEqual(texts(render.card(flight(route=routes.Route("TS9", "X", None, None)), 1, 1, 1, 5))[16], "---")
        ground = texts(render.card(flight(on_ground=True, altitude_ft=None, vertical_rate_fpm=None), 1, 1, 1, 5))
        self.assertEqual(ground[38], "GROUND")
        self.assertNotIn(38, texts(render.card(flight(altitude_ft=None), 1, 1, 1, 5)))
        self.assertEqual(texts(render.card(flight(vertical_rate_fpm=249), 1, 1, 1, 5))[38], "12000FT")
        climb = render.card(flight(vertical_rate_fpm=1800), 1, 1, 1, 5)
        self.assertEqual(at("\u21911800", climb).color, render.GREEN)
        self.assertEqual(texts(render.card(flight(ground_speed_kt=None), 1, 1, 1, 5))[45], "90\u00b0")
        self.assertNotIn(45, texts(render.card(flight(ground_speed_kt=None, heading_deg=None), 1, 1, 1, 5)))
        self.assertNotIn(31, texts(render.card(flight(type_code=None, registration=None), 1, 1, 1, 5)))
        bare = render.card(flight(route=None, callsign=None, registration=None, type_code=None, altitude_ft=None,
                                  ground_speed_kt=None, heading_deg=None, vertical_rate_fpm=None), 1, 1, 1, 5)
        self.assertFalse([o for o in bare if isinstance(o, render.Text) and "NONE" in o.text])

    def test_every_screen_fits_the_panel(self) -> None:
        long_route = routes.Route("LONGNUMBER", "Compagnie Aérienne Très Longue Internationale",
                                  routes.Airport(None, "KLONG", None, None), routes.Airport(None, "EGLLX", None, None))
        long = flight("ffffff", 449.0, 337.0, route=long_route, callsign="ABCDEFGH", registration="N123456789",
                      type_code="A388XXXXXX", altitude_ft=51000, vertical_rate_fpm=-12000, ground_speed_kt=1234.0)
        screens = [
            render.card(flight(), 1, 1, 5, 5), render.card(long, 10, 10, 5, 5), render.card(long, 9, 10, 0, 5),
            render.quiet(WALL, 450.0, timezone.utc), render.quiet(WALL - 6 * 3600, 1.0, timezone.utc),
            render.offline(None, None, WALL, timezone.utc), render.connecting(),
            render.offline(10 ** 7, "positions answer has no aircraft list and much more after it", WALL, timezone.utc),
            render.card(flight(altitude_ft=10 ** 12, vertical_rate_fpm=3000), 1, 1, 5, 5),  # garbage in
        ]
        for ops in screens:
            self.assert_fits(ops)
        self.assertEqual(texts(render.card(long, 10, 10, 5, 5))[24], "COMPAGNIE AERIE")  # cut, accent dropped

    def test_the_symbols_are_in_both_small_fonts(self) -> None:
        fonts = ROOT / "rpi-rgb-led-matrix" / "fonts"
        if not (fonts / "4x6.bdf").is_file():
            self.skipTest("the upstream checkout with its fonts is not here")
        for name in ("4x6.bdf", "5x8.bdf"):
            encodings = {line.split()[1] for line in (fonts / name).read_text(errors="replace").splitlines()
                         if line.startswith("ENCODING ")}
            self.assertEqual({str(ord(s)) for s in render.SYMBOLS} - encodings, set(), name)

    def test_panel_text(self) -> None:
        self.assertEqual(render.panel_text("Aérolíneas \u2191 x\u00b0"), "AEROLINEAS \u2191 X\u00b0")
        self.assertEqual(render.panel_text("A\u2708B\tC"), "ABC")

    def test_time_bar_shrinks(self) -> None:
        def bar(remaining: float) -> list[render.Rect]:
            return [o for o in render.card(flight(), 1, 1, remaining, 10.0) if isinstance(o, render.Rect)]

        self.assertEqual([(r.x0, r.x1, r.y0) for r in bar(10.0)], [(1, 62, 61)])
        self.assertEqual([(r.x0, r.x1) for r in bar(5.0)], [(1, 31)])
        self.assertEqual(bar(0.0), [])
        self.assertEqual(bar(-1.0), [])

    def test_quiet_clock(self) -> None:
        ops = render.quiet(WALL, 15.0, timezone.utc)
        self.assertEqual(texts(ops), {24: "3:42 PM", 38: "SAT DEC 26", 50: "NO FLIGHTS", 58: "WITHIN 8.1NM"})
        self.assertEqual(at("3:42", ops).font, render.BIG)
        denver = texts(render.quiet(WALL, 15.0, ZoneInfo("America/Denver")))
        self.assertEqual(denver[24], "8:42 AM")
        self.assertEqual(texts(render.quiet(WALL, 300.0, timezone.utc))[58], "WITHIN 162NM")

    def test_offline_and_connecting(self) -> None:
        ops = render.offline(185.0, "timed out", WALL, timezone.utc)
        self.assertEqual(texts(ops), {12: "OFFLINE", 22: "DATA 3M OLD", 33: "TIMED OUT", 56: "3:42 PM"})
        self.assertEqual(at("OFFLINE", ops).color, render.RED)
        self.assertEqual(texts(render.offline(None, None, WALL, timezone.utc)),
                         {12: "OFFLINE", 22: "NO DATA YET", 56: "3:42 PM"})
        wrapped = texts(render.offline(5.0, "one two three four five six seven eight nine ten", WALL, timezone.utc))
        self.assertEqual((wrapped[33], wrapped[40], wrapped[47]), ("ONE TWO THREE", "FOUR FIVE SIX", "SEVEN EIGHT NINE"))
        self.assertEqual(len([o for o in render.offline(5.0, "one two three four five six seven eight nine ten",
                                                         WALL, timezone.utc) if isinstance(o, render.Text)]), 6)
        refused = texts(render.offline(None, "unreachable ([Errno 61] Connection refused)", WALL, timezone.utc))
        self.assertEqual((refused[33], refused[40], refused[47]), ("UNREACHABLE", "CONNECTION", "REFUSED"))
        self.assertEqual(texts(render.connecting()), {28: "FLIGHTS", 38: "CONNECTING..."})


class UnitsTests(unittest.TestCase):
    # M3 plan.md criterion 4 (D-014).
    def test_each_unit_on_the_card_and_clock(self) -> None:
        card = {units: texts(render.card(flight(vertical_rate_fpm=-640), 1, 1, 5, 5, units=units))
                for units in render.UNITS}
        self.assertEqual([card[u][38] for u in render.UNITS], ["12000FT \u2193640", "12000FT \u2193640", "3658M \u21933.3"])
        self.assertEqual([card[u][45] for u in render.UNITS], ["250KT 90\u00b0", "288MPH 90\u00b0", "464KM/H 90\u00b0"])
        self.assertEqual([card[u][52] for u in render.UNITS], ["6.5NM E", "7.5MI E", "12KM E"])
        self.assertEqual([texts(render.quiet(WALL, 15.0, timezone.utc, units=u))[58] for u in render.UNITS],
                         ["WITHIN 8.1NM", "WITHIN 9.3MI", "WITHIN 15KM"])
        self.assertEqual(render.card(flight(), 1, 1, 5, 5), render.card(flight(), 1, 1, 5, 5, units="aviation"))

    def test_every_unit_fits_the_panel(self) -> None:
        fits = RenderTests("test_every_screen_fits_the_panel").assert_fits
        for units in render.UNITS:
            for plane in (flight(altitude_ft=51000, vertical_rate_fpm=-12000, ground_speed_kt=1234.0, heading_deg=359.6),
                          flight(altitude_ft=10 ** 12, vertical_rate_fpm=10 ** 6), flight(vertical_rate_fpm=249)):
                with self.subTest(units=units, plane=plane.aircraft):
                    fits(render.card(plane, 10, 10, 5, 5, units=units))
            fits(render.quiet(WALL, 450.0, timezone.utc, units=units))
        self.assertEqual(texts(render.card(flight(altitude_ft=51000, vertical_rate_fpm=-12000), 1, 1, 5, 5,
                                           units="metric"))[38], "15545M \u219361")

    def test_level_flight_has_no_rate_in_any_unit(self) -> None:
        for units in render.UNITS:
            self.assertEqual(render.climb_text(249, units), "")
            self.assertEqual(render.climb_text(-249, units), "")

    def test_set_home_screen(self) -> None:
        ops = render.no_home()
        self.assertEqual(texts(ops), {22: "FLIGHTS", 36: "SET HOME", 46: "ON THE PHONE"})
        RenderTests("test_every_screen_fits_the_panel").assert_fits(ops)


class DisplayTests(unittest.TestCase):
    def make(self, **kwargs) -> display.Display:
        options = dict(max_flights=2, display_seconds=5, radius_km=15.0, zone=timezone.utc)
        options.update(kwargs)
        return display.Display(**options)

    @staticmethod
    def title(ops: list[render.Op]) -> tuple[str, str]:
        lines = texts(ops)
        return lines[7], lines[6]

    def test_screen_choice(self) -> None:
        screen = self.make()
        self.assertEqual(texts(screen.frame(Snapshot(), 0.0, WALL))[38], "CONNECTING...")
        self.assertEqual(texts(screen.frame(Snapshot(last_error="timed out"), 0.0, WALL))[22], "NO DATA YET")
        fresh = Snapshot((flight(),), fetched_at=100.0)
        self.assertEqual(self.title(screen.frame(fresh, 160.0, WALL))[0], "TS123")  # 60 s old: still live
        stuck = texts(screen.frame(fresh, 160.5, WALL))  # no error, just old: a stuck read
        self.assertEqual((stuck[12], stuck[22]), ("OFFLINE", "DATA 1M OLD"))
        failing = texts(screen.frame(dataclasses.replace(fresh, last_error="HTTP 503"), 400.0, WALL))
        self.assertEqual((failing[22], failing[33]), ("DATA 5M OLD", "HTTP 503"))
        route_trouble = Snapshot((flight(),), fetched_at=100.0, route_error="HTTP 502")
        self.assertEqual(self.title(screen.frame(route_trouble, 101.0, WALL))[0], "TS123")
        self.assertEqual(texts(screen.frame(Snapshot((), fetched_at=100.0), 101.0, WALL))[50], "NO FLIGHTS")

    def test_cards_take_turns_nearest_first(self) -> None:
        screen = self.make()
        snap = Snapshot((flight("a", 1, route=None, callsign="A1"), flight("b", 2, route=None, callsign="B2"),
                         flight("c", 3, route=None, callsign="C3")), fetched_at=0.0)
        seen = [self.title(screen.frame(snap, t, WALL)) for t in (0.0, 4.9, 5.0, 9.9, 10.0, 15.0)]
        self.assertEqual(seen, [("A1", "1/2"), ("A1", "1/2"), ("B2", "2/2"), ("B2", "2/2"), ("A1", "1/2"), ("B2", "2/2")])
        bar = [o for o in screen.frame(snap, 17.5, WALL) if isinstance(o, render.Rect)]
        self.assertEqual(bar[0].x1, 31)  # half the card's time left

    def test_a_card_follows_the_latest_snapshot(self) -> None:
        screen = self.make()
        screen.frame(Snapshot((flight("a", 1), flight("b", 2)), fetched_at=0.0), 0.0, WALL)
        moved = Snapshot((flight("a", 1, altitude_ft=13000), flight("b", 2)), fetched_at=2.0)
        self.assertEqual(texts(screen.frame(moved, 2.0, WALL))[38], "13000FT \u2193640")

    def test_a_flight_that_leaves_is_skipped_at_once(self) -> None:
        screen = self.make(max_flights=3)
        a, b, c = (flight(h, n, route=None, callsign=h.upper() + "1") for n, h in enumerate("abc", 1))
        screen.frame(Snapshot((a, b, c), fetched_at=0.0), 0.0, WALL)
        self.assertEqual(self.title(screen.frame(Snapshot((a, b, c), fetched_at=0.0), 5.0, WALL)), ("B1", "2/3"))
        # b leaves at 6 s: c moved into its place and gets a whole card's time.
        self.assertEqual(self.title(screen.frame(Snapshot((a, c), fetched_at=6.0), 6.0, WALL)), ("C1", "2/2"))
        self.assertEqual(self.title(screen.frame(Snapshot((a, c), fetched_at=6.0), 10.9, WALL)), ("C1", "2/2"))
        # The last one leaves: back to the nearest.
        self.assertEqual(self.title(screen.frame(Snapshot((a,), fetched_at=11.0), 11.0, WALL)), ("A1", "1/1"))

    def test_a_new_rotation_starts_with_the_nearest(self) -> None:
        screen = self.make()
        snap = Snapshot((flight("a", 1, route=None, callsign="A1"), flight("b", 2, route=None, callsign="B2")), fetched_at=0.0)
        screen.frame(snap, 0.0, WALL)
        self.assertEqual(self.title(screen.frame(snap, 5.0, WALL))[0], "B2")
        screen.frame(Snapshot((), fetched_at=6.0), 6.0, WALL)  # quiet in between
        self.assertEqual(self.title(screen.frame(dataclasses.replace(snap, fetched_at=7.0), 7.0, WALL))[0], "A1")

    def test_a_repeated_hex_counts_once(self) -> None:
        screen = self.make(max_flights=5)
        a, b = flight("a", 1, route=None, callsign="A1"), flight("b", 2, route=None, callsign="B2")
        snap = Snapshot((a, dataclasses.replace(a, distance_km=1.1), b), fetched_at=0.0)
        self.assertEqual([self.title(screen.frame(snap, t, WALL)) for t in (0.0, 5.0, 10.0)],
                         [("A1", "1/2"), ("B2", "2/2"), ("A1", "1/2")])

    def test_units_reach_the_card_and_clock(self) -> None:
        metric = self.make(units="metric")
        self.assertEqual(texts(metric.frame(Snapshot((flight(),), fetched_at=0.0), 0.0, WALL))[52], "12KM E")
        self.assertEqual(texts(metric.frame(Snapshot((), fetched_at=0.0), 0.0, WALL))[58], "WITHIN 15KM")
        with self.assertRaises(ValueError):
            self.make(units="furlongs")

    def test_the_screen_rule(self) -> None:
        self.assertEqual(display.screen(Snapshot(), 0.0), "connecting")
        self.assertEqual(display.screen(Snapshot(last_error="timed out"), 0.0), "offline")
        self.assertEqual(display.screen(Snapshot((flight(),), fetched_at=0.0), 60.0), "card")
        self.assertEqual(display.screen(Snapshot((flight(),), fetched_at=0.0), 60.5), "offline")
        self.assertEqual(display.screen(Snapshot((), fetched_at=0.0), 1.0), "quiet")

    def test_bad_settings_are_refused(self) -> None:
        for kwargs in ({"max_flights": 0}, {"display_seconds": 0}):
            with self.assertRaises(ValueError):
                self.make(**kwargs)


class FlagTests(unittest.TestCase):
    def test_the_launch_flags(self) -> None:
        # plan.md criterion 1 (D-008, D-010).
        specs = {p.name: p for p in application_parameters("flight_tracker")}
        summary = {name: (p.cli_flag, p.kind, p.default, p.minimum, p.maximum, p.choices) for name, p in specs.items()}
        self.assertEqual(summary, {
            "radius_km": ("--radius-km", "float", 15.0, 1.0, 450.0, ()),
            "min_altitude_ft": ("--min-altitude-ft", "int", 0, 0, 60000, ()),
            "max_altitude_ft": ("--max-altitude-ft", "int", 60000, 0, 60000, ()),
            "show_ground": ("--show-ground", "bool", False, None, None, ()),
            "hide_unknown_routes": ("--hide-unknown-routes", "bool", False, None, None, ()),
            "max_flights": ("--max-flights", "int", 5, 1, 10, ()),
            "display_seconds": ("--display-seconds", "int", 5, None, None, (3, 5, 10, 20)),
            "units": ("--units", "enum", "aviation", None, None, ("aviation", "imperial", "metric")),
            "time_zone": (NETWORK_TIME_ZONE.cli_flag, "enum", NETWORK_TIME_ZONE.default, None, None, NETWORK_TIME_ZONE.choices),
        })
        self.assertIs(specs["time_zone"], NETWORK_TIME_ZONE)
        self.assertLessEqual(specs["radius_km"].maximum, filters.MAX_RADIUS_KM)
        self.assertEqual(specs["units"].choices, render.UNITS)
        self.assertNotIn("lat", specs)  # D-013: never a launch parameter

    def test_registered_with_the_private_home_file(self) -> None:
        # M3 plan.md criteria 1 and 2 (D-013, D-015).
        from matrix_controller.registry import build_default_registry

        spec = build_default_registry(ROOT).get("flight_tracker")
        self.assertEqual(spec.display_name, "Flight Tracker")
        self.assertTrue(spec.supports_live_control)
        self.assertEqual(spec.script_path, ROOT / "my_programs" / "flight_tracker" / "main.py")
        (home_file,) = spec.program_files
        self.assertEqual((home_file.name, home_file.private), ("home", True))
        self.assertEqual(home_file.default_path, ft_home.DEFAULT_PATH)
        self.assertEqual(tuple(field["key"] for field in home_file.fields), ft_home.FIELDS)
        self.assertEqual({field["kind"] for field in home_file.fields}, {"decimal"})
        self.assertEqual([(f["minimum"], f["maximum"]) for f in home_file.fields], [(-90, 90), (-180, 180)])
        argv = spec.build_argv("/fixed/python", spec.validate_parameters({}), {})
        self.assertFalse([arg for arg in argv if arg in ("--lat", "--lon")])
        self.assertIn("--units", argv)


class HomeFileTests(unittest.TestCase):
    def test_parse(self) -> None:
        self.assertIsNone(ft_home.parse_home({"latitude": None, "longitude": None}))
        self.assertEqual(ft_home.parse_home({"latitude": 10.04, "longitude": -20}), (10.04, -20.0))
        for document, message in (
            ({"latitude": 91, "longitude": 0}, "latitude must be between -90 and 90"),
            ({"latitude": 0, "longitude": -180.5}, "longitude must be between -180 and 180"),
            ({"latitude": 10, "longitude": None}, "set both latitude and longitude, or neither"),
            ({"latitude": True, "longitude": 0}, "latitude must be a number"),
            ({"latitude": "10", "longitude": 0}, "latitude must be a number"),
            ({"latitude": float("nan"), "longitude": 0}, "latitude must be a number"),
            ({"latitude": 0}, "home must hold latitude and longitude only"),
            ({"latitude": 0, "longitude": 0, "name": "x"}, "home must hold latitude and longitude only"),
            ([0, 0], "home must hold latitude and longitude only"),
        ):
            with self.subTest(document=document), self.assertRaisesRegex(ValueError, message):
                ft_home.parse_home(document)

    def test_the_tracked_default_holds_no_location(self) -> None:
        self.assertEqual(json.loads(ft_home.DEFAULT_PATH.read_text()), {"latitude": None, "longitude": None})
        self.assertIsNone(ft_home.read_home(None))

    def test_the_launch_variable_wins_over_the_tracked_file(self) -> None:
        self.assertEqual(ft_home.read_home('{"latitude":10.04,"longitude":20.07}'), (10.04, 20.07))
        with self.assertRaises(ValueError):
            ft_home.read_home("{")

    def test_geo_uses_the_same_check(self) -> None:
        with self.assertRaisesRegex(ValueError, "latitude must be between -90 and 90"):
            Home(95, 0)


class LiveTests(unittest.TestCase):
    """M3 plan.md criterion 5 (D-015, D-016)."""

    def view(self, snapshot, **options):
        settings = dict(home=HOME, radius_km=15.0, max_flights=2, units="aviation")
        settings.update(options)
        return live.phone_view(snapshot, 10.0, **settings)

    def test_rows_marks_and_offsets(self) -> None:
        planes = (flight("a1", 3.0, 90.0), flight("b2", 7.5, 180.0, route=None, callsign=None),
                  flight("a1", 9.0, 0.0), flight("c3", 15.0, 315.0, on_ground=True, altitude_ft=None))
        state = self.view(Snapshot(planes, fetched_at=4.0, route_error="timed out"))
        self.assertEqual((state["screen"], state["age"], state["count"], state["route_error"]), ("card", 6.0, 3, "timed out"))
        self.assertEqual(state["rings"], ["4.0NM", "8.1NM"])
        first, second, ground = state["flights"]  # the repeated hex is one row, at its nearest (D-009)
        self.assertEqual(first, {
            "hex": "a1", "title": "TS123", "airline": "Test Air", "route": "AAA\u2192BBB", "aircraft": "B738 N12345",
            "altitude": "12000FT", "climb": "\u2193640", "speed": "250KT", "track": "90\u00b0", "heading": 90.0,
            "distance": "1.6NM E", "turns": True, "x": 0.2, "y": 0.0,
        })
        self.assertEqual((second["title"], second["route"], second["airline"], second["turns"]), ("N12345", None, None, True))
        self.assertEqual((second["x"], second["y"]), (0.0, -0.5))
        self.assertEqual((ground["altitude"], ground["climb"], ground["turns"], ground["x"], ground["y"]),
                         ("GROUND", None, False, -0.7071, 0.7071))
        no_altitude = self.view(Snapshot((flight(altitude_ft=None, vertical_rate_fpm=1800),), fetched_at=4.0))
        self.assertEqual((no_altitude["flights"][0]["altitude"], no_altitude["flights"][0]["climb"]), (None, None))

    def test_the_request_circle_and_home_offset(self) -> None:
        state = self.view(Snapshot((), fetched_at=10.0))
        self.assertEqual(state["screen"], "quiet")
        self.assertEqual(state["circle"], {"lat": 10.0, "lon": 20.1, "radius_km": 24.076})  # 13 nm
        east, north = state["home_km"]["east"], state["home_km"]["north"]
        self.assertAlmostEqual(north, 0.04 * KM_PER_DEGREE, delta=0.01)
        self.assertAlmostEqual(east, -0.03 * KM_PER_DEGREE * 0.98468, delta=0.02)

    def test_no_coordinates_of_home_or_aircraft(self) -> None:
        state = self.view(Snapshot((flight(lat=10.123456, lon=20.654321),), fetched_at=10.0))
        text = json.dumps(state)
        for exact in (*EXACT, "10.123456", "20.654321"):
            self.assertNotIn(exact, text)
        self.assertEqual(set(state["flights"][0]) & {"lat", "lon"}, set())

    def test_at_most_twenty_rows_and_units(self) -> None:
        many = tuple(flight(f"h{i}", float(i)) for i in range(30))
        state = self.view(Snapshot(many, fetched_at=10.0), units="metric")
        self.assertEqual((len(state["flights"]), state["count"]), (live.PHONE_ROWS, 30))
        self.assertEqual(state["flights"][5]["distance"], "5.0KM E")
        self.assertEqual(state["rings"], ["7.5KM", "15KM"])

    def test_no_home_and_offline(self) -> None:
        state = self.view(None, home=None)
        self.assertEqual((state["screen"], state["flights"], state["circle"], state["home_km"]),
                         ("no_home", [], None, None))
        offline = self.view(Snapshot((flight(),), fetched_at=-100.0, last_error="timed out"))
        self.assertEqual((offline["screen"], offline["last_error"], offline["age"]), ("offline", "timed out", 110.0))

    def test_the_run_answers_only_snapshot(self) -> None:
        from matrix_controller.runtime_transport import RuntimeControlError

        control = live.LiveControl(lambda: {"screen": "no_home"}, run_id="r1")
        self.assertEqual(control.apply("snapshot", None), {
            "protocol_version": 1, "run_id": "r1", "visualization_id": "flight_tracker", "revision": 0,
            "connected": True, "state": {"screen": "no_home"},
        })
        for operation in ("stats", "command"):
            with self.subTest(operation=operation), self.assertRaises(RuntimeControlError):
                control.apply(operation, {})


class FakeCanvas:
    def __init__(self, events: list) -> None:
        self.events = events
        self.handlers: list = []  # SIGTERM's handler at each Clear

    def Clear(self) -> None:
        self.events.append(("clear",))
        self.handlers.append(signal.getsignal(signal.SIGTERM))

    def SetPixel(self, x, y, r, g, b) -> None:
        self.events.append(("pixel", x, y))


def fake_rgbmatrix(events: list) -> dict[str, types.ModuleType]:
    """Enough of the binding for main.py, recording what it is asked to do."""

    graphics = types.ModuleType("rgbmatrix.graphics")

    class Font:
        def LoadFont(self, path: str) -> None:
            events.append(("font", Path(path).name))

    graphics.Font = Font
    graphics.Color = lambda r, g, b: (r, g, b)
    graphics.DrawText = lambda canvas, font, x, y, color, text: events.append(("text", text))

    class RGBMatrix:
        width = height = 64

        def __init__(self, options) -> None:
            events.append(("matrix",))

        def CreateFrameCanvas(self) -> FakeCanvas:
            canvas = FakeCanvas(events)
            events.append(("canvas", canvas))
            return canvas

        def SwapOnVSync(self, canvas) -> FakeCanvas:
            events.append(("swap",))
            return canvas

    module = types.ModuleType("rgbmatrix")
    module.RGBMatrix, module.RGBMatrixOptions, module.graphics = RGBMatrix, types.SimpleNamespace, graphics
    return {"rgbmatrix": module, "rgbmatrix.graphics": graphics}


class MainTests(unittest.TestCase):
    ARGV = ["main.py", "--lat", "10.04", "--lon", "20.07"]

    def run_main(self, *extra: str, frames: int = 3, argv: list | None = None, environ: dict | None = None,
                 runtime=None, before_exit=None):
        events: list = []
        made: dict = {}

        class FakePoller:
            def __init__(self, home, chosen) -> None:
                made.update(home=home, filters=chosen, stop=None)

            def snapshot(self) -> Snapshot:
                return Snapshot((flight(),), fetched_at=ft_main.time.monotonic())

            def run(self, stop: threading.Event) -> None:
                made["stop"] = stop
                stop.wait()

        def sleep(_seconds: float) -> None:
            events.append(("sleep",))
            if events.count(("sleep",)) == frames:
                if before_exit is not None:
                    before_exit()
                handler = signal.getsignal(signal.SIGTERM)
                self.assertIs(handler, ft_main._request_exit)
                handler(signal.SIGTERM, None)  # what the supervisor's SIGTERM does

        class FakeRuntime:
            @staticmethod
            def from_environment():
                return runtime

        before = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
        with mock.patch.dict(sys.modules, fake_rgbmatrix(events)), \
                mock.patch.object(ft_main, "Poller", FakePoller), \
                mock.patch.object(ft_main, "RuntimeControlClient", FakeRuntime), \
                mock.patch.object(ft_main.time, "sleep", sleep), \
                mock.patch.object(sys, "argv", [*(self.ARGV if argv is None else argv), *extra]), \
                mock.patch.dict(ft_main.os.environ, environ or {}), \
                contextlib.redirect_stdout(io.StringIO()):
            if environ is None:
                ft_main.os.environ.pop(ft_main.PROGRAM_CONFIG_ENVIRONMENT, None)
            code = ft_main.main()
        self.assertEqual({s: signal.getsignal(s) for s in before}, before)  # handlers put back
        return code, events, made

    def test_draws_cards_then_sigterm_clears_the_panel(self) -> None:
        code, events, made = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(events.index(("font", "10x20.bdf")) < events.index(("matrix",)), True)  # before root goes
        self.assertIn(("text", "TS123"), events)
        self.assertEqual(events.count(("sleep",)), 3)
        self.assertEqual(events[-2:], [("clear",), ("swap",)])  # the panel is left blank
        canvas = next(e[1] for e in events if e[0] == "canvas")
        self.assertIs(canvas.handlers[0], ft_main._request_exit)  # while drawing
        self.assertEqual(canvas.handlers[-1], signal.SIG_IGN)  # a second SIGTERM can't cut the clear short
        self.assertTrue(made["stop"].is_set())
        self.assertEqual(made["filters"], Filters(15.0, None, None, True, False))
        self.assertEqual(made["home"], HOME)

    def test_flags_reach_the_filters(self) -> None:
        _code, _events, made = self.run_main("--min-altitude-ft", "1000", "--max-altitude-ft", "20000",
                                             "--show-ground", "--hide-unknown-routes", "--radius-km", "30", frames=1)
        self.assertEqual(made["filters"], Filters(30.0, 1000, 20000, False, True))

    def test_bad_flags_exit_2_before_the_panel(self) -> None:
        for extra in (["--lat", "95"], ["--min-altitude-ft", "5000", "--max-altitude-ft", "1000"],
                      ["--display-seconds", "7"], ["--max-flights", "11"], ["--radius-km", "0.5"]):
            with self.subTest(extra=extra), mock.patch.object(sys, "argv", [*self.ARGV, *extra]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                ft_main.main()
            self.assertEqual(raised.exception.code, 2)
        for argv, environ in ((["main.py", "--lon", "20.07"], {}),  # both or neither
                              (["main.py"], {ft_main.PROGRAM_CONFIG_ENVIRONMENT: '{"latitude": 91, "longitude": 0}'}),
                              (["main.py"], {ft_main.PROGRAM_CONFIG_ENVIRONMENT: "{"})):
            with self.subTest(argv=argv, environ=environ), mock.patch.object(sys, "argv", argv), \
                    mock.patch.dict(ft_main.os.environ, environ), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                ft_main.main()
            self.assertEqual(raised.exception.code, 2)

    def test_a_managed_launch_takes_home_from_the_saved_file(self) -> None:
        # M3 plan.md criterion 2: the location arrives in the environment, never in argv.
        environ = {ft_main.PROGRAM_CONFIG_ENVIRONMENT: '{"latitude":10.04,"longitude":20.07}'}
        code, _events, made = self.run_main(argv=["main.py"], environ=environ, frames=1)
        self.assertEqual((code, made["home"]), (0, HOME))
        _code, _events, made = self.run_main("--lat", "1.5", "--lon", "2.5", argv=["main.py"], environ=environ, frames=1)
        self.assertEqual(made["home"], Home(1.5, 2.5))  # a direct run's flags win

    def test_without_a_home_it_asks_for_one_and_fetches_nothing(self) -> None:
        # M3 plan.md criterion 3.
        code, events, made = self.run_main(argv=["main.py"], frames=2)
        self.assertEqual(code, 0)
        self.assertEqual(made, {})  # no Poller was made, so nothing can be fetched
        self.assertIn(("text", "SET HOME"), events)
        self.assertEqual(events[-2:], [("clear",), ("swap",)])

    def test_a_managed_run_answers_the_phone(self) -> None:
        answers: list = []
        answered = threading.Event()

        class Runtime:
            def serve(self, handler, *, stop_event) -> None:
                answers.append(handler("snapshot", None))
                answered.set()
                stop_event.wait()

        with mock.patch.dict(ft_main.os.environ, {"RGB_MATRIX_RUN_ID": "r9"}):
            code, _events, _made = self.run_main("--units", "metric", runtime=Runtime(), frames=3,
                                                 before_exit=lambda: self.assertTrue(answered.wait(5)))
        self.assertEqual(code, 0)
        (answer,) = answers
        self.assertEqual((answer["run_id"], answer["visualization_id"]), ("r9", "flight_tracker"))
        self.assertEqual((answer["state"]["screen"], answer["state"]["units"]), ("card", "metric"))
        self.assertEqual(answer["state"]["flights"][0]["title"], "TS123")

    def test_panel_draws_rects_and_text(self) -> None:
        events: list = []
        graphics = fake_rgbmatrix(events)["rgbmatrix.graphics"]
        fonts = panel.load_fonts(graphics)
        self.assertEqual(set(fonts), {render.SMALL, render.MEDIUM, render.BIG})
        panel.draw(FakeCanvas(events), [render.Rect(1, 2, 3, 2, render.DIM), render.Text(render.SMALL, 0, 6, render.WHITE, "HI")],
                   fonts, graphics)
        self.assertEqual(events[3:], [("clear",), ("pixel", 1, 2), ("pixel", 2, 2), ("pixel", 3, 2), ("text", "HI")])


class ConstantTests(unittest.TestCase):
    def test_the_planned_values(self) -> None:
        # plan.md criteria 1, 5, 6, and 9; a change here is a plan change.
        self.assertEqual(adsb.MAX_POSITION_AGE_SECONDS, 60.0)
        self.assertEqual((routes.KNOWN_SECONDS, routes.UNKNOWN_SECONDS, routes.FAILED_RETRY_SECONDS),
                         (12 * 3600.0, 3600.0, 60.0))
        self.assertEqual((routes.MAX_ENTRIES, routes.LOOKUPS_PER_POLL), (2000, 4))
        self.assertEqual((poller.POLL_SECONDS, poller.MAX_BACKOFF_SECONDS), (10.0, 300.0))
        self.assertEqual((fetch.TIMEOUT_SECONDS, fetch.MAX_BYTES), (8.0, 1024 * 1024))
        self.assertEqual(fetch.USER_AGENT, "rgb-matrix-flight-tracker")
        self.assertEqual((geo.GRID_DEGREES, geo.GRID_MARGIN_KM, geo.MAX_QUERY_NM), (0.1, 8.0, 250))
        # M2 plan.md criteria 2 and 5 (D-011, D-012).
        self.assertEqual((display.STALE_SECONDS, render.LEVEL_FPM), (60.0, 250))
        # M3 plan.md criteria 4 and 5 (D-014, D-015).
        self.assertEqual(render.UNITS, ("aviation", "imperial", "metric"))
        self.assertEqual(live.PHONE_ROWS, 20)


class PackageTests(unittest.TestCase):
    def test_no_module_shadows_the_standard_library(self) -> None:
        # probe.py runs as a script, which puts this folder first on sys.path.
        names = {p.stem for p in (ROOT / "my_programs" / "flight_tracker").glob("*.py")}
        self.assertEqual(names & set(sys.stdlib_module_names), set())


if __name__ == "__main__":
    unittest.main()
