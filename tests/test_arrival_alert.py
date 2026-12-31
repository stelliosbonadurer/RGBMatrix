"""The join alert's panel takeover, against the real supervisor with fake processes."""

import signal
import unittest
from unittest.mock import Mock, patch

from matrix_controller.arrival_alert import ArrivalAlert
from matrix_controller.registry import build_default_registry
from matrix_controller.supervisor import VisualizationSupervisor
from tests.test_supervisor import FakeProcessFactory

STRUCTURE = {"output_backend": "direct", "layers": [{"layer_id": "mine"}]}


class ArrivalAlertTests(unittest.TestCase):
    def setUp(self):
        factory = FakeProcessFactory()
        self.factory = factory

        def signal_group(pid, signum):
            next(p for p in factory.processes if p.pid == pid).returncode = 0 if signum == signal.SIGTERM else -signum

        self.supervisor = VisualizationSupervisor(
            build_default_registry(), process_factory=factory,
            group_signaler=signal_group, process_group_lookup=lambda pid: pid)
        self.addCleanup(self.supervisor.stop)
        self.now = 0.0
        self.watch = Mock()
        self.alert = ArrivalAlert(self.supervisor, self.watch, out=lambda line: None, clock=lambda: self.now)
        self.alert._stop = Mock(is_set=lambda: False, wait=self.tick)
        self.during = lambda: None  # what happens while the card is up
        self.polls = 0
        self.launches = []
        start = self.supervisor.start
        def record(program, parameters=None, **options):
            launched = start(program, parameters, **options)
            self.launches.append((program, launched.parameters, options.get("structure")))
            return launched
        self.supervisor.start = record
        self.supervisor.runtime_snapshot = self.snapshot

    def tick(self, seconds):
        self.now += seconds
        return False

    def snapshot(self, run_id=None):
        if self.supervisor.status()["visualization_id"] == "fft":
            return {"ok": True, "snapshot": {"structure": {**STRUCTURE, "schema_version": 1, "analyzers": [], "capabilities": {}}}}
        self.polls += 1
        if self.polls == 2:
            self.during()
        return {"state": {"alert": "192.0.2.3" if self.polls in (2, 3) else None, "alerts_waiting": 0}}

    def programs(self):
        return [launch[0] for launch in self.launches]

    def test_fft_comes_back_with_its_options_and_live_layers(self):
        self.supervisor.start("fft", {"audio_source": "bluetooth"})
        self.alert.show(50.0)
        self.assertEqual(self.programs(), ["fft", "network_watcher", "fft"])
        self.assertEqual(self.launches[2][1], self.launches[0][1])
        self.assertEqual(self.launches[2][2], STRUCTURE)
        self.assertEqual([call.args[0] for call in self.watch.show_arrivals_since.call_args_list], [50.0, None])

    def test_the_displays_shared_colors_come_back_too(self):
        colored = {**STRUCTURE, "colors": {"theme": "warm"}}
        with patch.dict(STRUCTURE, colored):
            self.supervisor.start("fft", {})
            self.alert.show(50.0)
        self.assertEqual(self.launches[2][2], colored)

    def test_an_idle_panel_goes_back_to_idle(self):
        self.alert.show(50.0)
        self.assertEqual(self.programs(), ["network_watcher"])
        self.assertEqual(self.supervisor.status()["state"], "idle")

    def test_a_launch_or_stop_during_the_alert_wins(self):
        for change, expected in ((lambda: self.supervisor.start("system_info"), "system_info"),
                                 (self.supervisor.stop, None)):
            self.supervisor.start("sorts")
            self.polls, self.during = 0, change
            self.alert.show(50.0)
            self.assertEqual(self.supervisor.status()["visualization_id"], expected)

    def test_a_crashed_or_silent_display_still_puts_the_program_back(self):
        def crash():
            self.factory.processes[-1].returncode = 1
        for change in (crash, lambda: setattr(self, "polls", 10)):
            self.supervisor.start("sorts")
            self.polls, self.during = 0, change
            self.alert.show(50.0)
            self.assertEqual(self.supervisor.status()["visualization_id"], "sorts")

    def test_programs_that_show_arrivals_themselves_are_left_alone(self):
        for program, parameters in (("network_watcher", {}), ("cellular_automata", {"scan_network": True})):
            run = self.supervisor.start(program, parameters)
            self.alert.show(50.0)
            self.assertEqual(self.supervisor.status()["run_id"], run.run_id)

    def test_unreadable_fft_layers_skip_the_alert(self):
        run = self.supervisor.start("fft")
        with patch.object(self.supervisor, "runtime_snapshot", side_effect=RuntimeError("not ready")):
            self.alert.show(50.0)
        self.assertEqual(self.supervisor.status()["run_id"], run.run_id)

    def test_an_arrival_during_the_alert_does_not_start_another(self):
        self.during = lambda: self.alert.arrived(60.0)
        self.alert.show(50.0)
        self.assertIsNone(self.alert._take())

    def test_thread_handles_an_arrival_and_stops(self):
        alert = ArrivalAlert(self.supervisor, self.watch)
        alert.show = Mock(side_effect=lambda at: alert._stop.set())
        alert.start()
        alert.arrived(50.0)
        alert._thread.join(2)
        alert.stop()
        alert.show.assert_called_once_with(50.0)
        self.assertFalse(alert._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
