"""Hardware-free tests for the managed visualization contract."""

from __future__ import annotations

import math
import argparse
import unittest

from matrix_controller.definitions import application_parameters
from matrix_controller.registry import build_default_registry
from matrix_controller.schema import ParameterSpec, ValidationError


class RegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = build_default_registry()

    def test_initial_allowlist_is_stable_and_sorted(self) -> None:
        self.assertEqual(
            [item.visualization_id for item in self.registry.list()],
            [
                "cellular_automata",
                "fft",
                "flight_tracker",
                "graph_traversal",
                "network_watcher",
                "sorts",
                "system_info",
            ],
        )

    def test_listing_does_not_import_hardware_applications(self) -> None:
        # Merely constructing/listing the registry must work on development machines.
        # If a future definition imports either application, this test environment's
        # missing rgbmatrix binding will make the regression visible.
        listing = [item.as_public_dict() for item in self.registry.list()]
        self.assertEqual(len(listing), 7)
        by_id = {item["id"]: item for item in listing}
        self.assertEqual(by_id["system_info"]["parameters"], [])
        self.assertTrue(all(by_id[item]["parameters"] for item in by_id if item != "system_info"))

    def test_network_watcher_entry(self) -> None:
        spec = self.registry.get("network_watcher")
        self.assertTrue(spec.supports_live_control)
        self.assertEqual(
            spec.validate_parameters({}),
            {
                "pulse_seconds": 7.5,
                "alert_hold_seconds": 30,
                "alert_for": "all",
                "time_zone": "America/Denver",
            },
        )
        with self.assertRaises(ValidationError):  # the controller's config owns the cadence
            spec.validate_parameters({"scan_interval": 60})

    def test_flight_tracker_entry(self) -> None:
        # flight-tracker M3 criterion 1; the home location is a private file (D-013).
        spec = self.registry.get("flight_tracker")
        self.assertTrue(spec.supports_live_control)
        self.assertEqual(
            spec.validate_parameters({}),
            {
                "radius_km": 15.0,
                "min_altitude_ft": 0,
                "max_altitude_ft": 60000,
                "show_ground": False,
                "hide_unknown_routes": False,
                "max_flights": 5,
                "display_seconds": 5,
                "units": "aviation",
                "time_zone": "America/Denver",
            },
        )
        for bad in ({"lat": 10.0}, {"units": "furlongs"}, {"radius_km": 0.5}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                spec.validate_parameters(bad)
        self.assertEqual(spec.as_public_dict()["files"], [{"name": "home", "label": "Home location"}])

    def test_program_parameters_exclude_the_shared_matrix_settings(self) -> None:
        # web-control-refactor D-035: led_* belong to the matrix settings store.
        for spec in self.registry.list():
            with self.subTest(spec=spec.visualization_id):
                names = [item["name"] for item in spec.as_public_dict()["parameters"]]
                self.assertFalse([name for name in names if name.startswith("led_")])
                self.assertEqual(len(spec.matrix_parameters), 18)

    def test_launch_parameters_refuse_matrix_settings_by_name(self) -> None:
        for spec in self.registry.list():
            with self.subTest(spec=spec.visualization_id), self.assertRaisesRegex(
                ValidationError, "shared matrix settings.*led_brightness"
            ):
                spec.validate_parameters({"led_brightness": 50})

    def test_cellular_automata_entry_matches_the_m2_contract(self) -> None:
        # cellular-automata M2 A1 (D-013 to D-016); live control since M3 A1; the
        # saved start and the config file since M4 (D-024); Wireworld's starter since M7
        # (D-037); Langton's Ant since M8 (D-043); the 1-D rules since M9 (D-047, D-048).
        public = self.registry.get("cellular_automata").as_public_dict()
        self.assertEqual(public["name"], "Cellular automata")
        self.assertTrue(public["supports_live_control"])
        self.assertFalse(public["requires_audio"])
        self.assertEqual(public["files"], [{"name": "config", "label": "Patterns and colors"}])
        by_name = {item["name"]: item for item in public["parameters"]}
        self.assertEqual(
            list(by_name),
            [
                "automaton", "start", "pattern", "starter", "saved_pattern", "rule", "custom_rule", "cyclic_colors",
                "cyclic_threshold", "cyclic_neighborhood", "ant_rule", "ant_count", "elementary_rule", "density", "seed", "speed",
                "palette", "age_mode", "scan_network", "popup_seconds", "time_zone",
            ],
        )
        self.assertEqual(
            {name: item["default"] for name, item in by_name.items()},
            {
                "automaton": "life", "start": "random", "pattern": "classic/glider", "starter": "clock",
                "saved_pattern": "", "rule": "pattern", "custom_rule": "B3/S23", "cyclic_colors": 12,
                "cyclic_threshold": 1, "cyclic_neighborhood": "von-neumann", "ant_rule": "RL", "ant_count": 1,
                "elementary_rule": 30, "density": 30, "seed": 0,
                "speed": 10, "palette": "white", "age_mode": False, "scan_network": False,
                "popup_seconds": 5, "time_zone": "America/Denver",
            },
        )
        self.assertEqual(
            by_name["automaton"]["choices"],
            ["life", "brians-brain", "cyclic", "wireworld", "langtons-ant", "elementary"],
        )
        self.assertEqual(by_name["start"]["choices"], ["random", "one-cell", "library", "starter", "saved"])
        self.assertEqual(by_name["starter"]["choices"], ["clock", "diode", "or-gate"])
        self.assertEqual(by_name["saved_pattern"]["maximum_length"], 40)
        self.assertEqual(len(by_name["pattern"]["choices"]), 42)
        self.assertEqual(
            by_name["rule"]["choices"],
            ["pattern", "life", "highlife", "day-and-night", "seeds", "maze", "custom"],
        )
        self.assertEqual(
            by_name["palette"]["choices"],
            [
                "white", "green", "amber", "ember", "electric", "flame", "neon", "rainbow", "ocean", "sunset",
                "classic", "copper", "circuit", "mono", "heat", "aurora", "snow", "phosphor", "rose", "custom",
            ],
        )
        self.assertEqual((by_name["cyclic_colors"]["minimum"], by_name["cyclic_colors"]["maximum"]), (3, 16))
        self.assertEqual((by_name["cyclic_threshold"]["minimum"], by_name["cyclic_threshold"]["maximum"]), (1, 8))
        self.assertEqual(by_name["cyclic_neighborhood"]["choices"], ["von-neumann", "moore"])
        self.assertEqual(by_name["ant_rule"]["maximum_length"], 16)
        self.assertEqual((by_name["ant_count"]["minimum"], by_name["ant_count"]["maximum"]), (1, 16))
        self.assertEqual((by_name["elementary_rule"]["minimum"], by_name["elementary_rule"]["maximum"]), (0, 255))
        self.assertEqual((by_name["density"]["minimum"], by_name["density"]["maximum"]), (1, 99))
        self.assertEqual((by_name["seed"]["minimum"], by_name["seed"]["maximum"]), (0, 2**32 - 1))
        self.assertEqual((by_name["speed"]["minimum"], by_name["speed"]["maximum"]), (1, 30))

    def test_cellular_automata_refuses_a_bad_custom_rule(self) -> None:
        spec = self.registry.get("cellular_automata")
        for rule in ("B9/S23", "B33/S2", "life please", ""):
            with self.subTest(rule=rule), self.assertRaisesRegex(ValidationError, "custom_rule"):
                spec.validate_parameters({"rule": "custom", "custom_rule": rule})
        self.assertEqual(
            spec.validate_parameters({"rule": "custom", "custom_rule": "S23/B36"})["custom_rule"],
            "S23/B36",
        )
        for bad in ({"seed": 2**32}, {"pattern": "nope"}, {"palette": "pink"}, {"automaton": "wireworld"}):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                spec.validate_parameters(bad)

    def test_public_parameters_carry_their_cli_flags(self) -> None:
        cycles = self.registry.get("graph_traversal").parameter("allow_cycles").as_public_dict()
        self.assertEqual(cycles["cli_flag"], "--allow-cycles")
        self.assertEqual(cycles["negative_cli_flag"], "--no-cycles")
        self.assertIsNone(cycles["true_cli_value"])
        pulse = next(
            item for item in self.registry.get("fft").matrix_parameters
            if item.name == "led_no_hardware_pulse"
        ).as_public_dict()
        self.assertEqual(pulse["true_cli_value"], "1")

    def test_unknown_visualization_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValidationError, "unknown visualization"):
            self.registry.get("../../bin/sh")

    def test_unknown_parameter_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValidationError, "unknown parameters"):
            self.registry.get("fft").validate_parameters({"command": "shutdown"})

    def test_strict_parameter_types_and_ranges(self) -> None:
        fft = self.registry.get("fft")
        invalid_cases = (
            {"audio_source": 1},
            {"audio_source": "not-a-source"},
        )
        for supplied in invalid_cases:
            with self.subTest(supplied=supplied), self.assertRaises(ValidationError):
                fft.validate_parameters(supplied)

        sorts = self.registry.get("sorts")
        with self.assertRaises(ValidationError):
            sorts.validate_parameters({"delay": math.inf})

    def test_defaults_are_fresh_and_deterministic(self) -> None:
        fft = self.registry.get("fft")
        first = fft.validate_parameters({})
        second = fft.validate_parameters({})
        self.assertEqual(first, second)
        self.assertIsNot(first, second)
        first["audio_source"] = "bluetooth"
        self.assertEqual(second["audio_source"], "usb-mic")

    def test_analyzer_settings_are_the_only_fft_launch_options(self) -> None:
        # D-050: each layer's theme, gradient, and overflow live in the layer
        # structure. main.py's flags come from the same specs. fft-analysis-window
        # D-001 adds the analysis window; the analysis method joined it later.
        fft = self.registry.get("fft")
        expected = ["audio_source", "analysis_window", "analysis_method", "analysis_step",
            "window_cycles",
        ]
        self.assertEqual([parameter.name for parameter in fft.parameters], expected)
        self.assertEqual(
            [parameter.name for parameter in application_parameters("fft")], expected
        )
        for name in ("theme", "gradient", "overflow"):
            with self.subTest(name=name), self.assertRaisesRegex(
                ValidationError, f"unknown parameters: {name}"
            ):
                fft.validate_parameters({name: "ocean"})

    def test_fft_audio_source_is_public_bounded_and_defaults_to_usb(self) -> None:
        fft = self.registry.get("fft")
        source = fft.parameter("audio_source")
        self.assertEqual(source.default, "usb-mic")
        self.assertEqual(source.choices, ("usb-mic", "bluetooth"))
        values = fft.validate_parameters({"audio_source": "bluetooth"})
        argv = fft.build_argv("/fixed/python", values)
        index = argv.index("--audio-source")
        self.assertEqual(argv[index + 1], "bluetooth")
        with self.assertRaises(ValidationError):
            fft.validate_parameters({"audio_source": "phone-name"})

    def test_fft_analysis_window_is_an_integer_choice_defaulting_to_512(self) -> None:
        # fft-analysis-window D-001, D-002.
        fft = self.registry.get("fft")
        window = fft.parameter("analysis_window")
        self.assertEqual((window.kind, window.default), ("int", 512))
        self.assertEqual(window.choices, (512, 1024, 2048, 4096, 8192))
        self.assertEqual(fft.validate_parameters({})["analysis_window"], 512)
        for value in window.choices:
            with self.subTest(value=value):
                values = fft.validate_parameters({"analysis_window": value})
                argv = fft.build_argv("/fixed/python", values)
                self.assertEqual(argv[argv.index("--analysis-window") + 1], str(value))
        argv = fft.build_argv("/fixed/python", {})
        self.assertEqual(argv[argv.index("--analysis-window") + 1], "512")
        for value in (1000, 256, 16384, 0, -512, "512", True, 512.0, None):
            with self.subTest(value=value), self.assertRaisesRegex(
                ValidationError, "analysis_window"
            ):
                fft.validate_parameters({"analysis_window": value})
        public = window.as_public_dict()
        self.assertEqual(public["type"], "int")
        self.assertEqual(public["choices"], [512, 1024, 2048, 4096, 8192])
        self.assertNotIn("maximum_length", public)

    def test_fft_analysis_window_direct_cli_uses_the_same_choices(self) -> None:
        # D-009: the child's flag defaults to "not given"; a given value is checked
        # against the managed choices.
        window = next(
            parameter for parameter in application_parameters("fft")
            if parameter.name == "analysis_window"
        )
        parser = argparse.ArgumentParser(exit_on_error=False)
        window.add_to_argparse(parser, argument_default=None)
        self.assertIsNone(parser.parse_args([]).analysis_window)
        self.assertEqual(parser.parse_args(["--analysis-window", "2048"]).analysis_window, 2048)
        for raw in ("1000", "2048.0", "big"):
            with self.subTest(raw=raw), self.assertRaises(argparse.ArgumentError):
                parser.parse_args(["--analysis-window", raw])

    def test_fft_analysis_method_is_a_choice_defaulting_to_overlapping(self) -> None:
        fft = self.registry.get("fft")
        method = fft.parameter("analysis_method")
        self.assertEqual(
            (method.default, method.choices), ("overlapping", ("overlapping", "separate", "per_frequency"))
        )
        for values, expected in (({}, "overlapping"), ({"analysis_method": "separate"}, "separate")):
            argv = fft.build_argv("/fixed/python", fft.validate_parameters(values))
            self.assertEqual(argv[argv.index("--analysis-method") + 1], expected)
        with self.assertRaisesRegex(ValidationError, "analysis_method"):
            fft.validate_parameters({"analysis_method": "wavelet"})

    def test_configured_analysis_window_default_must_be_a_choice(self) -> None:
        configured = build_default_registry(parameter_defaults={"fft": {"analysis_window": 2048}})
        self.assertEqual(configured.get("fft").validate_parameters({})["analysis_window"], 2048)
        with self.assertRaisesRegex(ValidationError, "analysis_window"):
            build_default_registry(parameter_defaults={"fft": {"analysis_window": 3000}})

    def test_choices_are_checked_when_a_spec_is_defined(self) -> None:
        # A malformed code-owned manifest fails at import, not at launch.
        ParameterSpec("x", "--x", "int", 2, "Integer choices.", choices=(1, 2))
        ParameterSpec("x", "--x", "int", 2, "Plain integer.", 0, 9)
        for label, kwargs in {
            "enum without choices": {"kind": "enum", "default": "a"},
            "string enum choice": {"kind": "enum", "default": "a", "choices": ("a", 1)},
            "integer as string": {"kind": "int", "default": 1, "choices": (1, "2")},
            "boolean as integer": {"kind": "int", "default": 1, "choices": (1, True)},
            "float kind": {"kind": "float", "default": 1.0, "choices": (1.0,)},
            "bool kind": {"kind": "bool", "default": True, "choices": (True,)},
            "duplicates": {"kind": "int", "default": 1, "choices": (1, 1)},
            "default not a choice": {"kind": "int", "default": 3, "choices": (1, 2)},
            "enum default not a choice": {"kind": "enum", "default": "c", "choices": ("a", "b")},
        }.items():
            with self.subTest(label), self.assertRaises(ValueError):
                ParameterSpec("x", "--x", description="Bad.", **kwargs)

    def test_argv_is_fixed_and_never_uses_a_shell_string(self) -> None:
        sorts = self.registry.get("sorts")
        values = sorts.validate_parameters({"mode": "single", "sort": "bubble"})
        argv = sorts.build_argv("/fixed/python", values, ("sudo", "-n", "-E"))
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[:4], ["sudo", "-n", "-E", "/fixed/python"])
        self.assertIn("--sort", argv)
        self.assertIn("bubble", argv)
        self.assertNotIn("shell", " ".join(argv).lower())

    def test_complete_matrix_contract_is_public_and_builds_fixed_flags(self) -> None:
        fft = self.registry.get("fft")
        names = {parameter.name for parameter in fft.matrix_parameters}
        self.assertTrue(
            {
                "led_rows",
                "led_cols",
                "led_slowdown_gpio",
                "led_scan_mode",
                "led_pwm_lsb_nanoseconds",
                "led_show_refresh",
                "led_no_hardware_pulse",
                "led_rgb_sequence",
                "led_pixel_mapper",
                "led_row_addr_type",
                "led_multiplexing",
                "led_panel_type",
                "led_no_drop_privs",
            }.issubset(names)
        )
        matrix = fft.validate_matrix_values(None)
        matrix["led_no_hardware_pulse"] = True
        argv = fft.build_argv("/fixed/python", {}, matrix_values=matrix)
        index = argv.index("--led-no-hardware-pulse")
        self.assertEqual(argv[index + 1], "1")
        # Matrix flags come first, then the program's own (the pre-D-035 order).
        self.assertLess(argv.index("--led-rows"), argv.index("--audio-source"))

    def test_matrix_values_must_be_complete_and_valid(self) -> None:
        fft = self.registry.get("fft")
        complete = fft.validate_matrix_values(None)
        partial = dict(complete)
        del partial["led_rows"]
        cases = (
            (partial, "missing matrix settings: led_rows"),
            ({**complete, "led_extra": 1}, "unknown matrix settings: led_extra"),
            ({**complete, "led_rows": True}, "must be an integer"),
            ({**complete, "led_rows": 0}, "at least 1"),
            ({**complete, "led_brightness": 101}, "at most 100"),
        )
        for supplied, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValidationError, message):
                fft.build_argv("/fixed/python", {}, matrix_values=supplied)

    def test_argparse_adapter_uses_contract_validation(self) -> None:
        parser = argparse.ArgumentParser(exit_on_error=False)
        delay = self.registry.get("sorts").parameter("delay")
        delay.add_to_argparse(parser)
        self.assertEqual(parser.parse_args(["--delay", "0.125"]).delay, 0.125)
        with self.assertRaises(argparse.ArgumentError):
            parser.parse_args(["--delay", "99"])

    def test_graph_dependent_constraints_are_rejected_before_launch(self) -> None:
        graph = self.registry.get("graph_traversal")
        with self.assertRaisesRegex(ValidationError, "at least 11"):
            graph.validate_parameters({"n": 12, "e": 10, "connected": True})
        with self.assertRaisesRegex(ValidationError, "allow_cycles=true"):
            graph.validate_parameters(
                {
                    "directed": True,
                    "directed_connectivity": "strong",
                    "allow_cycles": False,
                }
            )
        with self.assertRaisesRegex(ValidationError, "requires directed=true"):
            graph.validate_parameters(
                {
                    "traverse": "components",
                    "component_type": "strong",
                    "directed": False,
                }
            )
        values = graph.validate_parameters(
            {
                "display_mode": "bfs_dfs_split",
                "traverse": "components",
                "component_type": "strong",
                "directed": False,
            }
        )
        self.assertEqual(values["display_mode"], "bfs_dfs_split")
        with self.assertRaisesRegex(ValidationError, "requires directed=false"):
            graph.validate_parameters({"traverse": "prim", "directed": True})
        with self.assertRaisesRegex(ValidationError, "requires connected=true"):
            graph.validate_parameters({"traverse": "kruskal", "connected": False})
        split_values = graph.validate_parameters(
            {"display_mode": "prim_kruskal_split", "allow_cycles": True}
        )
        self.assertEqual(split_values["display_mode"], "prim_kruskal_split")


if __name__ == "__main__":
    unittest.main()
