"""The browser demo's controller host and page rewrite (browser-demo-spike).

``browser_controller`` swaps ``matrix_controller.supervisor.RuntimeControlServer``
and installs a ``sounddevice`` stub, so the session runs in a fresh interpreter and
never touches the modules the other tests import.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "tools" / "browser_demo"

_SESSION = textwrap.dedent(
    """
    import json, sys
    sys.path.insert(0, {demo!r})
    import numpy as np
    import browser_controller

    host = browser_controller.create({state!r}, 48000)
    out = {{}}

    def request(method, target, body=None):
        raw = None if body is None else json.dumps(body).encode()
        reply = json.loads(host.http(method, target, raw, method != "GET"))
        return reply["status"], json.loads(reply["body"])

    out["programs"] = [v["id"] for v in request("GET", "/api/v1/visualizations")[1]["visualizations"]]
    out["run"] = request("POST", "/api/v1/run", {{"visualization_id": "fft", "parameters": {{}}}})[0]
    tone = (0.5 * np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)).astype(np.float32)
    out["drawn"] = 0
    for start in range(0, 24000, 512):
        host.feed(tone[start:start + 512].tobytes())
        out["drawn"] += host.tick()
    status, snapshot = request("GET", "/api/v1/runtime")
    structure = snapshot["structure"]
    document = {{"output_backend": structure["output_backend"], "layers": structure["layers"]}}
    document["layers"][0]["settings"]["theme"] = "rainbow"
    action = {{"run_id": snapshot["run_id"], "expected_revision": snapshot["revision"],
              "action": "structure.set", "args": document}}
    status, reply = request("POST", "/api/v1/runtime/actions", action)
    out["set"] = [status, reply.get("revision")]
    status, reply = request("POST", "/api/v1/runtime/actions", action)
    out["stale"] = [status, reply.get("code")]
    out["cross_site_refused"] = json.loads(
        host.http("POST", "/api/v1/stop", b"{{}}", "http://elsewhere.example")
    )["status"]
    status, reply = request("GET", "/api/v1/status")
    out["status"] = [reply["state"], reply["runtime_control"]["connected"]]
    out["stop"] = request("POST", "/api/v1/stop", {{}})[1]["state"]
    out["frame_after_stop"] = host.tick()
    out["bt_run"] = request("POST", "/api/v1/run",
                            {{"visualization_id": "fft", "parameters": {{"audio_source": "bluetooth"}}}})[0]
    status, reply = request("GET", "/api/v1/status")
    out["bt_status"] = [reply["state"], reply["last_error"]]
    saved = {{"expected_revision": 0, "name": "Bars", "layer_type": "current-bars", "settings": {{}}}}
    out["saved"] = [request("POST", "/api/v1/library/layers", saved)[0],
                    [one["name"] for one in request("GET", "/api/v1/library")[1]["layers"]]]
    settings = request("GET", "/api/v1/matrix-settings")[1]
    out["matrix_put"] = request("PUT", "/api/v1/matrix-settings", {{
        "expected_revision": settings["revision"],
        "values": {{**settings["values"], "led_brightness": 30}},
    }})[0]
    request("POST", "/api/v1/run", {{"visualization_id": "fft", "parameters": {{"analysis_window": 2048}}}})
    out["relaunch"] = json.loads(host.frame_source())
    out["window"] = host._running().audio.audio_settings.block_size
    out["block_size"] = host._running().block_size

    def save_themes(themes):
        current = request("GET", "/api/v1/programs/fft/files/themes")[1]
        return request("PUT", "/api/v1/programs/fft/files/themes",
                       {{"expected_revision": current["revision"], "document": {{"themes": themes}}}})[0]

    def theme_reaches_child():
        request("POST", "/api/v1/run", {{"visualization_id": "fft", "parameters": {{}}}})
        return "my_sunset" in json.dumps(request("GET", "/api/v1/runtime")[1])

    sunset = {{"name": "my_sunset", "description": "Purple to gold", "axis": "height", "overflow": [],
              "stops": [{{"position": 0.0, "color": [60, 20, 140]}}, {{"position": 1.0, "color": [255, 200, 80]}}]}}
    out["theme_saved"] = save_themes([sunset])
    out["theme_in_child"] = theme_reaches_child()
    save_themes([])
    out["theme_after_removal"] = theme_reaches_child()
    print(json.dumps(out))
    """
)


class BrowserDemoHostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with tempfile.TemporaryDirectory() as state:
            completed = subprocess.run(
                [sys.executable, "-c", _SESSION.format(demo=str(DEMO), state=state)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        if completed.returncode != 0:
            raise AssertionError(completed.stderr)
        cls.out = json.loads(completed.stdout.strip().splitlines()[-1])

    def test_the_demo_lists_only_programs_it_can_run(self) -> None:
        self.assertEqual(self.out["programs"], ["fft"])

    def test_launch_feed_render_through_the_real_handler(self) -> None:
        self.assertEqual(self.out["run"], 200)
        self.assertGreater(self.out["drawn"], 20)
        self.assertEqual(self.out["status"], ["running", True])

    def test_structure_set_and_its_rejections(self) -> None:
        self.assertEqual(self.out["set"], [200, 1])
        self.assertEqual(self.out["stale"], [409, "revision_conflict"])

    def test_cross_site_mutation_is_still_refused(self) -> None:
        self.assertEqual(self.out["cross_site_refused"], 403)

    def test_stop_blanks_the_panel(self) -> None:
        self.assertEqual(self.out["stop"], "idle")
        self.assertFalse(self.out["frame_after_stop"])

    def test_a_child_that_fails_at_startup_fails_like_a_process(self) -> None:
        # Accepted, then reported failed by the next status, as on the Pi.
        self.assertEqual(self.out["bt_run"], 200)
        self.assertEqual(self.out["bt_status"][0], "failed")
        self.assertEqual(self.out["bt_status"][1], "visualization 'fft' exited with code 2")

    def test_the_library_saves(self) -> None:
        self.assertEqual(self.out["saved"], [201, ["Bars"]])

    def test_relaunch_uses_saved_matrix_settings_and_the_new_window(self) -> None:
        self.assertEqual(self.out["matrix_put"], 200)
        self.assertEqual(self.out["relaunch"]["led_brightness"], 30)
        self.assertEqual(self.out["window"], 2048)
        self.assertEqual(self.out["block_size"], 256)

    def test_each_launch_starts_with_only_the_built_in_themes(self) -> None:
        # Saved custom themes reach the next launch; removed ones are gone from
        # the one after, as with a new process on the Pi.
        self.assertEqual(self.out["theme_saved"], 200)
        self.assertTrue(self.out["theme_in_child"])
        self.assertFalse(self.out["theme_after_removal"])


def _build_module():
    spec = importlib.util.spec_from_file_location("browser_demo_build", DEMO / "build_bundle.py")
    assert spec is not None and spec.loader is not None
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    return build


class BundleTest(unittest.TestCase):
    def test_the_bundled_files_are_enough_without_unix_modules(self) -> None:
        build = _build_module()
        with tempfile.TemporaryDirectory() as folder:
            for path in build.bundle_files():
                target = Path(folder) / path.relative_to(build.ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
            demo = Path(folder) / "tools" / "browser_demo"
            code = ("import sys\n"
                    "sys.modules.update(dict.fromkeys(('fcntl', 'grp', 'pwd')))  # as in a browser: no such module\n"
                    f"sys.path.insert(0, {str(demo)!r})\nimport browser_controller\n")
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False,
                                  cwd=folder)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])

    def test_every_absolute_path_in_the_pages_has_a_rule(self) -> None:
        build = _build_module()
        problems = []
        for path in sorted(build.SOURCE_STATIC.rglob("*")):
            if path.suffix in {".html", ".js", ".css"}:
                name = path.relative_to(build.SOURCE_STATIC).as_posix()
                _text, found = build.rewrite_page_text(name, path.read_text(encoding="utf-8"))
                problems += found
        self.assertEqual(problems, [], "a page gained an absolute path; add a rule in build_bundle.py")


if __name__ == "__main__":
    unittest.main()
