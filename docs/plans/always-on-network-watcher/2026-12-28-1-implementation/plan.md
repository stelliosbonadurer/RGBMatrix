# Plan: continuous observation and optional presentation

## Baseline

Commit `40bf86006e806a449933c2abc9b270102cb321e1`, branch `main`.
Pre-existing work: modified plans index; untracked audio-analysis-expansion project
and pictures. Leave these untouched.

## Goal and acceptance

Deliver M0–M4 of [SCOPE.md](../SCOPE.md), whose six observable acceptance criteria
are the test and review checklist. User explicitly delegated planning and execution
and is hands off; development-mode approval gates were not invoked.

## Decisions

- **D-001 Ownership.** One hardware-free worker in the existing controller owns
  scanning, history, and marking. The controller already persists across program
  switches. No new root daemon or matrix process is needed.
- **D-002 Cadence.** Default 60 seconds between scan starts; never overlap scans.
  Retain a ten-minute absence threshold. The configured scanning feature may be
  disabled explicitly for diagnostics and isolated local verification.
- **D-003 Presentation.** The page always reads the global service. Showing the
  watcher on the panel is an explicit launch; no automatic takeover or FFT overlay.
  Existing Cellular Automata opt-in remains a presentation setting.
- **D-004 Shared state.** Panel consumers read an atomic, versioned snapshot via a
  randomized path inherited in `RGB_MATRIX_NETWORK_WATCH_SNAPSHOT`. A one-second
  reader thread performs file I/O; rendering uses cached state. The controller
  writes mode 0644 in its search-only runtime directory so dropped children can
  read it. HTTP reads and mutations retain normal controller access policy.
- **D-005 Persistence.** Preserve the history format and location. New deployments
  transfer only watcher history ownership from the former panel user to the
  controller user; never reset or overwrite device history. Report inaccessible
  state instead of silently replacing it.
- **D-006 Delivery boundary.** Complete local implementation and validation without
  hardware access, committing, or pushing. A 60-second cadence is a design choice,
  not a measured performance conclusion.
- **D-007 Display options.** The scan interval and forget time are controller settings, so
  both panel programs drop those parameters. The remaining display options stay on the
  ordinary program page at `/programs/network_watcher/display`, because
  `/programs/network_watcher` now serves the network page.
- **D-008 Startup.** The history ownership step in the systemd unit may fail without
  stopping the controller; the page then reports that devices aren't being saved.
- **D-009 Stopping the display.** The page's stop names its run and is checked under the
  supervisor's lock, so it can't stop a program that replaced the watcher.
- **D-010 Join alert.** An opt-in setting, off by default, amends D-003: an arrival swaps
  in a short Network Watcher run and then relaunches the previous program. A swap keeps
  one panel owner and leaves the FFT path alone; the cost is a restart gap. If the FFT's
  live layers can't be read, the alert is skipped rather than lose them.

## Work allocation

Scanner worker: service, persistence/lifecycle, bounded discovery, unit tests.
Panel worker: shared snapshot reader, Network Watcher and Cellular Automata consumers.
Web worker: page, navigation, client API, JavaScript tests and browser journey.
Orchestrator: controller configuration/routes/startup, deployment assets, generated
fixtures, docs, integrated tests/browser proof and final review.

## Validation

T0/T1 during development, then T2 full local suite, compile checks, source/import
rules, generated artifacts, documentation paths and whitespace. Expect a few minutes
for full tests; loopback sockets and Node are required. Use the local verification
skill for mobile browser journeys with isolated state and no real network scans.
Test controller authorization, malformed input, one scanner across switches,
shutdown, stale/missing data, history persistence, opt-in presentation, and no page
launch side effects. Tests cannot establish native bindings, privilege drop, GPIO
timing, panel output, audio content, or FFT performance on the Pi.
