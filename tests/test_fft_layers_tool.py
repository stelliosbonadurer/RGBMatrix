"""Focused tests for the public 1-8 layer configuration tool."""

from __future__ import annotations

import contextlib
import copy
import io
from pathlib import Path
import unittest
from unittest import mock

from tools import fft_layers


FIELDS = [
    {"name": "theme", "default": "ocean"},
    {"name": "gradient", "default": False},
    {"name": "overflow", "default": True},
    {"name": "bars", "default": True},
    {"name": "full", "default": False},
    {"name": "shadow_enabled", "default": False},
    {"name": "peak_enabled", "default": False},
    {"name": "peak_color_mode", "default": "contrast"},
    {"name": "peak_fall_speed", "default": 0.08},
    {"name": "peak_hold_frames", "default": 8},
    {"name": "gain", "default": 1.5},
    {"name": "smoothing_rise", "default": 0.4},
    {"name": "smoothing_fall", "default": 0.1},
    {"name": "dynamic_cycle_speed", "default": 0.06},
    {"name": "dynamic_frozen", "default": False},
]
PILLOW_CONSTRAINTS = {
    "theme": "ocean",
    "gradient": False,
    "overflow": True,
    "bars": True,
    "full": False,
    "shadow_enabled": False,
    "peak_enabled": False,
    "dynamic_cycle_speed": 0.06,
    "dynamic_frozen": False,
}


def snapshot(*, layers: list[dict] | None = None) -> dict:
    settings = {field["name"]: field["default"] for field in FIELDS}
    settings.update({"theme": "warm", "gradient": True})
    if layers is None:
        layers = [{
            "layer_id": "current-bars",
            "layer_type": "current-bars",
            "analyzer_id": "main-audio",
            "visible": True,
            "settings": settings,
        }]
    return {
        "run_id": 7,
        "revision": 3,
        "structure": {
            "output_backend": "direct",
            "layers": layers,
            "available_analyzer_ids": ["main-audio"],
            "capabilities": {
                "output_backends": ["direct", "pillow-bulk"],
                "limits": {"max_layers": 8},
                "layer_types": [{
                    "layer_type": "current-bars",
                    "output_backends": ["direct", "pillow-bulk"],
                    "settings": {
                        "fields": copy.deepcopy(FIELDS),
                        "backend_constraints": {
                            "pillow-bulk": dict(PILLOW_CONSTRAINTS),
                        },
                    },
                }],
            },
        },
    }


