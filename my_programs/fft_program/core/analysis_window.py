"""Resolve the FFT analysis window and method for a launch (fft-analysis-window D-001, D-009).

The window is ``AudioSettings.block_size``: real samples per Hann window. PortAudio
delivers at most ``AudioSettings.callback_size`` samples per callback. The method says
how a longer window moves on: overlapping the one before it, or separate from it.
A managed launch always passes ``--analysis-window`` and ``--analysis-method``. A direct
run may leave either out, and then a ``--settings`` file's ``audio.block_size`` or
``audio.analysis_method`` (or the settings default) is used. Both paths are checked
against the one managed parameter contract, so a direct run can't open an analyzer the
controller wouldn't.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from config.settings import AudioSettings
from matrix_controller.schema import ParameterSpec, ValidationError


class AnalysisWindowError(ValueError):
    """Raised before matrix initialization when the window or method isn't allowed."""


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


def resolve_analysis_method(
    flag_value: Any,
    audio_settings: AudioSettings,
    parameter: ParameterSpec,
) -> AudioSettings:
    """Return ``audio_settings`` with the launch's validated ``analysis_method``."""

    if flag_value is not None:
        method = parameter.normalize(flag_value)
    else:
        try:
            method = parameter.normalize(audio_settings.analysis_method)
        except ValidationError as exc:
            raise AnalysisWindowError(f"settings audio.analysis_method: {exc}") from exc
    return replace(audio_settings, analysis_method=method)
