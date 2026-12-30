"""Resolve the FFT analysis window for a launch (fft-analysis-window D-001, D-009).

The window is ``AudioSettings.block_size``: real samples per Hann window. PortAudio
delivers ``AudioSettings.hop_size`` samples per callback, so a window longer than
that overlaps the one before it. A managed launch always passes ``--analysis-window``. A direct
run may leave it out, and then a ``--settings`` file's ``audio.block_size`` (or the
settings default, 512) is used. Both paths are checked against the one managed
parameter contract, so a direct run can't open a window the controller wouldn't.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from config.settings import AudioSettings
from matrix_controller.schema import ParameterSpec, ValidationError


class AnalysisWindowError(ValueError):
    """Raised before matrix initialization when the window isn't an allowed one."""


def resolve_analysis_window(
    flag_value: Any,
    audio_settings: AudioSettings,
    parameter: ParameterSpec,
) -> AudioSettings:
    """Return ``audio_settings`` with the launch's validated ``block_size``.

    ``flag_value`` is ``None`` when ``--analysis-window`` wasn't given; argparse
    has already validated it otherwise.
    """

    if flag_value is not None:
        window = parameter.normalize(flag_value)
    else:
        try:
            window = parameter.normalize(audio_settings.block_size)
        except ValidationError as exc:
            raise AnalysisWindowError(f"settings audio.block_size: {exc}") from exc
    return replace(audio_settings, block_size=window)
