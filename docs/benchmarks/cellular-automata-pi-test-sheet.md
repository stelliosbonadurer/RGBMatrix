# Cellular automata: Pi test sheet (M1–M10)

> **Procedure, not results.** The user tested the phone and panel boxes by hand and kept
> `c1111f5` (2026-12-18); **Part B, the speed measurement, has never run** and is an open
> [roadmap](../roadmap.md#quick-items) item. Before reusing it, update commit C to the
> current base and get the measurement approved. Box IDs (M1–M10) and D-053/D-054 refer
> to the cellular-automata project records in the retired `RGBMatrix_Agents` history.

Every open Pi box of the cellular-automata project, plus the M1 and M10 Perf boxes as
one measurement (D-053, D-054). Written 2026-12-18 by the M10 local session.

**Commit C = `326a149`** (the M10 source commit on `pskill-trial`). It contains
every milestone's behavior, so one deploy covers all boxes. Run the Mac commands
from the `rgb_Matrix` root; Pi commands over SSH in `~/rgb_Matrix`. The phone page is
`http://<pi-host>:8080/programs/cellular_automata`.

About 75 minutes: 30 with the service stopped (Part B), 40 on the phone (Part C).
Each part can be a separate sitting; Part A must come first. With an agent, approve
the check (Parts A, C, D) and the measurement (Part B) separately (`AGENTS.md`).

## Part A — preflight and deploy

1. `python3 tools/pi/pi_cycle.py status` (read-only). Expect: service active,
   `/healthz` ok, a clean Pi tree, no throttle bits. Note the temperature.
2. `python3 tools/pi/pi_cycle.py deploy C`. **Write down the previous SHA it
   prints**; that is the rollback (`restore <previous>`). If it refuses a dirty Pi
   tree, stop: never clean the Pi tree by hand.
3. Phone: open the home page. Pass: "Cellular automata" is listed.

## Part B — foreground runs, service stopped (M1 box, M1 + M10 Perf)

On the Pi:

```bash
sudo systemctl stop "rgb-matrix-web@$USER.service"
sudo mkdir -p /run/ca-m10
CA="python3 launch_rgbmatrix.py --program my_programs.cellular_automata.main"
T="sudo -E timeout -k 10"
```

Bound every run with `$T <seconds>`. `timeout` runs **as root** (`sudo -E`) because
the program runs as root and then drops to `daemon`: a `timeout` running as your
user can't signal it, and sudo doesn't relay a signal from its own process group.
The program writes its timing JSON on SIGTERM. This form has never run on the Pi,
so start with a trial:

- **T0 trial:** `$T 5 $CA --seed 1 --timing-out /run/ca-m10/T0.json; echo exit=$?`.
  Pass: `exit=124`, the JSON parses
  (`python3 -c "import json; json.load(open('/run/ca-m10/T0.json'))"`), the panel
  clears, and `pgrep -af cellular_automata` prints nothing. If any fails (exit 137,
  no JSON, or a process left), stop it with `sudo pkill -TERM -f
  my_programs.cellular_automata` and report before continuing.

### M1 check (watch the panel)

| Run | Command | Pass |
| --- | --- | --- |
| K1 | `$T 60 $CA --start library --pattern classic/gosper-gun` | In the first ~24 s, gliders leave the gun, cross the edge, and reappear on the opposite side with no stray or torn pixels. Later debris is real Life. |
| K2 | `$T 60 $CA --seed 1` | Plausible Life from a 30% random board, no artifacts. |
| K3 | `$T 15 $CA --start library --pattern classic/diehard --speed 30` | The board empties from generation 130; the terminal prints "Still board at generation 131 (empty); holding it."; the panel holds dark until the timeout. |

### Speed measurement (M1 Perf and M10 Perf)

- **Source:** commit C on a clean Pi tree (the baseline is the legacy
  `update_grid` + `draw_grid`, moved unchanged, in the same commit).
- **Conditions:** service stopped, no other matrix process (`pgrep -af
  cellular_automata` empty), LED flags from `config/matrix-controller.json` (the
  launcher adds them). Temperature and throttling from Part A's `status` and again
  at the end.
- **Runs, in this order**, each writing `--timing-out /run/ca-m10/<run>.json`:

| Run | Load | Command (after `$T <s> $CA`, except B1) |
| --- | --- | --- |
| B1 | Legacy Life, 300 generations unpaced (reference only) | `$T 300 python3 launch_rgbmatrix.py --program my_programs.cellular_automata.legacy_baseline --seed 1 --generations 300 --timing-out /run/ca-m10/B1.json` |
| P1 | Life, random 30%, age mode (trails lit) | `60 … --automaton life --seed 1 --speed 30 --age-mode --timing-out /run/ca-m10/P1.json` |
| P2 | Brian's Brain, random 30%, age mode | `60 … --automaton brians-brain --seed 1 --speed 30 --age-mode --timing-out /run/ca-m10/P2.json` |
| P3 | Cyclic, 12 colors (nearly every pixel lit) | `60 … --automaton cyclic --seed 1 --speed 30 --timing-out /run/ca-m10/P3.json` |
| P4 | Wireworld OR gate | `60 … --automaton wireworld --start starter --starter or-gate --speed 30 --timing-out /run/ca-m10/P4.json` |
| P5 | Langton's Ant, LLRR, 16 ants | `60 … --automaton langtons-ant --ant-rule LLRR --ant-count 16 --seed 1 --speed 30 --timing-out /run/ca-m10/P5.json` |
| P6 | 1-D rule 30, random 50% row (about half the waterfall lit) | `60 … --automaton elementary --elementary-rule 30 --density 50 --seed 1 --speed 30 --timing-out /run/ca-m10/P6.json` |
| P7 | Repeat of P1 (drift check) | as P1, writing `P7.json` |

- **Metrics** (per generation, from the JSON): update, draw, swap, total (ms), live
  cells. Summary: p50, p95, max, and `generations_per_second` after a 2 s settle.
  Print each with
  `python3 -c "import json,sys; s=json.load(open(sys.argv[1]))['summary']; print(s['generations'], s['total_ms'], s['update_ms']['p95'], s['draw_ms']['p95'], s['generations_per_second'])" /run/ca-m10/P1.json`
- **Gate:** each of P1–P7 passes if its **p95 total ≤ 33.3 ms** and **≥ 29.5
  generations per second**. B1 is reference only (M1's comparison). Every JSON
  must parse and each run must end on its own timeout (exit 124 from `timeout` is
  expected; 137 means SIGKILL and fails the run).
- **Decision rule:** all of P1–P7 pass → check both Perf boxes. Any failure → finish
  the remaining runs for the record, then stop and open a follow-up (first suspect:
  the Python `SetPixel` loop in `render.py`, worst on P3 and P6; draw p95 vs update
  p95 says which half). No code changes during the measurement.
- **Evidence:** raw files stay on the Pi; the log gets the summary table and path.

  ```bash
  E=~/rgb-matrix-evidence/$(date +%Y%m%d-%H%M%S)-<sha7>-ca-m10
  mkdir -p "$E" && cp /run/ca-m10/*.json "$E"/ && (cd "$E" && sha256sum *.json > SHA256SUMS)
  sudo rm -rf /run/ca-m10
  ```

Then restart: `sudo systemctl start "rgb-matrix-web@$USER.service"` and, on the Mac,
`python3 tools/pi/pi_cycle.py status` (pass: active, `/healthz` ok).

## Part C — phone runs (service running)

Use the phone page for each box. "Live controls" (Pause/Play, Step back, Step
forward) appears while the program runs; pausing loads the frame into "Pattern
editor"; "Play from here" sends an edit.

| Box | Steps | Pass |
| --- | --- | --- |
| M2 | Launch Life with Start "library", pattern `classic/glider`; then Start "random", seed 1. Launch FFT from the home page, then Cellular automata again. | The panel matches the page's choices each time; switching to FFT and back works. |
| M3 | Life, random, speed 30. Pause, Step back ×10, Step forward ×10, Play. Then launch `classic/diehard`. | Panel and the generation counter agree at every step; no visible stutter at 30/s; the diehard run pauses itself ("paused: still board"). |
| M4 | Draw a small pattern in the editor, name it, Save pattern, launch from it (Start "saved"). Pause, change one cell, Play from here. Step back. | The panel shows the edited cell on resume, and stepping back from it doesn't go past the edit. |
| M5 | Life playing: choose every Life palette (white, green, amber, ember, custom), then turn Age mode on. Pause, Step back ×20 in age mode. | Colors change live without a restart and match the page's preview; trails stay correct while stepping back. How it looks on the LEDs is your call. |
| M6 | Brian's Brain random, 60 s; cyclic random, 60 s. | Swarms (Brian's Brain); noise turning into spirals (cyclic); no visible slowdown. |
| M7 | Wireworld, starter "clock". Pause, draw a wire branch (state Wire) from the clock's output wire, Play from here. | Electrons follow the new branch. |
| M8 | Langton's Ant, `RL`, 1 ant, speed 30, about 8.5 min (15,000 generations); pause near 9,977, 10,970, and 15,000 (Step forward or Step back to land exactly). Then `LLRR` to 15,000. | Panel and paused frame match the local reference images (in the project's `artifacts/`, `RGBMatrix_Agents` history): `ant-RL-gen9977.png` (highway about to start), `ant-RL-gen10970.png` (highway wrapped into its own chaos), `ant-RL-gen15000.png`, `ant-LLRR-gen15000.png` (white = color 1, red/blue = colors 2/3, green = the ant; the panel uses the page's palette). |
| M9 | Elementary, Start "one cell", rules 30, 90, and 110, 30 s each; pause each once. | The panel's waterfall matches the paused frame on the page: rule 30 a widening triangle, striped on its left and noisy on its right; rule 90 nested Sierpinski triangles; rule 110 structures growing only to the left (each wraps at the edges once wider than 64). |
| M10 | Launch all six from the phone (Life, Brian's Brain, cyclic, Wireworld, Langton's Ant, Elementary); for each, change the palette while playing, Pause, Step forward, Step back, edit one cell, Play from here. Then Terminate. | Every definition-of-done item in SCOPE is observed (one program, six automata, only the chosen one's fields, wrapping edges, random/library/saved/starter starts, live controls, still-board pause, editing, palettes); the service is healthy afterward (`pi_cycle.py status`). |

Local evidence for each box's page side: journeys `ca-editor`, `ca-palettes`,
`ca-automata`, `ca-wireworld`, `ca-langtons-ant`, `ca-elementary`, `ca-all-six`
(faked runtime routes; the Mac can't start the child).

## Part D — finish

1. `python3 tools/pi/pi_cycle.py status`: active, `/healthz` ok, no new throttle bits.
2. Keep C deployed or `restore <previous>`: your decision.
3. `/run/ca-m10` removed; no stray `cellular_automata` process (`pgrep -af
   cellular_automata`).
4. Record in the hardware session's `log.md`: commit, commands and exit codes, the
   measurement table, panel observations per box, final Pi state, the evidence path,
   and the previous SHA. Then tick each box in SCOPE.md and set the project done
   if all pass.
