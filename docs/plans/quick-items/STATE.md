# Quick items: current state

Last updated: 2026-12-27 by `2026-12-27-1-web-control-access` · Source: M5 commit on `main`
after `3987411` (not pushed; not deployed)

**Where we are:** M1 to M4 are done. M5 is built and passes T1; its Pi check is pending
and folds into M11 unless run sooner. M7 now covers Sorting Algorithms only (Master
Theorem was removed on 2026-12-22, `7b194d4`). M6 and M7 to M11 are `todo`.

## Built so far

- M1 (`0746d3f`): pages, Library, and docs say **scene** and **layer** / **saved layer**;
  **Add a saved layer…** lists only saved layers; the Library has Scenes and Layers.
- M2 (`df00618`): **Save layer…** in an open layer also updates a saved layer in place.
- M3 (`abcfbea`): a custom theme's `name` is its fixed ID; optional `display_name` is shown.
- M4 (`2d4823f`, `b91e258`): the setup AP password is a `word-word-word` phrase, shown by
  `system_info` only while the AP is active. Pi check passed 2026-12-06.
- M5 (this session): every request's `Host` must be an IP literal, `localhost`, the
  hostname, `<hostname>.local`, or a name in `access.allowed_hosts`; otherwise 421, and a
  missing, empty, or repeated `Host` gets 400. Captive probes redirect to `/setup` at the
  connected address. Records: [M5 handoff](2026-12-27-1-web-control-access/handoff.md).

No stored record format, route, or error code changed in M5; the controller config gained
one optional key.

## Decisions in force

- D-001 to D-003 ([session 1](2026-12-02-1-scenes-and-layers/plan.md)): only reader-facing
  words changed (stored kinds, routes, keys still say preset); a layer inside a scene is
  reused only by saving it separately.
- D-004 to D-008 ([session 2](2026-12-02-2-update-saved-layer/plan.md)): the save form picks
  the target; a changed target writes nothing; an update keeps name, description, category.
- D-016 to D-019 ([session 3](2026-12-02-3-rename-custom-theme/plan.md)): records store theme
  IDs; new themes get `my_` + 16 hex; display names may repeat; FFT reports IDs.
- D-020 to D-024 ([session 4](2026-12-02-4-setup-wifi-password/plan.md)): text-only password,
  three four-letter words; the network service migrates old files; the AP doesn't replace
  another program; no connection-screen mode scrolls.
- D-025 to D-029 ([session 5](2026-12-27-1-web-control-access/plan.md)): `000000` stays;
  control stays open on the LAN with a `Host` allowlist on every request; private reads
  stay open to LAN members; allowlist contents and the `access.allowed_hosts` key; no
  HTTPS now (it is the roadmap's pending plan); 421 for a refused name.

## Interfaces and invariants

- `matrix_controller/host_allowlist.py`: the allowlist rules. `ControlRequestHandler.parse_request`
  in `web_service.py` is the one place they're applied, before any `do_*`;
  `CAPTIVE_PROBE_PATHS` (GET only) are the one exemption. `allowed_hosts_for_config` builds
  the names at startup. New routes need nothing: the check covers them.
- `matrix_network/setup_passphrase.py`: only the network service creates or migrates the
  file; `system_info` reads it before the privilege drop; no API, log, argv, or env carries it.
- `matrix_controller/connection_info.py`: connection-screen content and stationary layout.
- `fft_preset_controls.js` and `fft_editor.js` own scene/layer saving and sources; pure page
  rules are in `programs/`. `PresetStore.replace` resets omitted description or category,
  so every replace body sends both.
- Project limits: [`SCOPE.md`](SCOPE.md#protected-behavior-and-baseline).

## Tests

T1 suites come from the [repository map](../../repository-map.md#tests); M5 added
`test_host_allowlist`. T2 has one known error (`test_fft_audio_source`, import order). JS
rules need Node 22+. Page DOM code has no harness. `main()` has no test harness, so its one
call to `allowed_hosts_for_config` is proven only on the Pi.

## Reusable tooling

None kept.

## Known risks and limits

- M5's Pi check is pending: a phone by LAN IP, by `raspberrypi.local`, and on the setup AP
  (`http://192.168.50.1:8080/setup`, plus a captive probe redirect), and the Pi's
  `socket.gethostname()` giving `raspberrypi`. A router name (`raspberrypi.lan`) or mDNS
  clash name (`raspberrypi-2.local`) gets 421 until listed in `access.allowed_hosts`.
- M1 to M3 have not had their M11 Pi/browser acceptance pass. Reload older open FFT pages
  after deploying; an older page saving themes drops display names.
- M2: a send finishing during update/save can lose the new source or cause a needless
  conflict; neither overwrites a record.
- The Pi has no physical recovery button wired; that path is unverified.
- M6 changes the permissions audio depends on.
- Pi: last recorded deploy is `50c2f0b` (flight-tracker close, 2026-12-27); not checked or
  changed this session.
