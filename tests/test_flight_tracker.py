"""Flight Tracker's data layer without the network (flight-tracker M1, D-004 to D-006).

Every answer here is made up: adsbdb's route data may not be republished, and no
real location belongs in this repository. ``urlopen`` is replaced for the whole
module, so a test that reaches the network fails.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
from pathlib import Path
import sys
import threading
import unittest
from unittest import mock
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "my_programs"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from flight_tracker import adsb, fetch, filters, geo, poller, probe, routes
from flight_tracker.fetch import FetchError, NotFound
from flight_tracker.filters import Filters
from flight_tracker.geo import Home
from flight_tracker.poller import Poller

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


class PackageTests(unittest.TestCase):
    def test_no_module_shadows_the_standard_library(self) -> None:
        # probe.py runs as a script, which puts this folder first on sys.path.
        names = {p.stem for p in (ROOT / "my_programs" / "flight_tracker").glob("*.py")}
        self.assertEqual(names & set(sys.stdlib_module_names), set())


if __name__ == "__main__":
    unittest.main()
