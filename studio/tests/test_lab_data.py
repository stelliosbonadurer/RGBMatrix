"""The Lab page's own arithmetic, in Node."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKS = """
import assert from 'node:assert/strict';
import {Results, matchHits, clock} from './studio/ui/lab_data.js';

const near = matchHits([1, 2, 3], [1.02, 2.2, 3.01, 4]);
assert.equal(near.pairs.length, 2);
assert.deepEqual(near.onlyFirst, [2]);
assert.deepEqual(near.onlySecond, [2.2, 4]);
assert.ok(near.lag > 0.009 && near.lag < 0.021);
assert.equal(matchHits([], []).lag, null);
assert.equal(matchHits([1], [1.01, 1.02]).pairs.length, 1); // one hit is used once

assert.equal(clock(61.5), '1:01.500');
assert.equal(clock(-1, 0), '0:00');

const results = new Results({signal_count: 1, bars: 2, block: 10, sample_rate: 100, fps: 60, signals: {'bass.onset': [0, 1]}}, 40);
const rows = new Float32Array(4 * 5);
const heard = new Uint32Array(rows.buffer);
[[10, 0], [20, 1], [30, 1], [40, 2]].forEach(([at, onsets], i) => { heard[i * 5] = at; rows[i * 5 + 1] = 7; rows[i * 5 + 2] = onsets; rows[i * 5 + 4] = i; });
results.addSteps(rows.buffer, 4);
assert.deepEqual(results.hits.bass, [0.2, 0.4]);
assert.equal(results.stepAt(0.05), -1);
assert.equal(results.stepAt(0.2), 1);
assert.equal(results.stepAt(9), 3);
assert.deepEqual([...results.bars(3)], [0, 3]);
assert.equal(results.cost().mean, 7);
"""


@unittest.skipUnless(shutil.which("node"), "needs Node")
class LabDataTests(unittest.TestCase):
    def test_hits_steps_and_times(self) -> None:
        done = subprocess.run(
            ["node", "--input-type=module", "-e", CHECKS], cwd=ROOT, capture_output=True, text=True, timeout=30
        )
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
