"""Code-owned parameter definitions for the initial supported visualizations."""

from __future__ import annotations

from .schema import ParameterSpec


# Matrix parameters are always passed explicitly by the supervisor. This removes the
# historical difference between launcher defaults (64x64/slowdown 2) and the direct
# scripts' defaults (often 32 rows/slowdown 1).
MATRIX_PARAMETERS: tuple[ParameterSpec, ...] = (
    ParameterSpec("led_rows", "--led-rows", "int", 64, "Panel row count.", 1, 256),
    ParameterSpec("led_cols", "--led-cols", "int", 64, "Panel column count.", 1, 256),
    ParameterSpec("led_chain", "--led-chain", "int", 1, "Number of chained panels.", 1, 16),
    ParameterSpec("led_parallel", "--led-parallel", "int", 1, "Parallel panel chains.", 1, 3),
    ParameterSpec("led_pwm_bits", "--led-pwm-bits", "int", 11, "PWM bit depth.", 1, 11),
    ParameterSpec("led_brightness", "--led-brightness", "int", 100, "Panel brightness percentage.", 1, 100),
    ParameterSpec(
        "led_gpio_mapping",
        "--led-gpio-mapping",
        "enum",
        "adafruit-hat",
        "GPIO/HAT hardware mapping.",
        choices=("regular", "regular-pi1", "adafruit-hat", "adafruit-hat-pwm"),
    ),
    ParameterSpec("led_slowdown_gpio", "--led-slowdown-gpio", "int", 2, "GPIO timing slowdown.", 0, 5),
    ParameterSpec(
        "led_scan_mode",
        "--led-scan-mode",
        "int",
        1,
        "Panel scan mode: zero is progressive and one is interlaced.",
        0,
        1,
    ),
    ParameterSpec(
        "led_pwm_lsb_nanoseconds",
        "--led-pwm-lsb-nanoseconds",
        "int",
        130,
        "PWM least-significant-bit duration in nanoseconds.",
        10,
        1000,
    ),
    ParameterSpec(
        "led_show_refresh",
        "--led-show-refresh",
        "bool",
        False,
        "Print the panel refresh rate in service logs.",
    ),
    ParameterSpec(
        "led_no_hardware_pulse",
        "--led-no-hardware-pulse",
        "bool",
        False,
        "Disable hardware-assisted GPIO pulses.",
        # The upstream Python SampleBase declares this legacy flag as a stored
        # value rather than store_true. Supplying a fixed value works for both it
        # and the project's matching MatrixApp parser without exposing raw argv.
        true_cli_value="1",
    ),
    ParameterSpec(
        "led_rgb_sequence",
        "--led-rgb-sequence",
        "enum",
        "RGB",
        "Physical color-channel order.",
        choices=("RGB", "RBG", "GRB", "GBR", "BRG", "BGR"),
    ),
    ParameterSpec(
        "led_pixel_mapper",
        "--led-pixel-mapper",
        "string",
        "",
        "Optional driver pixel-mapper chain, such as Rotate:90.",
        maximum_length=128,
    ),
    ParameterSpec(
        "led_row_addr_type",
        "--led-row-addr-type",
        "int",
        0,
        "Panel row-addressing strategy.",
        0,
        4,
    ),
    ParameterSpec(
        "led_multiplexing",
        "--led-multiplexing",
        "int",
        0,
        "Driver multiplexing mapper index.",
        0,
        17,
    ),
    ParameterSpec(
        "led_panel_type",
        "--led-panel-type",
        "string",
        "",
        "Optional panel chipset name, such as FM6126A.",
        maximum_length=64,
    ),
    ParameterSpec(
        "led_no_drop_privs",
        "--led-no-drop-privs",
        "bool",
        False,
        "Keep root privileges after matrix initialization.",
    ),
)


