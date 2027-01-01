"""The layer types this program offers (music-automata D-009).

Kept apart from ``core.layer_plan`` because each type's module imports the table's
building blocks from there. Tests compile with their own tables.
"""

from __future__ import annotations

from core.album_art_layer import ALBUM_ART
from core.clock_layer import CLOCK
from core.layer_plan import CURRENT_BARS, LayerType, runtime_capabilities
from core.music_automata import MUSIC_AUTOMATA
from core.notes_layer import NOTES

PRODUCTION_LAYER_TYPES: tuple[LayerType, ...] = (
    CURRENT_BARS, NOTES, MUSIC_AUTOMATA, CLOCK, ALBUM_ART,
)


def production_runtime_capabilities():
    """Both analyzers and every layer type this program offers (the snapshot's)."""

    return runtime_capabilities(PRODUCTION_LAYER_TYPES)


__all__ = ["PRODUCTION_LAYER_TYPES", "production_runtime_capabilities"]
