"""Resolve the FFT analysis window, method, and step for a launch (fft-analysis-window D-001, D-009).

The window is ``AudioSettings.block_size``: real samples per Hann window. PortAudio
delivers ``AudioSettings.callback_size`` samples per callback. The method says
how the window moves on: overlapping the one before it by a step of new samples, or
separate from it.
A managed launch always passes every ``--analysis-*`` flag. A direct
run may leave any out, and then the ``--settings`` file's ``audio`` value in
``ANALYSIS_FIELDS`` (or the settings default) is used. Both paths are checked
against the one managed parameter contract, so a direct run can't open an analyzer the
controller wouldn't.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Iterable, Mapping

from config.settings import AudioSettings
from core.frequency_windows import LONGEST_WINDOW
from matrix_controller.schema import ParameterSpec, ValidationError


class AnalysisWindowError(ValueError):
    """Raised before matrix initialization when an analysis setting isn't an allowed one."""


# Launch parameter -> the AudioSettings field it sets.
ANALYSIS_FIELDS = {
    "analysis_window": "block_size",
    "analysis_method": "analysis_method",
    "analysis_step": "max_hop_size",
    "window_cycles": "window_cycles",
}


def resolve_analysis_settings(
    flags: Mapping[str, Any],
    audio_settings: AudioSettings,
    parameters: Iterable[ParameterSpec],
) -> AudioSettings:
    """Return ``audio_settings`` with the launch's validated analysis settings.

    A flag that is ``None`` wasn't given; argparse has already validated the others.
    A window per frequency keeps the longest one's samples, whatever the window setting.
    """

    specs = {parameter.name: parameter for parameter in parameters}
    resolved = {}
    for name, field in ANALYSIS_FIELDS.items():
        value = flags.get(name)
        if value is not None:
            resolved[field] = specs[name].normalize(value)
            continue
        try:
            resolved[field] = specs[name].normalize(getattr(audio_settings, field))
        except ValidationError as exc:
            raise AnalysisWindowError(f"settings audio.{field}: {exc}") from exc
    if resolved["analysis_method"] == "per_frequency":
        resolved["block_size"] = LONGEST_WINDOW
    return replace(audio_settings, **resolved)
