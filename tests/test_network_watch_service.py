"""Controller observation without any LAN traffic, subprocesses, or hardware."""

import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from matrix_controller.network_watch import NetworkWatchService
from my_programs.network_watcher.discovery import Interface, ScanResult, Sighting
from my_programs.network_watcher.history import History, open_history
from my_programs.network_watcher import names

MAC = "02:00:00:00:00:02"
INTERFACE = Interface("wlan0", "192.0.2.1", 24, "02:00:00:00:00:01")


def result():
    return ScanResult(INTERFACE, "192.0.2.0/24", 253,
                      [Sighting("192.0.2.2", MAC)], 7)


class Scanner:
    def __init__(self):
        self.calls = 0
        self.entered = threading.Event()

    def scan(self):
        self.calls += 1
        self.entered.set()
        return result()


class NetworkWatchServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def service(self, **options):
        service = NetworkWatchService(self.root, self.root / "runtime", identify=lambda ips: {},
                                      out=lambda line: None, **options)
        self.addCleanup(service.stop)
        return service

    def wait_for_scan(self, service):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if service.snapshot()["scans"] and not service.snapshot()["scanning"]:
                return
            time.sleep(.005)
        self.fail("worker did not complete its fake scan")

    def test_one_worker_independent_of_program_with_durable_marks(self):
        scanner = Scanner()
        service = self.service(scanner=scanner)
        service.start()
        service.start()
        self.wait_for_scan(service)
        self.assertEqual(scanner.calls, 1)
        state = service.snapshot()
        self.assertEqual((state["count"], state["scan_interval"], state["forget_seconds"]), (1, 60, 600))
        self.assertTrue(state["running"])
        self.assertFalse(state["stale"])
        self.assertTrue(service.mark_iphone(MAC, True))
        self.assertFalse(service.mark_iphone("missing", True))
        history = open_history(lambda line: None, str(self.root), controller_owned=True)
        self.addCleanup(history.close)
        self.assertTrue(history.load()[MAC]["marked_iphone"])
        service.stop()
        service.start()
        self.assertEqual(scanner.calls, 1)
        self.assertFalse(service.snapshot()["running"])
        self.assertFalse(service.snapshot_path.exists())

    def test_atomic_readable_snapshot_and_disabled_service(self):
        service = self.service(enabled=False, scanner=Scanner())
        service.start()
        path = service.snapshot_path
        document = json.loads(path.read_text())
        self.assertEqual(document["version"], 1)
        self.assertIsInstance(document["published_at"], float)
        self.assertFalse(document["state"]["enabled"])
        self.assertFalse(document["state"]["running"])
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o711)
        self.assertFalse(path.with_suffix(".tmp").exists())
        self.assertGreater(len(path.stem), 40)
        inode = path.stat().st_ino
        service._publish()
        self.assertNotEqual(path.stat().st_ino, inode)

    def test_fixed_cadence_recovery_and_stale_state_with_fake_clock(self):
        now = [1000.0]
        waits = []
        states = []
        scanner = Scanner()
        def scan():
            scanner.calls += 1
            now[0] += 7
            if scanner.calls == 1:
                raise OSError("temporary failure")
            return result()
        scanner.scan = scan
        service = self.service(scanner=scanner, clock=lambda: now[0], wall=lambda: now[0])
        class Stop:
            def is_set(self):
                return len(waits) >= 3
            def set(self):
                pass
            def wait(self, seconds):
                waits.append(seconds)
                states.append(service.snapshot())
                now[0] += seconds
        service._stop = Stop()
        service._running = True
        service._run()
        self.assertEqual(waits, [53, 53, 53])
        self.assertIn("temporary failure", states[0]["error"])
        self.assertTrue(states[0]["stale"])
        self.assertIsNone(states[1]["error"])
        self.assertFalse(states[1]["stale"])
        self.assertEqual(scanner.calls, 3)

    def test_bounded_stop_keeps_history_open_until_blocked_scan_finishes(self):
        entered, release = threading.Event(), threading.Event()
        scanner = Scanner()
        def scan():
            entered.set()
            release.wait(2)
            return result()
        scanner.scan = scan
        service = self.service(scanner=scanner)
        service.start()
        self.assertTrue(entered.wait(1))
        with patch("matrix_controller.network_watch.STOP_TIMEOUT", .01):
            service.stop()
        self.assertTrue(service._history.available)
        self.assertFalse(service.mark_iphone(MAC, True))
        service.start()
        release.set()
        service._thread.join(2)
        self.assertFalse(service._thread.is_alive())
        self.assertFalse(service._history.available)
        self.assertFalse(service.snapshot_path.exists())

    def test_join_alerts_are_off_until_enabled_and_the_setting_survives(self):
        joiner = Sighting("192.0.2.3", "02:00:00:00:00:03")
        def scans(service):
            found = result()
            results = [found, found, ScanResult(INTERFACE, found.network, 253, [*found.devices, joiner], 7)]
            service._watcher.scanner = Mock(scan=Mock(side_effect=results))
            waits = []
            service._stop = Mock(is_set=lambda: len(waits) >= 3, wait=lambda seconds: waits.append(seconds))
            service.on_arrival = Mock()
            service._run()
            return service.on_arrival.mock_calls
        self.assertFalse(self.service(scanner=Scanner()).snapshot()["alert_on_join"])
        self.assertEqual(scans(self.service(scanner=Scanner(), history=History(None))), [])
        self.service(scanner=Scanner()).set_alert_on_join(True)
        service = self.service(scanner=Scanner(), history=History(None))
        self.assertTrue(service.snapshot()["alert_on_join"])
        self.assertEqual(len(scans(service)), 1)
        with patch("matrix_controller.network_watch.write_bytes_atomically", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                service.set_alert_on_join(False)
        self.assertTrue(service.snapshot()["alert_on_join"])

    def test_cancel_settle_wait(self):
        service = self.service(scanner=Scanner())
        service._stop.set()
        with self.assertRaises(Exception):
            service._sleep(7)

    def test_unreadable_history_is_preserved_and_error_is_visible(self):
        history = open_history(lambda line: None, str(self.root), controller_owned=True)
        self.addCleanup(history.close)
        history.save({MAC: {"old": "data"}})
        path = self.root / "network-watcher" / "devices.json"
        original = path.read_bytes()
        with patch("my_programs.network_watcher.history.os.open", side_effect=PermissionError("denied")):
            self.assertEqual(history.load(), {})
        self.assertFalse(history.save({}))
        self.assertEqual(path.read_bytes(), original)
        service = self.service(history=history, enabled=False)
        self.assertIn("denied", service.snapshot()["persistence_error"])
        self.assertFalse(service.snapshot()["remembers"])

    def test_controller_history_does_not_chown_to_daemon(self):
        with patch("my_programs.network_watcher.history.os.geteuid", return_value=0), \
             patch("my_programs.network_watcher.history.os.fchown") as chown:
            history = open_history(lambda line: None, str(self.root), controller_owned=True)
        history.close()
        chown.assert_not_called()

    def test_failed_history_write_is_reported_then_recovers(self):
        service = self.service(scanner=Scanner())
        service.start()
        self.wait_for_scan(service)
        with patch("my_programs.network_watcher.history.os.replace", side_effect=PermissionError("read only")):
            self.assertTrue(service.mark_iphone(MAC, True))
        state = service.snapshot()
        self.assertIn("read only", state["persistence_error"])
        self.assertFalse(state["remembers"])
        self.assertTrue(service.mark_iphone(MAC, False))
        self.assertIsNone(service.snapshot()["persistence_error"])
        self.assertTrue(service.snapshot()["remembers"])

    def test_publication_failure_is_visible_and_does_not_end_scanning(self):
        service = self.service(scanner=Scanner())
        service.snapshot_path = self.root / "not-a-directory" / "snapshot.json"
        service.snapshot_path.parent.write_text("file")
        service.start()
        self.wait_for_scan(service)
        self.assertIn("could not publish", service.snapshot()["publication_error"])
        self.assertEqual(service.snapshot()["count"], 1)


class BoundedDnsTests(unittest.TestCase):
    def test_stuck_resolvers_cannot_accumulate_workers_across_scans(self):
        release = threading.Event()
        entered = []
        def lookup(ip):
            entered.append(threading.current_thread())
            release.wait(2)
            return "late"
        try:
            with patch.object(names, "DNS_WORKERS", 2), \
                 patch.object(names, "_DNS_SLOTS", threading.BoundedSemaphore(2)):
                for _ in range(5):
                    self.assertEqual(names.dns_names(["192.0.2.2", "192.0.2.3"], .01, lookup), {})
                self.assertEqual(len(entered), 2)
                self.assertTrue(all(thread.daemon for thread in entered))
                release.set()
                for thread in entered:
                    thread.join(1)
        finally:
            release.set()


if __name__ == "__main__":
    unittest.main()
