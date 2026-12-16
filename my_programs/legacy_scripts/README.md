# Legacy scripts

Standalone scripts from before the modular FFT program (`my_programs/fft_program`)
and the cellular-automata package (`my_programs/cellular_automata`).
They are kept for reference only, and the web controller doesn't list them. The
one exception to "nothing imports them": the cellular-automata baseline harness and
one engine test load `gameoflife.py` unchanged, to time it and to cross-check the
new engine against its `update_grid`. `launch_rgbmatrix.py --list` still finds them (it scans
`my_programs/` recursively), as `my_programs.legacy_scripts.<name>`. They keep their own hard-coded constants, so
changes to the FFT program (for example the normalized spectrum and dBFS noise
floor) don't apply to them.

| Script | What it was |
| --- | --- |
| `fft_terminal.py` | First prototype: spectrum bars in a terminal (blessed). |
| `fft_matrix.py` | First panel version, run from the Pi's rpi-rgb-led-matrix samples directory. |
| `fft_sandbox.py` | The monolithic panel script that `fft_program` was refactored from (see `fft_program/docs/optimization_notes.md`). |
| `gameoflife.py` | The first Game of Life: pure-Python update, one `.lif` file by hard-coded name. Its RLE decoder ignores run counts before `$` and the rule line. `cellular_automata/legacy_baseline.py` times its `update_grid` + `draw_grid` as the perf baseline. |

`fft_matrix.py`, `fft_sandbox.py`, and `gameoflife.py` import `samplebase` from the rpi-rgb-led-matrix
Python samples, which isn't in this repository.
