# 0009: Personal data reaches a program only through a private program file

Status: Accepted 2026-12-27
Source: flight-tracker D-008, D-013, D-018 (records at `c717233`)

## Context

Flight Tracker needs the user's home location. Launch parameters are echoed in argv,
in `GET /api/v1/status`, and in logs, and tracked defaults are public in this
repository. A home location must stay on the Pi.

## Decision

- Personal data a program needs is a program config file registered with
  `ProgramFileSpec(private=True)` (`matrix_controller/schema.py`), saved by the phone
  under `$RGBMATRIX_STATE_DIR/program-files/` (mode 0600). Its tracked default holds no
  personal value.
- The program receives it only in `RGB_MATRIX_PROGRAM_CONFIG`
  (`matrix_controller/runtime_transport.py`), never in argv, the status, or a log line.
  A direct command-line run may pass its own values as flags.
- A private file's `GET` needs control access, like every `PUT` and `DELETE`.
- The control plane may import a program's parser for such a file, and nothing else
  of that program: today only `my_programs/flight_tracker/home.py`, enforced by
  `tests/test_import_boundaries.py`.
- A program that sends personal data off the Pi coarsens it first (Flight Tracker
  rounds home to 0.1° and widens the radius; `docs/programs.md`).

## Consequences

- With `access.require_pairing` off, as shipped ([ADR-0006](0006-lan-control-access.md)),
  every request has control access, so any LAN client can read a private file. That gap
  is a roadmap item for the web control access work.
- Records, tests, and fixtures use made-up or public places only.
- Reading a running child for a check: its argv and user, never its environment.

## Evidence

`tests/test_program_files.py` (`test_only_this_file_is_private`), `tests/test_web_service.py`,
`tests/test_import_boundaries.py`; on the Pi (2026-12-27) a phone launch ran as `daemon`
with no coordinates in argv ([programs](../programs.md#flight-tracker-details)).
