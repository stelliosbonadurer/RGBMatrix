"""The Lab's numbers, through the same worker process and messages the app uses."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "studio" / "desktop" / "lab_worker.py"
MAIN = "main"


class Worker:
    def __init__(self, checkout: Path = ROOT) -> None:
        self.process = subprocess.Popen(
            [sys.executable, str(WORKER), str(checkout)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )

    def ask(self, **request: object) -> None:
        self.process.stdin.write(json.dumps(request).encode() + b"\n")
        self.process.stdin.flush()

    def answer(self) -> tuple[dict, bytes]:
        size = self.process.stdout.read(4)
        header = json.loads(self.process.stdout.read(int.from_bytes(size, "little")))
        return header, self.process.stdout.read(header["bytes"])

    def close(self) -> None:
        self.process.kill()
        self.process.communicate()


class Run:
    def __init__(self, worker: Worker, rate: int, analyzer: dict, layer: dict | None = None) -> None:
        worker.ask(type="run", job={"id": 1, "sample_rate": rate, "analyzer": analyzer, "layer": layer or {}})
        self.started, _ = worker.answer()
        if self.started["type"] == "error":
            raise ValueError(self.started["message"])
        steps, self.pictures = [], b""
        while True:
            header, payload = worker.answer()
            if header["type"] == "error":
                raise ValueError(header["message"])
            if header["type"] == "steps":
                steps.append(payload)
            elif header["type"] == "frames":
                self.pictures += payload
            if header.get("done") or header["type"] in {"done", "finished"}:
                break
        self.first_bar = 2 + self.started["signal_count"]
        self.rows = np.frombuffer(b"".join(steps), np.float32).reshape(-1, self.first_bar + self.started["bars"])
        self.heard = self.rows[:, 0].copy().view(np.uint32)

    def hits(self, band: str) -> int:
        return int(self.rows[-1, 2 + self.started["signals"][f"{band}.onset"][0]])


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.worker = Worker()
        cls.addClassCleanup(cls.worker.close)
        cls.worker.ask(type="test-clip")
        header, samples = cls.worker.answer()
        cls.rate = header["sample_rate"]
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.clip = Path(folder.name) / "clip"
        cls.clip.write_bytes(samples)
        cls.worker.ask(type="clip", path=str(cls.clip))

    def test_a_repeated_run_is_identical(self) -> None:
        settings = {"analysis_method": "per_frequency"}
        first, second = (Run(self.worker, self.rate, settings) for _ in range(2))
        np.testing.assert_array_equal(first.heard, second.heard)
        # Column 1 is what the analysis cost, which is measured.
        self.assertEqual(first.rows[:, 2:].tobytes(), second.rows[:, 2:].tobytes())
        self.assertEqual(first.pictures, second.pictures)
        self.assertGreater(len(first.pictures), 0)

    def test_contents_are_what_the_run_showed(self) -> None:
        for analyzer, layer in (
            ({}, {}),
            ({"analysis_window": 4096, "analysis_method": "separate"}, {}),
            ({"analysis_method": "per_frequency"}, {}),
            ({}, {"analysis_method": "separate", "analysis_window": "2048"}),
        ):
            run = Run(self.worker, self.rate, analyzer, layer)
            for step in (len(run.rows) // 3, len(run.rows) - 3):
                with self.subTest(analyzer=analyzer, layer=layer, step=step):
                    self.worker.ask(type="contents", id=7, heard=int(run.heard[step]))
                    reply, _ = self.worker.answer()
                    self.assertEqual((reply["type"], reply["id"]), ("contents", 7))
                    bars = np.frombuffer(base64.b64decode(reply["bars"]), np.float32)
                    np.testing.assert_array_equal(bars, run.rows[step, run.first_bar:])

    def test_treble_hits_are_lost_with_long_windows(self) -> None:
        """docs/known-issues.md: measured by the project's own tools before the Lab."""
        counts = [
            Run(self.worker, self.rate, {"analysis_step": 512, "analysis_window": window}).hits("treble")
            for window in (512, 4096, 8192)
        ]
        self.assertGreater(counts[0], 100)
        self.assertLess(counts[1], 20)
        self.assertEqual(counts[2], 0)

    def test_a_refused_setting_leaves_the_worker_usable(self) -> None:
        with self.assertRaises(ValueError):
            Run(self.worker, self.rate, {}, {"gain": 999})
        self.assertGreater(len(Run(self.worker, self.rate, {}).rows), 1000)

    def test_an_older_commit_runs_its_own_code(self) -> None:
        from studio.desktop.checkouts import write_commit

        commit = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--verify", f"{MAIN}^{{commit}}"], capture_output=True, text=True
        )
        if commit.returncode:
            self.skipTest("no main branch here")
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "old"
            write_commit(ROOT, commit.stdout.strip(), target)
            self.assertTrue((target / "my_programs" / "fft_program").is_dir())
            self.assertFalse((target / "studio").exists())
            worker = Worker(target)
            self.addCleanup(worker.close)
            worker.ask(type="clip", path=str(self.clip))
            self.assertGreater(len(Run(worker, self.rate, {}).rows), 1000)


if __name__ == "__main__":
    unittest.main()
