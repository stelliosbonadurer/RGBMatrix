"""
Gradient-based color themes for FFT visualizer.

Direct color calculation for best performance on LED matrices.
"""
import colorsys
import math
import random
import time
from typing import Tuple
from .base import BaseTheme


class WarmTheme(BaseTheme):
    """Red (low) -> Orange -> Yellow -> White (high) - warm fire colors."""
    
    name = "warm"
    description = "Red (low) -> Orange -> Yellow -> White (high)"
    gradient_axis = "height"
    badge_stops = (
        (0.0, (255, 0, 0)),
        (0.5, (255, 165, 0)),
        (1.0, (255, 255, 0)),
    )
    
    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        # Red (0) -> Orange (0.33) -> Yellow (0.66) -> White (1.0)
        ratio = height_ratio
        
        if ratio < 0.5:
            # Red to Orange
            norm = ratio / 0.5
            r = 255
            g = int(165 * norm)  # 0 -> 165
            b = 0
        else:
            # Orange to Yellow
            norm = (ratio - 0.5) / 0.5
            r = 255
            g = int(165 + 90 * norm)  # 165 -> 255
            b = 0
        
        return self._apply_brightness(r, g, b)
    
    def get_overflow_color(self, layer: int, height_ratio: float, column_ratio: float = 0.0, frame: int = 0, bar_ratio: float = 0.0) -> Tuple[int, int, int]:
        """Warm overflow: Orange -> Yellow -> White hot."""
        if layer == 0:
            return self.get_color(height_ratio, column_ratio)
        elif layer == 1:
            # Second layer: orange -> yellow
            r = 255
            g = int(165 + 90 * height_ratio)  # 165 -> 255
            b = 0
        else:
            # Higher layers: yellow -> white
            r = 255
            g = 255
            b = int(255 * height_ratio)
        return self._apply_brightness(r, g, b)


class OceanTheme(BaseTheme):
    """Deep blue (low) -> Cyan (mid) -> White (high) - cool/calm."""
    
    name = "ocean"
    description = "Deep blue (low) -> Cyan (mid) -> White (high)"
    gradient_axis = "height"
    badge_stops = (
        (0.0, (0, 0, 127)),
        (0.5, (63, 127, 191)),
        (1.0, (255, 255, 255)),
    )
    
    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        ratio = height_ratio
        r = int(255 * (ratio ** 2))
        g = int(255 * ratio)
        b = int(255 * (0.5 + ratio * 0.5))
        return self._apply_brightness(r, g, b)
    
    def get_overflow_color(self, layer: int, height_ratio: float, column_ratio: float = 0.0, frame: int = 0, bar_ratio: float = 0.0) -> Tuple[int, int, int]:
        """Ocean overflow: Theme -> Cyan/White -> Bright white (cool tones only)."""
        if layer == 0:
            return self.get_color(height_ratio, column_ratio)
        elif layer == 1:
            # Second layer: cyan -> white
            r = int(255 * height_ratio)
            g = 255
            b = 255
        else:
            # Higher layers: bright white with slight cyan tint
            r = int(230 + 25 * height_ratio)
            g = 255
            b = 255
        return self._apply_brightness(r, g, b)


class ForestTheme(BaseTheme):
    """Dark green (low) -> Bright green (mid) -> Yellow (high) - nature."""
    
    name = "forest"
    description = "Dark green (low) -> Bright green (mid) -> Yellow (high)"
    gradient_axis = "height"
    badge_stops = (
        (0.0, (0, 76, 0)),
        (0.5, (90, 165, 0)),
        (1.0, (255, 255, 0)),
    )
    
    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        ratio = height_ratio
        r = int(255 * (ratio ** 1.5))
        g = int(255 * (0.3 + ratio * 0.7))
        b = 0
        return self._apply_brightness(r, g, b)
    
    def get_overflow_color(self, layer: int, height_ratio: float, column_ratio: float = 0.0, frame: int = 0, bar_ratio: float = 0.0) -> Tuple[int, int, int]:
        """Forest overflow: Yellow -> Gold -> Sunlight white."""
        if layer == 0:
            return self.get_color(height_ratio, column_ratio)
        elif layer == 1:
            # Second layer: yellow -> gold
            r = 255
            g = int(255 - 45 * height_ratio)  # 255 -> 210 (gold)
            b = int(50 * height_ratio)
        else:
            # Higher layers: gold -> warm white (sunlight through leaves)
            r = 255
            g = int(210 + 45 * height_ratio)
            b = int(50 + 150 * height_ratio)
        return self._apply_brightness(r, g, b)