# FFT's launch options are its analyzer settings: the audio source
# (web-control-refactor D-050) and the analysis window (fft-analysis-window D-001,
# D-002). Each layer's look lives in its settings in the layer structure.
# The analysis window is the child's AudioSettings.block_size: real samples per
# Hann window and per PortAudio callback. Every choice fits the fixed 8192-point FFT.
FFT_ANALYSIS_WINDOW_CHOICES: tuple[int, ...] = (512, 1024, 2048, 4096, 8192)
FFT_PARAMETERS: tuple[ParameterSpec, ...] = (
    *MATRIX_PARAMETERS,
    ParameterSpec(
        "audio_source",
        "--audio-source",
        "enum",
        "usb-mic",
        "Audio input used by the FFT analyzer.",
        choices=("usb-mic", "bluetooth"),
    ),
    ParameterSpec(
        "analysis_window",
        "--analysis-window",
        "int",
        512,
        "Real audio samples in each analysis window.",
        choices=FFT_ANALYSIS_WINDOW_CHOICES,
    ),
)


SORT_PARAMETERS: tuple[ParameterSpec, ...] = (
    *MATRIX_PARAMETERS,
    ParameterSpec(
        "mode",
        "--mode",
        "enum",
        "random",
        "Automatic sort sequence to run.",
        choices=("single", "all", "random"),
    ),
    ParameterSpec(
        "sort",
        "--sort",
        "enum",
        "quick",
        "Sort used when mode is single.",
        choices=("insertion", "selection", "bubble", "quick"),
    ),
    ParameterSpec(
        "delay",
        "--delay",
        "float",
        0.05,
        "Seconds to pause after each drawn sorting frame.",
        0.0,
        2.0,
    ),
    ParameterSpec(
        "seed",
        "--seed",
        "int",
        0,
        "Random seed; use the same value to reproduce generated arrays.",
        0,
        2_147_483_647,
    ),
    ParameterSpec(
        "max_runs",
        "--max-runs",
        "int",
        0,
        "Stop after this many sorts; zero means continuous where supported.",
        0,
        1_000_000,
    ),
)


GRAPH_TRAVERSAL_PARAMETERS: tuple[ParameterSpec, ...] = (
    *MATRIX_PARAMETERS,
    ParameterSpec("n", "--n", "int", 12, "Number of graph nodes.", 2, 32),
    ParameterSpec(
        "e",
        "--e",
        "int",
        0,
        "Number of edges; zero selects a valid automatic count based on the other options.",
        0,
        90,
    ),
    ParameterSpec(
        "display_mode",
        "--display-mode",
        "enum",
        "single",
        "Use the full panel or compare two algorithms in 32x64 viewports.",
        choices=("single", "bfs_dfs_split", "prim_kruskal_split"),
    ),
    ParameterSpec(
        "traverse",
        "--traverse",
        "enum",
        "bfs",
        "Graph traversal algorithm.",
        choices=("bfs", "dfs", "dijkstra", "components", "prim", "kruskal"),
    ),
    ParameterSpec(
        "seed",
        "--seed",
        "int",
        0,
        "Random seed; identical values reproduce the graph and edge weights.",
        0,
        2_147_483_647,
    ),
    ParameterSpec(
        "connected",
        "--connected",
        "bool",
        True,
        "Guarantee connectivity for an undirected graph.",
        negative_cli_flag="--not-connected",
    ),
    ParameterSpec(
        "allow_cycles",
        "--allow-cycles",
        "bool",
        False,
        "Permit cycles in the generated graph.",
        negative_cli_flag="--no-cycles",
    ),
    ParameterSpec(
        "directed",
        "--directed",
        "bool",
        False,
        "Generate directed edges and render orange destination markers.",
        negative_cli_flag="--undirected",
    ),
    ParameterSpec(
        "ensure_path",
        "--ensure-path",
        "bool",
        True,
        "Guarantee that the directed start node can reach the target node.",
        negative_cli_flag="--no-ensure-path",
    ),
    ParameterSpec(
        "directed_connectivity",
        "--directed-connectivity",
        "enum",
        "weak",
        "Connectivity guarantee used when directed is enabled.",
        choices=("strong", "weak", "none"),
    ),
    ParameterSpec(
        "component_type",
        "--component-type",
        "enum",
        "weak",
        "Choose weak or strong components when traverse=components.",
        choices=("weak", "strong"),
    ),
    ParameterSpec(
        "step_mode",
        "--step-mode",
        "enum",
        "edge",
        "Advance once per examined edge or once per processed node.",
        choices=("edge", "node"),
    ),
    ParameterSpec(
        "animate_back_edges",
        "--animate-back-edges",
        "bool",
        False,
        "Animate an undirected discovery edge again when examined from its child.",
        negative_cli_flag="--no-animate-back-edges",
    ),
    ParameterSpec(
        "frame_duration",
        "--frame-duration",
        "float",
        0.2,
        "Seconds each traversal step remains on screen.",
        0.01,
        10.0,
    ),
    ParameterSpec(
        "holding_period",
        "--holding-period",
        "int",
        10,
        "Opening- and final-frame duration measured in traversal frames.",
        1,
        10_000,
    ),
)


