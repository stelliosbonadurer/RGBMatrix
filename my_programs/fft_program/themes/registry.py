"""Theme registry and authoritative page metadata for FFT themes."""
from typing import Any, Dict, Type, List

from .album import ALBUM_THEMES
from .base import BaseTheme
from .color_stops import ColorStopTheme
from .gradients import (
    WarmTheme,
    OceanTheme,
    ForestTheme,
    RainbowTheme,
    AutumnTheme,
    DynamicTheme,
    DynamicLateralGradientTheme,
)
from .notes import NOTE_THEMES
from .palettes import PALETTE_THEMES
from .parts import PART_THEMES

# Global theme registry
_THEME_REGISTRY: Dict[str, Type[BaseTheme]] = {}

CATEGORY_LABELS = {
    "shared": "Display Colors",
    "default": "Default",
    "default_vice": "Default Vice",
    "album": "Album Cover",
    "notes": "Notes",
    "custom": "Custom",
}


def category_label(category: str) -> str:
    """Return the readable label for a stable or user-entered category."""

    return CATEGORY_LABELS.get(category, category)


def _stops_document(stops) -> list[dict[str, Any]]:
    return [
        {"position": position, "color": list(color)}
        for position, color in stops
    ]


def _theme_metadata(theme_class: Type[BaseTheme]) -> dict[str, Any]:
    """Return a fresh JSON-safe metadata record for one registered class."""

    category = theme_class.category
    if not isinstance(category, str) or not category:
        raise ValueError(f"Theme {theme_class.name!r} must have a category")
    if issubclass(theme_class, ColorStopTheme):
        badge = _stops_document(theme_class.stops)
        copy_source = {
            "axis": theme_class.axis,
            "stops": _stops_document(theme_class.stops),
            "overflow": [
                _stops_document(layer) for layer in theme_class.overflow_stops
            ],
        }
    else:
        badge = _stops_document(theme_class.badge_stops)
        copy_source = None
    shown = getattr(theme_class, "display_name", None)  # the pages show it instead of the name
    return {
        "name": theme_class.name,
        **({"display_name": shown} if shown else {}),
        "description": theme_class.description,
        "category": category,
        "category_label": category_label(category),
        "badge": badge,
        "copy_source": copy_source,
    }


def _register_builtin_themes():
    """Register all built-in themes."""
    builtin_themes = [
        WarmTheme,
        OceanTheme,
        ForestTheme,
        RainbowTheme,
        AutumnTheme,
        DynamicTheme,
        DynamicLateralGradientTheme,
        *PALETTE_THEMES,
        *ALBUM_THEMES,
        *NOTE_THEMES,
        *PART_THEMES,
    ]
    for theme_class in builtin_themes:
        _THEME_REGISTRY[theme_class.name] = theme_class


def register_theme(theme_class: Type[BaseTheme]) -> None:
    """
    Register a custom theme.
    
    Args:
        theme_class: Theme class to register (must have a 'name' attribute)
    """
    if not hasattr(theme_class, 'name'):
        raise ValueError("Theme class must have a 'name' attribute")
    _theme_metadata(theme_class)
    _THEME_REGISTRY[theme_class.name] = theme_class


def get_theme(name: str, brightness_boost: float = 1.0) -> BaseTheme:
    """
    Get a theme instance by name.
    
    Args:
        name: Theme name (e.g., 'fire', 'ocean', 'rainbow')
        brightness_boost: Brightness multiplier to apply
    
    Returns:
        Instantiated theme object
    
    Raises:
        KeyError: If theme name is not found
    """
    if not _THEME_REGISTRY:
        _register_builtin_themes()
    
    if name not in _THEME_REGISTRY:
        available = ', '.join(sorted(_THEME_REGISTRY.keys()))
        raise KeyError(f"Unknown theme '{name}'. Available themes: {available}")
    
    return _THEME_REGISTRY[name](brightness_boost=brightness_boost)


def list_themes() -> List[str]:
    """
    Get list of available theme names.
    
    Returns:
        Sorted list of theme names
    """
    if not _THEME_REGISTRY:
        _register_builtin_themes()
    return sorted(_THEME_REGISTRY.keys())


def get_theme_info() -> Dict[str, str]:
    """
    Get dictionary of theme names and descriptions.
    
    Returns:
        Dict mapping theme name to description
    """
    if not _THEME_REGISTRY:
        _register_builtin_themes()
    return {name: cls.description for name, cls in _THEME_REGISTRY.items()}


def get_theme_metadata() -> List[dict[str, Any]]:
    """Return page metadata for every registered theme, sorted like ``list_themes``."""

    if not _THEME_REGISTRY:
        _register_builtin_themes()
    return [_theme_metadata(_THEME_REGISTRY[name]) for name in sorted(_THEME_REGISTRY)]


# Initialize built-in themes on module load
_register_builtin_themes()