class RainbowTheme(BaseTheme):
    """Full spectrum based on bar position (column), full brightness throughout."""
    
    name = "rainbow"
    description = "Full rainbow spectrum based on column position"
    gradient_axis = "column"
    badge_stops = (
        (0.0, (255, 0, 0)),
        (0.2, (255, 255, 0)),
        (0.4, (0, 255, 0)),
        (0.6, (0, 255, 255)),
        (0.8, (0, 0, 255)),
        (1.0, (255, 0, 255)),
    )
    
    def _adjusted_hue(self, column_ratio: float) -> float:
        """Apply non-linear mapping to stretch red region and compress green/blue."""
        # Use power curve: lower exponent = more red space, higher = more compressed rest
        # column_ratio^0.6 stretches the red/orange region (left side)
        adjusted = column_ratio ** 0.9
        return adjusted * 300  # 0-300 degrees: red -> yellow -> green -> cyan -> blue -> magenta
    
    def _hue_to_rgb(self, hue: float) -> Tuple[float, float, float]:
        """Convert hue (0-300) to RGB components (0-1 range)."""
        c = 1.0
        x = c * (1 - abs((hue / 60) % 2 - 1))
        
        if hue < 60:
            return c, x, 0
        elif hue < 120:
            return x, c, 0
        elif hue < 180:
            return 0, c, x
        elif hue < 240:
            return 0, x, c
        elif hue < 300:
            return x, 0, c
        else:
            return c, 0, x
    
    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        hue = self._adjusted_hue(column_ratio)
        r, g, b = self._hue_to_rgb(hue)
        r, g, b = int(r * 255), int(g * 255), int(b * 255)
        return self._apply_brightness(r, g, b)
    
    def get_overflow_color(self, layer: int, height_ratio: float, column_ratio: float = 0.0, frame: int = 0, bar_ratio: float = 0.0) -> Tuple[int, int, int]:
        """Rainbow overflow: Continue rainbow with increasing brightness/white."""
        if layer == 0:
            return self.get_color(height_ratio, column_ratio)
        else:
            # Higher layers: rainbow colors washed toward white
            hue = self._adjusted_hue(column_ratio)
            # More white blend as layers increase
            white_blend = min(0.3 + layer * 0.2, 0.8)
            r, g, b = self._hue_to_rgb(hue)
            
            # Blend toward white
            r = int((r * (1 - white_blend) + white_blend) * 255)
            g = int((g * (1 - white_blend) + white_blend) * 255)
            b = int((b * (1 - white_blend) + white_blend) * 255)
            return self._apply_brightness(r, g, b)


class AutumnTheme(BaseTheme):
    """Deep brown (low) -> Burnt orange -> Golden yellow (high) with red accents - autumn foliage."""

    name = "autumn"
    description = "Deep brown (low) -> Burnt orange -> Golden yellow (high) - autumn foliage"
    gradient_axis = "height"
    badge_stops = (
        (0.0, (100, 40, 10)),
        (0.33, (155, 60, 15)),
        (0.66, (240, 120, 5)),
        (1.0, (255, 220, 20)),
    )

    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        ratio = height_ratio

        if ratio < 0.33:
            # Deep brown -> Burnt red-brown
            norm = ratio / 0.33
            r = int(100 + 55 * norm)   # 100 -> 155
            g = int(40 + 20 * norm)    # 40 -> 60
            b = int(10 + 5 * norm)     # 10 -> 15
        elif ratio < 0.66:
            # Burnt red-brown -> Burnt orange with red touch
            norm = (ratio - 0.33) / 0.33
            r = int(155 + 85 * norm)   # 155 -> 240
            g = int(60 + 60 * norm)    # 60 -> 120
            b = int(15 - 10 * norm)    # 15 -> 5
        else:
            # Burnt orange -> Golden yellow
            norm = (ratio - 0.66) / 0.34
            r = int(240 + 15 * norm)   # 240 -> 255
            g = int(120 + 100 * norm)  # 120 -> 220
            b = int(5 + 15 * norm)     # 5 -> 20

        return self._apply_brightness(r, g, b)

    def get_overflow_color(self, layer: int, height_ratio: float, column_ratio: float = 0.0, frame: int = 0, bar_ratio: float = 0.0) -> Tuple[int, int, int]:
        """Autumn overflow: Crimson red -> Bright gold -> Warm white."""
        if layer == 0:
            return self.get_color(height_ratio, column_ratio)
        elif layer == 1:
            # Second layer: crimson red -> bright gold
            r = 255
            g = int(50 + 170 * height_ratio)   # 50 -> 220
            b = int(20 * height_ratio)          # 0 -> 20
        else:
            # Higher layers: bright gold -> warm white
            r = 255
            g = int(220 + 35 * height_ratio)    # 220 -> 255
            b = int(20 + 180 * height_ratio)    # 20 -> 200
        return self._apply_brightness(r, g, b)