# Cellular automata (cellular-automata M2). The library ids in ``build_index()``
# order: classics, then the jslife files that fit 64x64 (D-015). Data only, so the
# controller never scans ~700 files; test_cellular_automata_patterns pins it.
CELLULAR_AUTOMATA_PATTERN_IDS: tuple[str, ...] = (
    "classic/glider",
    "classic/lwss",
    "classic/gosper-gun",
    "classic/r-pentomino",
    "classic/acorn",
    "classic/diehard",
    "classic/pulsar",
    "classic/pentadecathlon",
    "applications/1-per-gen",
    "c2-extended/c2-0002",
    "c2-extended/c2-0004",
    "c2-extended/c2-0112",
    "c2-extended/c2-0180",
    "c2-extended/c2-0212",
    "c2-extended/c2-0292",
    "c2-extended/c2-0332",
    "c2-extended/c2-0428",
    "c2-extended/c2-0564",
    "fuses/d-3333333",
    "interactions/grow-ss-10c23",
    "interactions/rakecrystal2",
    "misc/1xtumbler",
    "misc/heisenburp-92",
    "misc/move-fishhook",
    "misc/pond-burn-16",
    "misc/refl-stable-180",
    "osc/o0017",
    "osc/o0045-gun",
    "osc/o0051",
    "osc/o0063",
    "osc/o0075",
    "osc-supported/s0018",
    "osc-supported/s0021",
    "osc-supported/s0026",
    "osc-supported/s0031",
    "osc-supported/s0036",
    "synthesis/make-blockarray",
    "velocity-2c5/2c5waveguide",
    "velocity-c2/stretch-p16wick",
    "velocity-c3/puffer-c3p9",
    "velocity-other/ships-2c7",
    "wicks/w00023",
)
# ``pattern`` uses the pattern's own rule, Life for a random start (D-010, D-014).
# The presets are ``rule_notation.PRESETS``, pinned by a test.
CELLULAR_AUTOMATA_RULE_CHOICES: tuple[str, ...] = (
    "pattern",
    "life",
    "highlife",
    "day-and-night",
    "seeds",
    "maze",
    "custom",
)
# ``palettes.all_palette_names()``: every automaton's built-ins, then ``custom``
# (D-016, D-028, D-033), pinned by a test. The page offers only the chosen
# automaton's; the registry refuses another automaton's.
CELLULAR_AUTOMATA_PALETTE_CHOICES: tuple[str, ...] = (
    "white",
    "green",
    "amber",
    "ember",
    "electric",
    "flame",
    "neon",
    "rainbow",
    "ocean",
    "sunset",
    "classic",
    "copper",
    "circuit",
    "mono",
    "heat",
    "aurora",
    "snow",
    "phosphor",
    "rose",
    "custom",
)
# ``rule_notation.AUTOMATA``, ``NEIGHBORHOOD_SIZES``, ``STARTER_NAMES``, ``MAX_ANTS``,
# and ``ELEMENTARY_RULES`` (D-030, D-032, D-038, D-043, D-047), pinned by a test.
CELLULAR_AUTOMATA_AUTOMATA: tuple[str, ...] = (
    "life",
    "brians-brain",
    "cyclic",
    "wireworld",
    "langtons-ant",
    "elementary",
)
CELLULAR_AUTOMATA_MAX_ANTS = 16
CELLULAR_AUTOMATA_ELEMENTARY_RULES = (0, 255)
CELLULAR_AUTOMATA_STARTERS: tuple[str, ...] = ("clock", "diode", "or-gate")
CELLULAR_AUTOMATA_NEIGHBORHOODS: tuple[str, ...] = ("von-neumann", "moore")
CELLULAR_AUTOMATA_SEED_MAXIMUM = 2**32 - 1
# Shared by Network Watcher and the programs that can scan behind themselves.
NETWORK_FORGET_MINUTES = ParameterSpec(
    "forget_minutes",
    "--forget-minutes",
    "int",
    10,
    "Minutes a device must go unseen to count as gone. When it comes back after "
    "that, the panel shows it. Raise it if a sleeping phone sets it off.",
    1,
    1440,
)
NETWORK_TIME_ZONE = ParameterSpec(
    "time_zone",
    "--time-zone",
    "enum",
    "America/Denver",  # the panel's home; the Pi itself is set to Europe/London
    "Time zone for the times on the panel. \"system\" "
    "uses the Pi's own.",
    choices=(
        "system",
        "America/New_York",
        "America/Chicago",
        "America/Denver",
        "America/Phoenix",
        "America/Los_Angeles",
        "America/Anchorage",
        "Pacific/Honolulu",
        "Europe/London",
        "UTC",
    ),
)

