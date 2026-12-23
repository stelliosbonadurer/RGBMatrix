# Evolvi RGB operations cheatsheet

Commands for the Pi. Replace `<user>` with the Pi account; the checkout is
`~/rgb_Matrix` and the controller listens on port 8080. Agents follow the hardware
rules in [AGENTS.md](../../AGENTS.md#hardware-and-deployment-safety) before running any of
these.

## Connect and deploy

```bash
ssh <user>@raspberrypi.local          # or ssh <user>@<pi-ip>
```

The Pi runs a detached checkout of an exact commit
([ADR-0007](../decisions/0007-pi-deploys-by-commit.md)). Deploy from the Mac, in the
repository root, rather than pulling on the Pi:

```bash
python3 tools/pi/pi_cycle.py status          # read-only preflight
python3 tools/pi/pi_cycle.py deploy <sha>    # prints the previous SHA (rollback point)
python3 tools/pi/pi_cycle.py restore <sha>   # roll back
```

Check what the Pi runs:

```bash
cd ~/rgb_Matrix && git status --short && git log -1 --oneline
```

## Web controller

```bash
sudo systemctl stop    "rgb-matrix-web@$USER.service"   # also stops the running visualization
sudo systemctl start   "rgb-matrix-web@$USER.service"
sudo systemctl restart "rgb-matrix-web@$USER.service"
systemctl status "rgb-matrix-web@$USER.service" --no-pager
journalctl -u "rgb-matrix-web@$USER.service" -f
curl --fail --silent http://127.0.0.1:8080/api/v1/status
```

Pages: `/` (now playing, programs, matrix settings), `/programs/<id>` (`fft`, `sorts`,
`graph_traversal`, `cellular_automata`, `network_watcher`, `system_info`),
`/fft-library`, `/telemetry`, and `/setup`.

Print the boot pairing code: `cd ~/rgb_Matrix && python3 -m matrix_controller.boot_code`.

## Network and recovery services

```bash
systemctl status "rgb-matrix-web@$USER.service" "rgb-matrix-network@$USER.service" \
  "rgb-matrix-recovery-button@$USER.service" --no-pager
sudo systemctl restart "rgb-matrix-network@$USER.service"
journalctl -u "rgb-matrix-network@$USER.service" -f
journalctl -u "rgb-matrix-recovery-button@$USER.service" -f
```

Fallback setup page: `http://192.168.50.1:8080/setup` while joined to `Evolvi-RGB-XXXX`.

## Direct runs

Stop the web controller first so two processes don't compete for the panel, and start
it again afterwards. See what is running:

```bash
pgrep -af 'matrix_controller.web_service|fft_program/main.py|visualize_sorts|system_info.py|graph_traversal.py|cellular_automata|network_watcher'
```

The launcher injects the matrix flags from `config/matrix-controller.json`:

```bash
python3 launch_rgbmatrix.py --list
python3 launch_rgbmatrix.py --program my_programs.fft_program.main
python3 launch_rgbmatrix.py --program my_programs.cellular_automata.main --no-sudo --dry-run --automaton cyclic --seed 1
```

Graph traversal examples (`Ctrl+C` stops; colors are in
`my_programs/dsa_visualizations/graph_traversal_config.json`):

```bash
# Connected BFS tree (e=0 means n-1 edges)
python3 launch_rgbmatrix.py --program my_programs.dsa_visualizations.graph_traversal \
  --n 16 --e 0 --traverse bfs --seed 42 --step-mode edge --frame-duration 0.2 --holding-period 10
# Directed, strongly connected Dijkstra
python3 launch_rgbmatrix.py --program my_programs.dsa_visualizations.graph_traversal \
  --n 16 --e 0 --traverse dijkstra --directed --directed-connectivity strong --allow-cycles --seed 42
# Unreachable target on purpose
python3 launch_rgbmatrix.py --program my_programs.dsa_visualizations.graph_traversal \
  --directed --directed-connectivity none --no-ensure-path
# Weakly connected components (--component-type strong for directed graphs)
python3 launch_rgbmatrix.py --program my_programs.dsa_visualizations.graph_traversal \
  --n 16 --e 10 --not-connected --traverse components --component-type weak --seed 42
```

## Validate a checkout

Use the commands in [development.md](../development.md#validation-tiers). They don't
replace physical panel, audio, GPIO, or NetworkManager checks.
