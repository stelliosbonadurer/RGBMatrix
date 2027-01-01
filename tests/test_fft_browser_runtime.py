"""The browser demo's single-threaded FFT driver (browser-demo-spike).

``browser_runtime`` installs a ``sounddevice`` stub in ``sys.modules`` before it
imports the FFT core, so each check runs in a fresh interpreter: the stub never
leaks into the other FFT tests' own stubs.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FFT_ROOT = ROOT / "my_programs" / "fft_program"

_SESSION = textwrap.dedent(
    """
    import json, sys
    sys.path.insert(0, {fft_root!r})
    import numpy as np
    from browser_runtime import BrowserFftRuntime

    def structure_set(rt, revision, document):
        return json.loads(rt.handle("command", json.dumps({{
            "expected_revision": revision,
            "command": {{"operation": "action", "action": "structure.set", "args": document}},
        }})))

    sr = 48000
    rt = BrowserFftRuntime(sample_rate=sr)
    t = np.arange(rt.block_size * 40) / sr
    tone = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    drawn = 0
    for start in range(0, tone.size, rt.block_size):
        rt.push_block(tone[start:start + rt.block_size])
        drawn += rt.render_frame()
    lit_columns = sorted({{int(x) for x in np.nonzero(rt.canvas.pixels.any(axis=2))[1]}})

    snapshot = json.loads(rt.snapshot())["ok"]
    structure = snapshot["structure"]
    document = {{"output_backend": structure["output_backend"], "layers": structure["layers"]}}
    document["layers"][0]["settings"]["theme"] = "rainbow"
    applied = structure_set(rt, snapshot["revision"], document)
    stale = structure_set(rt, snapshot["revision"], document)
    # A held tone, as each part of the sound (ADR-0024).
    lit, revision = {{}}, applied["ok"]["revision"]
    document["layers"][0]["settings"].update(smoothing_rise_seconds=0.0, smoothing_fall_seconds=0.0)
    for part in ("everything", "drums", "held"):
        document["layers"][0]["settings"]["sound_part"] = part
        revision = structure_set(rt, revision, document)["ok"]["revision"]
        for _ in range(5):
            for start in range(0, tone.size, rt.block_size):
                rt.push_block(tone[start:start + rt.block_size])
                rt.render_frame()
        lit[part] = int(rt.canvas.pixels.any(axis=2).sum())
    document["layers"][0]["settings"]["gain"] = 99
    invalid = structure_set(rt, revision, document)
    rt.close()
    print(json.dumps({{
        "drawn": drawn,
        "lit_columns": lit_columns,
        "revision": applied.get("ok", {{}}).get("revision"),
        "theme": applied.get("ok", {{}}).get("structure", {{}}).get("layers", [{{}}])[0].get("settings", {{}}).get("theme"),
        "lit": lit,
        "stale": stale.get("error", {{}}).get("code"),
        "invalid": invalid.get("error", {{}}).get("code"),
    }}))
    """
)


class BrowserRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        completed = subprocess.run(
            [sys.executable, "-c", _SESSION.format(fft_root=str(FFT_ROOT))],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if completed.returncode != 0:
            raise AssertionError(completed.stderr)
        cls.result = json.loads(completed.stdout.strip().splitlines()[-1])

    def test_blocks_in_frames_out(self) -> None:
        self.assertGreater(self.result["drawn"], 30)
        # A 440 Hz tone on the default 100-6300 Hz log layer lights a narrow band
        # in the lower half, not the whole panel.
        columns = self.result["lit_columns"]
        self.assertTrue(columns)
        self.assertLess(max(columns), 40)
        self.assertLess(len(columns), 24)

    def test_structure_set_applies_between_frames(self) -> None:
        self.assertEqual(self.result["revision"], 1)
        self.assertEqual(self.result["theme"], "rainbow")

    def test_a_held_tone_is_no_drum(self) -> None:
        lit = self.result["lit"]
        self.assertLess(lit["drums"], 0.5 * lit["everything"])
        self.assertGreater(lit["held"], 0.8 * lit["everything"])

    def test_runtime_protocol_rejections_survive(self) -> None:
        self.assertEqual(self.result["stale"], "revision_conflict")
        self.assertEqual(self.result["invalid"], "invalid_value")


if __name__ == "__main__":
    unittest.main()