class DynamicLateralGradientTheme(BaseTheme):
    """Animated full-spectrum theme with horizontal and vertical hue spread."""

    name = "dynamic_lateral_gradient"
    description = "Animated full-spectrum cycling with lateral gradient drift"
    badge_stops = RainbowTheme.badge_stops

    def __init__(
        self,
        brightness_boost: float = 1.0,
        start_hue: float | None = None,
        cycle_speed: float = 0.06,
        saturation: float = 1.0,
        value: float = 1.0,
        column_spread: float = 0.35,
        height_spread: float = 0.15,
    ):
        """
        Initialize dynamic lateral gradient theme.

        Args:
            brightness_boost: Overall brightness multiplier.
            start_hue: Initial hue 0.0-1.0 (None picks random start color).
            cycle_speed: Hue cycles per second.
            saturation: HSV saturation 0.0-1.0.
            value: HSV value/brightness 0.0-1.0 before boost.
            column_spread: Extra hue shift across columns (0.0-1.0).
            height_spread: Extra hue shift across bar height (0.0-1.0).
        """
        super().__init__(brightness_boost=brightness_boost)
        self.start_hue = random.random() if start_hue is None else start_hue % 1.0
        self.cycle_speed = max(0.0, cycle_speed)
        self.saturation = min(1.0, max(0.0, saturation))
        self.value = min(1.0, max(0.0, value))
        self.column_spread = column_spread
        self.height_spread = height_spread
        self._start_time = time.perf_counter()
        self._elapsed_offset = 0.0
        self.frozen = False

    def _elapsed_seconds(self) -> float:
        """Return animation elapsed time, respecting freeze state."""
        if self.frozen:
            return self._elapsed_offset
        return self._elapsed_offset + (time.perf_counter() - self._start_time)

    def adjust_cycle_speed(self, delta: float) -> float:
        """Adjust cycle speed and return the new speed."""
        self.cycle_speed = max(0.0, self.cycle_speed + delta)
        return self.cycle_speed

    def reseed_start_hue(self, start_hue: float | None = None) -> float:
        """Set a new start hue (or random) while preserving current freeze/running state."""
        self.start_hue = random.random() if start_hue is None else start_hue % 1.0
        self._start_time = time.perf_counter()
        self._elapsed_offset = 0.0
        return self.start_hue

    def toggle_frozen(self) -> bool:
        """Toggle animation freeze state and return new state."""
        if self.frozen:
            self.frozen = False
            self._start_time = time.perf_counter()
        else:
            self._elapsed_offset = self._elapsed_seconds()
            self.frozen = True
        return self.frozen

    def _animated_hue(self, height_ratio: float, column_ratio: float, layer_shift: float = 0.0) -> float:
        """Compute hue for the current time and spatial position."""
        elapsed = self._elapsed_seconds()
        base = self.start_hue + (elapsed * self.cycle_speed)
        spatial = (column_ratio * self.column_spread) + (height_ratio * self.height_spread)
        return (base + spatial + layer_shift) % 1.0

    def get_color(self, height_ratio: float, column_ratio: float = 0.0) -> Tuple[int, int, int]:
        hue = self._animated_hue(height_ratio, column_ratio)
        r_f, g_f, b_f = colorsys.hsv_to_rgb(hue, self.saturation, self.value)
        return self._apply_brightness(int(r_f * 255), int(g_f * 255), int(b_f * 255))

    def get_overflow_color(
        self,
        layer: int,
        height_ratio: float,
        column_ratio: float = 0.0,
        frame: int = 0,
        bar_ratio: float = 0.0,
    ) -> Tuple[int, int, int]:
        # Shift each overflow layer to keep stacked layers visually distinct.
        hue = self._animated_hue(height_ratio, column_ratio, layer_shift=layer * 0.12)
        r_f, g_f, b_f = colorsys.hsv_to_rgb(hue, self.saturation, self.value)
        return self._apply_brightness(int(r_f * 255), int(g_f * 255), int(b_f * 255))


class DynamicTheme(DynamicLateralGradientTheme):
    """Animated full-spectrum theme with horizontal consistency (no column hue drift)."""

    name = "dynamic"
    description = "Animated full-spectrum cycling with horizontally consistent color"
    gradient_axis = "height"

    def __init__(
        self,
        brightness_boost: float = 1.0,
        start_hue: float | None = None,
        cycle_speed: float = 0.06,
        saturation: float = 1.0,
        value: float = 1.0,
        height_spread: float = 0.15,
    ):
        super().__init__(
            brightness_boost=brightness_boost,
            start_hue=start_hue,
            cycle_speed=cycle_speed,
            saturation=saturation,
            value=value,
            column_spread=0.0,
            height_spread=height_spread,
        )

