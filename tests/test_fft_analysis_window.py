"""The FFT child's analysis window (fft-analysis-window D-001, D-002, D-009; M2).

Hardware-free: the window's precedence and validation, its place in ``main.py``
before the matrix is taken, and that a non-default window is the block size the
analyzer definition, registry identity, analysis candidate, and telemetry see. The
numerical contract for each window is M4's (D-006).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest

try:
    import numpy  # noqa: F401
except ModuleNotFoundError as exc:
    raise unittest.SkipTest("the FFT analysis-window tests require NumPy") from exc


ROOT = Path(__file__).resolve().parents[1]
FFT_ROOT = ROOT / "my_programs" / "fft_program"
if str(FFT_ROOT) not in sys.path:
    sys.path.insert(0, str(FFT_ROOT))

# As test_fft_analysis_plan does: import core with a bare sounddevice, then put the
# previous core modules back, so later suites import core with their own stubs.
_sounddevice = ModuleType("sounddevice")
_prior_sounddevice = sys.modules.get("sounddevice")
_prior_core_modules = {
    name: module
    for name, module in sys.modules.items()
    if name == "core" or name.startswith("core.")
}
sys.modules["sounddevice"] = _sounddevice
try:
    from config.settings import AudioSettings, Settings, load_settings  # noqa: E402
    from core.analysis_window import (  # noqa: E402
        AnalysisWindowError,
        resolve_analysis_settings,
    )
    from core.analyzer_registry import (  # noqa: E402
        _capture_key,
        _projection_candidate,
        _settings_for,
        _transform_key,
    )
    from core.layer_plan import (  # noqa: E402
        current_bars_runtime_capabilities,
        current_bars_runtime_definition,
        current_bars_settings_from_runtime,
    )
    from core.output import DIRECT_OUTPUT_PATH  # noqa: E402
    from core.runtime_graph import compile_runtime_graph  # noqa: E402
    from core.telemetry import _audio_format  # noqa: E402
finally:
    if _prior_sounddevice is None:
        sys.modules.pop("sounddevice", None)
    else:
        sys.modules["sounddevice"] = _prior_sounddevice
    for _name in tuple(sys.modules):
        if _name == "core" or _name.startswith("core."):
            sys.modules.pop(_name)
    sys.modules.update(_prior_core_modules)

from matrix_controller.definitions import application_parameters  # noqa: E402


SPECS = application_parameters("fft")
CHOICES = (512, 1024, 2048, 4096, 8192)


def resolve_analysis_window(flag, audio):
    return resolve_analysis_settings({"analysis_window": flag}, audio, SPECS)


def resolve_analysis_method(flag, audio):
    return resolve_analysis_settings({"analysis_method": flag}, audio, SPECS)


class AnalysisWindowPrecedenceTests(unittest.TestCase):
    """D-009: the flag, else the settings file's block size, else 512."""

    def test_the_default_settings_give_512(self) -> None:
        resolved = resolve_analysis_window(None, AudioSettings())
        self.assertEqual(resolved.block_size, 512)

    def test_a_given_flag_wins_over_the_settings(self) -> None:
        for window in CHOICES:
            with self.subTest(window=window):
                audio = AudioSettings(block_size=1024)
                resolved = resolve_analysis_window(window, audio)
                self.assertEqual(resolved.block_size, window)
                # Only the block size changes, and the input is left alone.
                self.assertEqual(audio.block_size, 1024)
                self.assertEqual(
                    {**vars(resolved), "block_size": 1024}, vars(audio)
                )

    def test_without_the_flag_the_settings_block_size_is_used(self) -> None:
        for window in CHOICES:
            with self.subTest(window=window):
                resolved = resolve_analysis_window(
                    None, AudioSettings(block_size=window)
                )
                self.assertEqual(resolved.block_size, window)

    def test_a_settings_block_size_outside_the_choices_is_refused(self) -> None:
        for value in (1000, 256, 16384, 0, "512", 512.0, True):
            with self.subTest(value=value), self.assertRaisesRegex(
                AnalysisWindowError, r"audio\.block_size.*analysis_window"
            ):
                resolve_analysis_window(None, AudioSettings(block_size=value))

    def test_a_settings_file_reaches_the_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"audio": {"block_size": 2048}}))
            settings = load_settings(str(path))
            self.assertEqual(
                resolve_analysis_window(None, settings.audio).block_size, 2048
            )
            self.assertEqual(
                resolve_analysis_window(4096, settings.audio).block_size, 4096
            )
            path.write_text(json.dumps({"audio": {"block_size": 3000}}))
            with self.assertRaises(AnalysisWindowError):
                resolve_analysis_window(None, load_settings(str(path)).audio)


