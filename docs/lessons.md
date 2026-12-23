# Lessons Ledger

Design and process mistakes this project has paid for, kept so they aren't repeated.
The [critic](workflows/critic.md) reads this file first; any agent may cite it.

This differs from [known-issues.md](known-issues.md), which describes how the code
behaves now. A lesson describes a way of planning, building, or measuring that went
wrong, and the check that would have caught it. Rules already in `AGENTS.md` and
`development-mode.md` (decision rules before data, naming hot-path allocations, and
so on) are not repeated here.

## Keeping it useful

- Add an entry only with the user's approval. The critic and other agents propose
  candidates; they don't write here on their own.
- Every entry links to the evidence that taught it. No evidence, no entry.
- Retire rather than delete: move the entry to [Retired](#retired) with a one-line
  reason and date, so its ID stays citable.
- Keep the active list short (about 25 entries). If it grows past that, merge or
  retire before adding.
- Lessons are evidence about a past design, not rules about current code. If a lesson
  seems to conflict with current code or a newer measurement, raise it with the user.

Each entry: **lesson** (one or two sentences), **applies when**, **check** (the
question to ask of a plan), **evidence**.

## Performance

### L-001 Optimize the whole critical path, not one stage

The November 17 refactor kept the bulk `SetImage` upload active and still reached
only 36–70 FPS against legacy's 94, with more CPU and memory. Speeding up one named
stage doesn't help if the work moves elsewhere or new boundaries add cost.

- **Applies when:** a plan claims a speedup from changing one stage or API.
- **Check:** Is the acceptance gate end-to-end against the current baseline on the
  same hardware and flags, or only a stage or microbenchmark?
- **Evidence:** [Nov 18 comparison](benchmarks/2026-11-18-fft-refactor-regression.md#results);
  [Step 6 "why one call was not faster"](benchmarks/2026-11-19-output-path-direct-vs-pillow.md#why-one-call-was-not-faster).

### L-002 Threads are not isolation

Python work on separate threads shares the GIL. In the failed refactor, uncapped
rendering cut the analyzer from 46.38 to 21.59 Hz and caused 61 audio overruns in 30
seconds. The installed `SetImage` traversal and `SwapOnVSync` are not declared `nogil`.

- **Applies when:** a plan adds a thread or worker, or claims to "decouple" stages.
- **Check:** Which stages hold the GIL? Do the gates include analyzer rate, missed
  hops, and audio overruns, not just FPS? Separate processes are the isolation
  boundary, but a measured split didn't pay off ([ADR-0001](decisions/0001-single-process-fft-runtime.md)).
- **Evidence:** [Nov 18 analysis §1](benchmarks/2026-11-18-fft-refactor-regression.md#diagnosis);
  [Step 6 threads](benchmarks/2026-11-19-output-path-direct-vs-pillow.md#results).

### L-003 No per-sample Python work in the audio callback

The refactor's callback looped over every frame under the ring lock, writing four
arrays per sample. Legacy did one NumPy slice and copy per 512-frame block.

- **Applies when:** a plan touches audio capture, the ring, or callback metadata.
- **Check:** Is the callback a bulk copy plus per-block metadata? Is any loop, lock,
  or Python object creation per sample?
- **Evidence:** [Nov 18 analysis §2](benchmarks/2026-11-18-fft-refactor-regression.md#diagnosis).

### L-004 Keep bulk data as arrays; validate once, at compile time

The refactor converted each 4,097-coefficient spectrum to a Python tuple, then
validated and converted it again per layer, to produce 64 bars. Immutability doesn't
require boxing; a read-only array gives the same guarantee.

- **Applies when:** data crosses a boundary between analyzer, layer, renderer, or
  process, or a plan adds per-frame validation.
- **Check:** Does any frame-rate path box, copy, or validate whole spectra or frames
  in Python? Is projection done before publication? (Also [ADR-0002](decisions/0002-compiled-hot-path.md).)
- **Evidence:** [Nov 18 analysis §3](benchmarks/2026-11-18-fft-refactor-regression.md#diagnosis).

### L-005 Hidden work lives inside the API, not at its name

"Stable buffer", "one API call", "bulk-looking API", and "zero-copy" are four
different properties. `SetImage` is one call but loops over all 4,096 pixels
internally. That moved about 31% more work into render time and made swap look
faster.

- **Applies when:** a plan relies on an API being bulk, zero-copy, or cheap.
- **Check:** Has someone read where the work actually happens (binding source,
  traversal, copies)? Do stage timers follow the real work rather than call names?
- **Evidence:** [Step 6 findings](benchmarks/2026-11-19-output-path-direct-vs-pillow.md#why-one-call-was-not-faster).

### L-006 Pacing must not add whole-period penalties

The refactor's deadline scheduler skipped to the next interval when a frame was late.
At a 60 FPS target this produced 36 FPS; removing the wait reached 70. It was a
proven contributor, not the root cause.

- **Applies when:** a plan changes sleeps, deadlines, or frame scheduling. Timing
  changes need their own justification ([ADR-0002](decisions/0002-compiled-hot-path.md)).
- **Check:** What happens to a frame that is slightly late? Is timing change
  actually in scope?
- **Evidence:** [Nov 18 analysis §5](benchmarks/2026-11-18-fft-refactor-regression.md#diagnosis).

## Complexity

### L-007 Generic machinery must beat the direct path it replaces

For one solid bar layer, the refactor's generic compositor allocated spans, scanned
rows twice, updated three buffers per pixel, and copied the frame twice before
upload. Locks, identity ledgers, dataclasses, per-frame dictionaries, and detailed
counters add up even when each is small.

- **Applies when:** a plan adds an abstraction, registry, protocol, or general
  mechanism to the frame path, or detailed telemetry in the data representation.
- **Check:** Which current milestone needs it? Does a direct fast path stay
  first-class? Is it compiled away before the frame loop? ([ADR-0002](decisions/0002-compiled-hot-path.md).)
  Telemetry should be coarse counters and sampled timings.
- **Evidence:** [Nov 18 analysis §4 and §7](benchmarks/2026-11-18-fft-refactor-regression.md#diagnosis);
  [roadmap decisions](decisions/0002-compiled-hot-path.md).

## Measurement and verification

### L-008 Passing tests don't prove performance; gate on hardware early

The November 17 refactor passed a broad suite, isolated transform benchmarks, and a
reduced-rate profile, and was still a major end-to-end regression. It was found only
after the whole design was built.

- **Applies when:** a plan changes the data plane, threading, or output path, or
  stacks several such steps before a hardware comparison.
- **Check:** Where is the earliest same-hardware, baseline-relative gate? Is any
  later step built on an unmeasured one?
- **Evidence:** [Nov 17 testing record](benchmarks/2026-11-18-fft-refactor-regression.md#what-was-tried);
  [failed-plan decisions note](benchmarks/2026-11-18-fft-refactor-regression.md#what-a-successor-must-do).

### L-009 Display FPS is not fresh-content FPS

Swap FPS counts repeated frames. When the loop is refresh-bound (about 104 Hz at the
current PWM settings), saved render time becomes VSync wait, so no output-path change
can pass an FPS gate.

- **Applies when:** a plan's gate or claim is FPS.
- **Check:** Does it also measure unique-content FPS or result age at display? Is
  the workload refresh-bound, making FPS unable to move?
- **Evidence:** [Step 6 display vs fresh content](benchmarks/2026-11-19-output-path-direct-vs-pillow.md#results);
  [scope caveat](benchmarks/2026-11-19-output-path-direct-vs-pillow.md#scope-caveat).

### L-010 A result holds only for the workload it measured

The Step 6 Pillow rejection measured one sparse bar layer (about 400–450 lit pixels).
Direct drawing cost grows with lit pixels, while a full-frame upload is fixed, so
multi-layer scenes may reverse it.

- **Applies when:** a plan cites a past measurement to accept or reject something.
- **Check:** Does the cited result's workload, configuration, and hardware match the
  new case? If not, it is a hypothesis, not evidence.
- **Evidence:** [Step 6 scope caveat](benchmarks/2026-11-19-output-path-direct-vs-pillow.md#scope-caveat).

### L-011 State every matrix flag; entry points disagree on defaults

The root launcher defaults to 64x64 and GPIO slowdown 2. Direct `main.py` defaults
to 32 rows, 64 columns, and slowdown 1.

- **Applies when:** a plan runs, compares, or reproduces a measurement.
- **Check:** Are rows, columns, slowdown, and mapping given explicitly and the same
  for baseline and candidate?
- **Evidence:** [known issues](known-issues.md#entry-point-and-test-traps).

## Process and records

### L-012 Verify environment facts on the target, not from records

The Mac test pins were copied from records rather than read from the Pi. Earlier,
the workstation Python lacked NumPy, so a planned local rerun was impossible.

- **Applies when:** a plan depends on package versions, interpreter, binding build,
  or Pi state.
- **Check:** When was this fact last read from the real system? What breaks silently
  if it has drifted?
- **Evidence:** the test-telemetry-infra Mac test environment handoff and the fft-modular-runtime
  Step 3 hardware handoff (both in the retired `RGBMatrix_Agents` history).

### L-013 A waived criterion is not a measured one

Step 3's physical visible parity was waived by the user, not observed. A later plan
that treats it as qualified builds on evidence that doesn't exist.

- **Applies when:** a plan relies on an earlier qualification.
- **Check:** Was each criterion it leans on met, or waived? Does the plan say so?
- **Evidence:** the fft-modular-runtime Step 3 hardware handoff (`RGBMatrix_Agents` history).

## Retired

None yet.
