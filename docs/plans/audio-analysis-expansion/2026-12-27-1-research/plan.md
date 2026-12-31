# Audio analysis research

Project: [Audio analysis expansion](../SCOPE.md) · Milestone: M0 Research and architecture proposal
Session: `2026-12-27-1-research` · Started: 2026-12-27

## Goal

Determine how eleven requested audio-analysis capabilities could fit the actual FFT
runtime without implementing them, duplicating capture/transforms, or weakening the
rendering hot path.

## Acceptance criteria

1. The proposal references the source symbols that own capture, transforms,
   publication, layer consumption, and structure updates.
2. A comparison matrix covers calculation, inputs, outputs, visual applications,
   estimated Pi performance, implementation choices, and limitations for every
   requested capability.
3. The proposal answers reuse, window/cadence, state, opt-in disablement, layer
   requirements, and continuous-versus-event publication.
4. It contains a concrete data-flow diagram, prioritized roadmap, benchmark and
   validation method, and open decisions.
5. Verified findings, external facts, estimates, and recommendations are visibly
   distinguished. Production code remains unchanged.

## Test plan

Documentation-only T0: run `test_doc_paths` and `git diff --check`. This can prove
source-path integrity and Markdown hygiene only. It cannot prove audio accuracy,
PortAudio behavior, Pi CPU/memory/latency, GIL effects, or panel performance.

## Scope

- **In:** the capabilities and architecture questions in the user request; source and
  test reading; primary-source algorithm/library research; proposal and project records.
- **Out:** implementation, generated files, dependency installation, Pi/LAN access,
  measurements, commits, pushes, and roadmap edits outside this project.
- **Deferred:** every implementation decision until M1 review.

## Hardware and operations

None authorized or performed.

## Baseline

`40bf8600` on `main`. Initial `git status --short` contained only `?? pics/`, the
user's work, which remains untouched.

## Decisions

None. The proposal records recommendations and questions, not user decisions.
