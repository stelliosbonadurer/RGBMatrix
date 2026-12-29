"""Panel consumers read local fixtures and never probe the network."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "my_programs"))

from network_watcher import render
from network_watcher.alerts import Alerts
from network_watcher.background import BackgroundWatch
from network_watcher.snapshot import MAX_SNAPSHOT_BYTES, SnapshotWatch, read_snapshot


class SnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "observations.json"
        self.now = 1000.0
        self.device = {"mac": "00:11:22:33:44:55", "ip": "192.0.2.3", "type": "Unknown"}
        self.state = {"count": 1, "scans": 3, "devices": [self.device], "events": [],
                      "scan_interval": 60}
        self.watch = SnapshotWatch(Alerts(2, 3, clock=lambda: self.now), path=self.path,
                                   wall=lambda: self.now, clock=lambda: self.now)

    def publish(self) -> None:
        self.path.write_text(json.dumps({"version": 1, "published_at": self.now, "state": self.state}))
        self.watch.poll_once()

    def arrival(self, at: float | None = None) -> None:
        self.state["events"].append({"kind": "joined", "mac": self.device["mac"],
                                     "at": self.now if at is None else at})
        self.state["scans"] += 1

    def texts(self) -> list[str]:
        return [op.text for op in self.watch.frame() if isinstance(op, render.Text)]

    def test_first_snapshot_is_baseline_and_new_arrival_alerts_once(self) -> None:
        self.arrival(at=900)
        self.publish()
        self.assertFalse(self.watch.alerting())
        self.now += 60
        self.arrival()
        self.publish()
        self.assertIn("NEW DEVICE", self.texts())
        self.now += 6
        self.state["events"][-1]["name"] = "new metadata"
        self.publish()
        self.assertFalse(self.watch.alerting())

    def test_a_display_opened_for_an_arrival_shows_it_but_not_older_ones(self) -> None:
        self.arrival(at=900)
        self.state["events"].append({"kind": "joined", "mac": "66:77:88:99:aa:bb", "at": 990,
                                     "ip": "192.0.2.9", "name": "New visitor"})
        self.state["arrivals_since"] = 990
        self.publish()
        self.assertIn("New visitor", self.texts())
        self.assertEqual(self.watch.alerts.waiting, 0)
        self.now += 6
        self.publish()
        self.assertFalse(self.watch.alerting())

    def test_stale_missing_disabled_and_recovered_views(self) -> None:
        self.publish()
        self.assertTrue(self.watch.view()["available"])
        self.now += 181
        self.watch.poll_once()
        self.assertFalse(self.watch.view()["available"])
        self.assertIn("UNAVAILABLE", self.texts())
        self.arrival()
        self.publish()
        self.assertTrue(self.watch.view()["available"])
        self.assertFalse(self.watch.alerting())  # no backlog after an outage
        self.path.unlink()
        self.watch.poll_once()
        self.assertIsNone(self.watch.count())
        self.state["enabled"] = False
        self.publish()
        self.assertFalse(self.watch.view()["available"])

    def test_no_file_io_or_network_work_in_frames_views_and_badges(self) -> None:
        self.publish()
        background = BackgroundWatch(popup_seconds=5, path=self.path, wall=lambda: self.now)
        background.watcher.poll_once()
        with mock.patch("network_watcher.snapshot.os.open", side_effect=AssertionError("frame opened file")), \
                mock.patch("network_watcher.discovery.Scanner", side_effect=AssertionError("duplicate scanner")), \
                mock.patch("network_watcher.history.open_history", side_effect=AssertionError("history opened")):
            for _ in range(10):
                self.watch.frame()
                self.watch.view()
                background.frame(64, 64)
                background.badge(64, 64)

    def test_background_constructor_never_starts_scanner_or_opens_history(self) -> None:
        with mock.patch("network_watcher.discovery.Scanner", side_effect=AssertionError("duplicate scanner")), \
                mock.patch("network_watcher.history.open_history", side_effect=AssertionError("history opened")):
            watch = BackgroundWatch(popup_seconds=5, path=self.path)
            self.assertIsNone(watch.frame(64, 64))
            watch.stop()

    def test_worker_polls_and_stops(self) -> None:
        done = threading.Event()
        with mock.patch.object(self.watch, "poll_once", side_effect=done.set):
            self.watch.start()
            self.assertTrue(done.wait(1))
            self.watch.stop()
        self.assertFalse(self.watch._thread.is_alive())

    def test_iphone_filter_waits_for_identification(self) -> None:
        self.watch.iphones_only = True
        self.publish()
        self.now += 60
        self.arrival()
        self.publish()
        self.assertFalse(self.watch.alerting())
        self.device["iphone"] = True
        self.publish()
        self.assertIn("NEW IPHONE", self.texts())

    def test_snapshot_count_survives_truncated_device_list(self) -> None:
        self.state["count"] = 123
        self.publish()
        self.assertIn("123", self.texts())
        self.assertEqual(self.watch.count(), 123)

    def test_arrival_omitted_by_device_list_cap_still_alerts(self) -> None:
        self.publish()
        self.now += 60
        self.state["events"].append({"kind": "joined", "mac": "66:77:88:99:aa:bb",
                                     "at": self.now, "ip": "192.0.2.9", "name": "New visitor"})
        self.publish()
        self.assertIn("New visitor", self.texts())
        self.assertIn("192.0.2.9", self.texts())

    def test_bad_or_oversized_file_is_unavailable(self) -> None:
        for contents in ("{", "[]", '{"version":2}', "x" * (MAX_SNAPSHOT_BYTES + 1)):
            self.path.write_text(contents)
            self.watch.poll_once()
            self.assertFalse(self.watch.view()["available"])
        self.publish()
        self.assertTrue(self.watch.view()["available"])

    def test_staleness_accounts_for_configured_interval(self) -> None:
        self.state["scan_interval"] = 120
        self.publish()
        self.now += 200
        self.assertEqual(read_snapshot(self.path, self.now)["scan_interval"], 120)
        self.now += 161
        self.watch.poll_once()
        self.assertFalse(self.watch.view()["available"])

    def test_test_alert_and_runtime_marking_refusal(self) -> None:
        from matrix_controller.runtime_transport import RuntimeControlError
        from network_watcher.main import _mark_iphone

        self.watch.test_alert()
        self.assertIn("TEST ALERT", self.texts())
        with self.assertRaisesRegex(RuntimeControlError, "Network activity page"):
            _mark_iphone(self.device["mac"], True)


if __name__ == "__main__":
    unittest.main()