CELLULAR_AUTOMATA_PARAMETERS: tuple[ParameterSpec, ...] = (
    *MATRIX_PARAMETERS,
    ParameterSpec(
        "automaton",
        "--automaton",
        "enum",
        "life",
        "Which automaton runs: Life-like rules, Brian's Brain (firing cells leave "
        "dying trails and form swarms), the cyclic automaton (colors chase each "
        "other into spirals), Wireworld (electrons flow along wires through "
        "circuits), Langton's Ant (ants turn by the color under them and "
        "recolor it as they go), or the 1-D elementary rules (each new row grows "
        "from the one above it, scrolling up the panel).",
        choices=CELLULAR_AUTOMATA_AUTOMATA,
    ),
    ParameterSpec(
        "start",
        "--start",
        "enum",
        "random",
        "Start from a random board, a library pattern (Life only), a starter circuit "
        "(Wireworld only, which has no random start), one live cell (the 1-D rules "
        "only), or a pattern you saved.",
        choices=("random", "one-cell", "library", "starter", "saved"),
    ),
    ParameterSpec(
        "pattern",
        "--pattern",
        "enum",
        "classic/glider",
        "Library pattern, centered on the board. Only patterns that fit 64x64 are listed.",
        choices=CELLULAR_AUTOMATA_PATTERN_IDS,
    ),
    ParameterSpec(
        "starter",
        "--starter",
        "enum",
        "clock",
        "Wireworld starter circuit, centered on the board: a clock loop sending "
        "electrons down a wire, diodes passing them one way only, or an OR gate "
        "joining two clocks.",
        choices=CELLULAR_AUTOMATA_STARTERS,
    ),
    ParameterSpec(
        "saved_pattern",
        "--saved-pattern",
        "string",
        "",
        "A pattern saved from the editor, centered on the board.",
        maximum_length=40,
    ),
    ParameterSpec(
        "rule",
        "--rule",
        "enum",
        "pattern",
        "Birth/survival rule. 'pattern' uses the library pattern's own rule, or Life "
        "for a random start.",
        choices=CELLULAR_AUTOMATA_RULE_CHOICES,
    ),
    ParameterSpec(
        "custom_rule",
        "--custom-rule",
        "string",
        "B3/S23",
        "Custom rule in B/S notation, for example B36/S23.",
        maximum_length=32,
    ),
    ParameterSpec(
        "cyclic_colors",
        "--cyclic-colors",
        "int",
        12,
        "Cyclic: how many colors (states) each cell cycles through.",
        3,
        16,
    ),
    ParameterSpec(
        "cyclic_threshold",
        "--cyclic-threshold",
        "int",
        1,
        "Cyclic: how many neighbors must already hold a cell's next color before it "
        "advances. At most 4 with von Neumann neighbors, 8 with Moore.",
        1,
        8,
    ),
    ParameterSpec(
        "cyclic_neighborhood",
        "--cyclic-neighborhood",
        "enum",
        "von-neumann",
        "Cyclic: von Neumann counts the 4 side neighbors; Moore counts all 8.",
        choices=CELLULAR_AUTOMATA_NEIGHBORHOODS,
    ),
    ParameterSpec(
        "ant_rule",
        "--ant-rule",
        "string",
        "RL",
        "Langton's Ant: one letter per color, the turn an ant makes on it: L left, R "
        "right, N straight on, U around. RL is the classic ant; try LLRR, LRRRRRLLR, "
        "or RRLLLRLLLRRR.",
        maximum_length=16,
    ),
    ParameterSpec(
        "ant_count",
        "--ant-count",
        "int",
        1,
        "Langton's Ant: how many ants. The first starts in the middle facing up; the "
        "seed places the others.",
        1,
        CELLULAR_AUTOMATA_MAX_ANTS,
    ),
    ParameterSpec(
        "elementary_rule",
        "--elementary-rule",
        "int",
        30,
        "1-D rule number, 0-255: bit 4l+2c+r of it is a cell's next state from its "
        "left, own, and right cells. Try 30 (chaos), 90 (Sierpinski triangles), or "
        "110 (gliders on a lattice).",
        CELLULAR_AUTOMATA_ELEMENTARY_RULES[0],
        CELLULAR_AUTOMATA_ELEMENTARY_RULES[1],
    ),
    ParameterSpec(
        "density",
        "--density",
        "int",
        30,
        "Random start: percent of cells alive (firing, for Brian's Brain; of the "
        "first row, for the 1-D rules).",
        1,
        99,
    ),
    ParameterSpec(
        "seed",
        "--seed",
        "int",
        0,
        "Random start: the same seed gives the same run.",
        0,
        CELLULAR_AUTOMATA_SEED_MAXIMUM,
    ),
    ParameterSpec("speed", "--speed", "int", 10, "Generations per second.", 1, 30),
    ParameterSpec(
        "palette",
        "--palette",
        "enum",
        "white",
        "Cell colors. Custom uses the colors saved in the pattern editor. Changes "
        "apply at once while running.",
        choices=CELLULAR_AUTOMATA_PALETTE_CHOICES,
    ),
    ParameterSpec(
        "age_mode",
        "--age-mode",
        "bool",
        False,
        "Color cells by how long they have lived, with fading trails where cells "
        "died. Changes apply at once while running.",
    ),
    ParameterSpec(
        "scan_network",
        "--scan-network",
        "bool",
        False,
        "Watch the network in the background, with the device count in yellow in the "
        "corner. Every 5 minutes, or at once when a device arrives, the automaton "
        "freezes while the results show, then carries on.",
    ),
    ParameterSpec(
        "scan_interval",
        "--scan-interval",
        "int",
        60,
        "Seconds between the starts of network scans; a new device shows up within "
        "about this long.",
        30,
        3600,
    ),
    ParameterSpec(
        "popup_seconds",
        "--popup-seconds",
        "int",
        5,
        "How long the scan results stay up. A device that just arrived gets its "
        "own card first, for as long again.",
        2,
        15,
    ),
    NETWORK_FORGET_MINUTES,
    NETWORK_TIME_ZONE,
)