class LayerPlanTests(unittest.TestCase):
    def test_all_counts_and_backends_build_one_bounded_web_action(self) -> None:
        for backend in fft_layers.SUPPORTED_BACKENDS:
            for count in range(1, 9):
                with self.subTest(backend=backend, count=count):
                    action = fft_layers.build_structure_action(
                        snapshot(), count, backend
                    )
                    self.assertEqual(action["run_id"], 7)
                    self.assertEqual(action["expected_revision"], 3)
                    self.assertEqual(action["action"], "structure.set")
                    document = action["args"]
                    self.assertEqual(set(document), {"output_backend", "layers"})
                    self.assertEqual(document["output_backend"], backend)
                    added = document["layers"]
                    self.assertEqual(
                        [layer["layer_id"] for layer in added],
                        ["current-bars", *(f"layer-{index}" for index in range(2, count + 1))],
                    )
                    self.assertEqual(
                        {layer["analyzer_id"] for layer in added},
                        {"main-audio"},
                    )
                    for layer in added:
                        self.assertEqual(
                            set(layer),
                            {"layer_id", "layer_type", "analyzer_id", "visible", "settings"},
                        )
                    if backend == "pillow-bulk":
                        for layer in added:
                            for name, value in PILLOW_CONSTRAINTS.items():
                                self.assertEqual(layer["settings"][name], value)
                    else:
                        self.assertEqual(added[0]["settings"]["theme"], "warm")
                        self.assertTrue(added[0]["settings"]["gradient"])

    def test_the_shared_colors_are_sent_back(self) -> None:
        live = snapshot()
        live["structure"]["colors"] = {"theme": "warm", "scheme": "opposite"}
        document = fft_layers.build_structure_action(live, 2, "direct")["args"]
        self.assertEqual(document["colors"], live["structure"]["colors"])

    def test_empty_structure_uses_advertised_defaults(self) -> None:
        action = fft_layers.build_structure_action(
            snapshot(layers=[]), 2, "direct"
        )
        added = action["args"]["layers"]
        self.assertEqual(added[0]["settings"]["theme"], "ocean")
        self.assertFalse(added[0]["settings"]["gradient"])

    def test_snapshot_limits_and_catalog_are_authoritative(self) -> None:
        cases = []
        too_small = snapshot()
        too_small["structure"]["capabilities"]["limits"]["max_layers"] = 4
        cases.append((too_small, 5, "direct", "at most 4"))
        no_backend = snapshot()
        no_backend["structure"]["capabilities"]["output_backends"] = ["direct"]
        cases.append((no_backend, 1, "pillow-bulk", "does not advertise"))
        for value, count, backend, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(
                fft_layers.LayerToolError, message
            ):
                fft_layers.build_structure_action(value, count, backend)

    def test_another_layer_type_is_refused_unless_asked(self) -> None:
        mixed = snapshot()
        automata = {
            "layer_id": "swarm",
            "layer_type": "music-automata",
            "analyzer_id": "music-signals",
            "visible": True,
            "settings": {"bass_color": "orange"},
        }
        mixed["structure"]["layers"].append(automata)
        with self.assertRaisesRegex(
            fft_layers.LayerToolError, "'swarm' is a 'music-automata' layer.*--replace-other-types"
        ):
            fft_layers.build_structure_action(mixed, 2, "direct")
        action = fft_layers.build_structure_action(
            mixed, 2, "direct", replace_other_types=True
        )
        layers = action["args"]["layers"]
        self.assertEqual([layer["layer_type"] for layer in layers], ["current-bars"] * 2)
        self.assertEqual(layers[0]["settings"]["theme"], "warm")  # still from the bars layer
        self.assertTrue(fft_layers.parse_args(["--layers", "1", "--replace-other-types"]).replace_other_types)
        self.assertFalse(fft_layers.parse_args(["--layers", "1"]).replace_other_types)

    def test_replacing_never_takes_the_analyzer_of_another_type(self) -> None:
        named = snapshot(layers=[{
            "layer_id": "current-bars", "layer_type": "music-automata",
            "analyzer_id": "music-signals", "visible": True, "settings": {},
        }])
        named["structure"]["available_analyzer_ids"] = ["main-audio", "music-signals"]
        action = fft_layers.build_structure_action(
            named, 2, "direct", replace_other_types=True
        )
        self.assertEqual(
            {layer["analyzer_id"] for layer in action["args"]["layers"]}, {"main-audio"}
        )

    def test_a_dry_run_refuses_the_same_way(self) -> None:
        mixed = snapshot()
        mixed["structure"]["layers"].append({
            "layer_id": "swarm", "layer_type": "music-automata",
            "analyzer_id": "music-signals", "visible": True, "settings": {},
        })
        errors = io.StringIO()
        with (
            mock.patch.object(fft_layers, "_read_token", return_value="secret"),
            mock.patch.object(fft_layers, "_request_json", return_value=mixed) as request,
            contextlib.redirect_stderr(errors),
        ):
            code = fft_layers.main(["--layers", "1", "--dry-run", "--token-file", "unused"])
        self.assertEqual(code, 2)
        self.assertIn("--replace-other-types", errors.getvalue())
        self.assertEqual(request.call_count, 1)  # the snapshot only; nothing posted

    def test_direct_is_the_command_default(self) -> None:
        args = fft_layers.parse_args(["--layers", "3"])
        self.assertEqual(args.backend, "direct")


class LayerToolMainTests(unittest.TestCase):
    def test_apply_reads_snapshot_then_posts_action_and_verifies_response(self) -> None:
        initial = snapshot()
        applied = snapshot(layers=[
            {
                **initial["structure"]["layers"][0],
                "layer_id": "current-bars",
            },
            {
                **initial["structure"]["layers"][0],
                "layer_id": "layer-2",
            },
        ])
        applied["revision"] = 4
        requests = []

        def request(base_url, token, method, path, body=None, **_kwargs):
            requests.append((base_url, token, method, path, body))
            return initial if method == "GET" else applied

        output = io.StringIO()
        with (
            mock.patch.object(fft_layers, "_read_token", return_value="secret"),
            mock.patch.object(fft_layers, "_request_json", side_effect=request),
            contextlib.redirect_stdout(output),
        ):
            code = fft_layers.main([
                "--layers", "2",
                "--token-file", str(Path("unused")),
            ])

        self.assertEqual(code, 0)
        self.assertEqual([item[2:4] for item in requests], [
            ("GET", "/api/v1/runtime"),
            ("POST", "/api/v1/runtime/actions"),
        ])
        self.assertEqual(requests[1][4]["action"], "structure.set")
        self.assertNotIn("secret", output.getvalue())
        self.assertIn("Applied 2 layer(s) with direct", output.getvalue())


if __name__ == "__main__":
    unittest.main()