class AnalysisMethodPrecedenceTests(unittest.TestCase):
    """The method follows the window's rule: the flag, else the settings file's."""

    def test_flag_then_settings_then_overlapping(self) -> None:
        separate = AudioSettings(block_size=2048, analysis_method="separate")
        for flag, audio, expected in (
            (None, AudioSettings(), "overlapping"),
            (None, separate, "separate"),
            ("overlapping", separate, "overlapping"),
            ("separate", AudioSettings(), "separate"),
        ):
            with self.subTest(flag=flag, settings=audio.analysis_method):
                resolved = resolve_analysis_method(flag, audio)
                self.assertEqual(resolved.analysis_method, expected)
                self.assertEqual(resolved.block_size, audio.block_size)

    def test_a_settings_method_outside_the_choices_is_refused(self) -> None:
        for value in ("wavelet", "", None, 1):
            with self.subTest(value=value), self.assertRaisesRegex(
                AnalysisWindowError, r"audio\.analysis_method"
            ):
                resolve_analysis_method(None, AudioSettings(analysis_method=value))

    def test_the_step_follows_the_same_rule(self) -> None:
        def step(flag, audio):
            return resolve_analysis_settings({"analysis_step": flag}, audio, SPECS).hop_size

        self.assertEqual(step(None, AudioSettings()), 512)
        self.assertEqual(step(256, AudioSettings(block_size=2048)), 256)
        self.assertEqual(step(None, AudioSettings(max_hop_size=256)), 256)
        # Separate windows move on by their own length.
        self.assertEqual(step(256, AudioSettings(block_size=2048, analysis_method="separate")), 2048)
        with self.assertRaisesRegex(AnalysisWindowError, r"audio\.max_hop_size"):
            step(None, AudioSettings(max_hop_size=100))

    def test_a_window_per_frequency_keeps_the_longest_window(self) -> None:
        resolved = resolve_analysis_settings(
            {"analysis_method": "per_frequency", "analysis_window": 512, "window_cycles": 32},
            AudioSettings(), SPECS,
        )
        self.assertEqual(
            (resolved.block_size, resolved.hop_size, resolved.window_cycles), (8192, 512, 32)
        )

    def test_hop_and_callback_sizes(self) -> None:
        for window in CHOICES:
            for method, hop in (("overlapping", 512), ("separate", window)):
                with self.subTest(window=window, method=method):
                    audio = AudioSettings(block_size=window, analysis_method=method)
                    self.assertEqual((audio.callback_size, audio.hop_size), (512, hop))
                    # Smaller capture blocks don't change how often it analyzes.
                    audio.capture_block_size = 256
                    self.assertEqual((audio.callback_size, audio.hop_size), (256, hop))


class MainWiringTests(unittest.TestCase):
    def test_main_resolves_the_window_before_the_matrix_and_analyzer(self) -> None:
        source = (FFT_ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("**dict.fromkeys(ANALYSIS_FIELDS)", source)
        settings = source.index("settings = load_settings(settings_path)")
        window = source.index("settings.audio = resolve_analysis_settings(")
        matrix = source.index("if not app.initialize_matrix():")
        analyzer = source.index("analyzer_registry = AnalyzerRegistry(")
        self.assertLess(settings, window)
        self.assertLess(window, matrix)
        self.assertLess(matrix, analyzer)


class AnalysisWindowReachesTheAnalyzerTests(unittest.TestCase):
    """A non-default window is the one block size every consumer reads."""

    def _compiled(self, block_size: int):
        settings = Settings()
        settings.audio.block_size = block_size
        settings.audio.resolved_sample_rate = 44_100
        definition = current_bars_runtime_definition(
            audio_settings=settings.audio,
            frequency_settings=settings.frequency,
            sensitivity_settings=settings.sensitivity,
            num_bins=64,
            output_backend=DIRECT_OUTPUT_PATH,
            layer_settings=current_bars_settings_from_runtime(settings),
        )
        graph = compile_runtime_graph(definition, current_bars_runtime_capabilities())
        return definition, graph.analyzers[0]

    def test_definition_identity_and_candidate_carry_the_window(self) -> None:
        for window in CHOICES:
            with self.subTest(window=window):
                definition, compiled = self._compiled(window)
                # The snapshot/catalog analyzer fact.
                self.assertEqual(definition.analyzers[0].settings["block_size"], window)
                settings = _settings_for(compiled)
                self.assertEqual(_capture_key(settings)[-1], window)
                self.assertEqual(_transform_key(settings), ("hann", window, 8192))
                candidate = _projection_candidate(compiled, settings)
                self.assertEqual((candidate.block_size, candidate.fft_size), (window, 8192))

    def test_windows_differ_only_in_block_size_identity(self) -> None:
        _, at_512 = self._compiled(512)
        _, at_2048 = self._compiled(2048)
        first, second = _settings_for(at_512), _settings_for(at_2048)
        self.assertNotEqual(_capture_key(first), _capture_key(second))
        self.assertNotEqual(_transform_key(first), _transform_key(second))
        self.assertEqual(
            {k: v for k, v in first.items() if k != "block_size"},
            {k: v for k, v in second.items() if k != "block_size"},
        )

    def test_telemetry_reports_the_window(self) -> None:
        audio = SimpleNamespace(
            sample_rate=44_100, audio_settings=AudioSettings(block_size=4096)
        )
        self.assertEqual(_audio_format(audio), {
            "sample_rate": 44_100, "block_size": 4096, "hop_size": 512,
            "callback_size": 512,
        })

    def test_telemetry_reports_a_separate_windows_hop(self) -> None:
        # The Pi check judges the rate and result age by this.
        audio = SimpleNamespace(sample_rate=44_100, audio_settings=AudioSettings(
            block_size=4096, analysis_method="separate"))
        self.assertEqual(_audio_format(audio)["hop_size"], 4096)

    def test_the_page_states_the_analyzers_hop(self) -> None:
        script = (ROOT / "matrix_controller/static/js/programs/fft.js").read_text(encoding="utf-8")
        self.assertIn(f"HOP_SAMPLES = {AudioSettings().max_hop_size};", script)


if __name__ == "__main__":
    unittest.main()