# Network Watcher (network-watcher D-002 to D-006). A scan takes about 7 s, so the
# interval between scan starts is at least 15 s.
NETWORK_WATCHER_PARAMETERS: tuple[ParameterSpec, ...] = (
    *MATRIX_PARAMETERS,
    ParameterSpec(
        "scan_interval",
        "--scan-interval",
        "int",
        30,
        "Seconds between the starts of network scans; a new device shows up within "
        "about this long.",
        15,
        600,
    ),
    ParameterSpec(
        "pulse_seconds",
        "--pulse-seconds",
        "float",
        7.5,
        "How long a soft blue border breathes around a new arrival's details; zero "
        "shows them without it.",
        0.0,
        30.0,
    ),
    ParameterSpec(
        "alert_hold_seconds",
        "--alert-hold-seconds",
        "int",
        30,
        "How long the new device's name, IP, and MAC stay on the panel after that.",
        3,
        300,
    ),
    NETWORK_FORGET_MINUTES,
    ParameterSpec(
        "alert_for",
        "--alert-for",
        "enum",
        "all",
        "Which arrivals the panel shows: all devices, or only iPhones. Every arrival "
        "is still listed on this page.",
        choices=("all", "iphones"),
    ),
    NETWORK_TIME_ZONE,
)

# flight-tracker D-008, D-013: the home location is never a launch parameter. A
# managed launch gets it from the private Home program file; main.py adds --lat and
# --lon for direct runs only.
FLIGHT_TRACKER_NO_CEILING_FT = 60000
FLIGHT_TRACKER_PARAMETERS: tuple[ParameterSpec, ...] = (
    *MATRIX_PARAMETERS,
    ParameterSpec(
        "radius_km",
        "--radius-km",
        "float",
        15.0,
        "How far from home, in km, a flight may be to be shown.",
        1.0,
        450.0,
    ),
    ParameterSpec(
        "min_altitude_ft",
        "--min-altitude-ft",
        "int",
        0,
        "Hide flights below this altitude in feet; zero has no lower limit.",
        0,
        FLIGHT_TRACKER_NO_CEILING_FT,
    ),
    ParameterSpec(
        "max_altitude_ft",
        "--max-altitude-ft",
        "int",
        FLIGHT_TRACKER_NO_CEILING_FT,
        f"Hide flights above this altitude in feet; {FLIGHT_TRACKER_NO_CEILING_FT} "
        "has no upper limit.",
        0,
        FLIGHT_TRACKER_NO_CEILING_FT,
    ),
    ParameterSpec(
        "show_ground",
        "--show-ground",
        "bool",
        False,
        "Also show aircraft on the ground.",
    ),
    ParameterSpec(
        "hide_unknown_routes",
        "--hide-unknown-routes",
        "bool",
        False,
        "Hide flights whose origin and destination aren't known.",
    ),
    ParameterSpec(
        "max_flights",
        "--max-flights",
        "int",
        5,
        "How many of the nearest flights take turns on the panel.",
        1,
        10,
    ),
    ParameterSpec(
        "display_seconds",
        "--display-seconds",
        "int",
        5,
        "Seconds each flight stays on the panel.",
        choices=(3, 5, 10, 20),
    ),
    ParameterSpec(
        "units",
        "--units",
        "enum",
        "aviation",
        "Units on the panel and the phone's list: aviation (ft, kt, nm), imperial "
        "(ft, mph, mi), or metric (m, km/h, km). The filters keep km and ft.",
        choices=("aviation", "imperial", "metric"),
    ),
    NETWORK_TIME_ZONE,
)


def application_parameters(visualization_id: str) -> tuple[ParameterSpec, ...]:
    """Return only parameters owned by an application's parser extension.

    The upstream/FFT matrix bases already define matrix flags. Converted scripts use
    this helper for their additional arguments so CLI choices remain aligned with the
    web manifest without registering duplicate argparse options.
    """

    all_parameters = {
        "cellular_automata": CELLULAR_AUTOMATA_PARAMETERS,
        "fft": FFT_PARAMETERS,
        "flight_tracker": FLIGHT_TRACKER_PARAMETERS,
        "graph_traversal": GRAPH_TRAVERSAL_PARAMETERS,
        "network_watcher": NETWORK_WATCHER_PARAMETERS,
        "sorts": SORT_PARAMETERS,
    }
    try:
        parameters = all_parameters[visualization_id]
    except KeyError as exc:
        raise KeyError(f"unknown visualization: {visualization_id}") from exc
    matrix_names = {parameter.name for parameter in MATRIX_PARAMETERS}
    return tuple(parameter for parameter in parameters if parameter.name not in matrix_names)
