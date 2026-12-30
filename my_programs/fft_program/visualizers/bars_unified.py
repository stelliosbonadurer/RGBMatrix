"""
Unified bar graph visualizer for FFT display.

Combines standard and overflow modes with gradient toggle.

Press 'g' to toggle gradient mode, 'o' to toggle overflow mode, and 'f' for full mode.
"""
from typing import Optional
import numpy as np  # type: ignore

from .base import BaseVisualizer
from .lines import LineDrawer, line_drawer


class BarsUnifiedVisualizer(BaseVisualizer):
    """
    Unified bar graph visualization with configurable modes.
    
    Modes:
    - Gradient OFF (uniform): One color per bar based on total height
    - Gradient ON: Per-pixel gradient within each bar
    - Overflow OFF: Bars clamped to display height
    - Overflow ON: Bars can exceed height with layered colors
    - Full: Full screen with gradient scaled by FFT data
    """
    
    name = "bars"
    description = "Vertical bars (g=gradient, o=overflow, f=full)"
    
    def __init__(self, width: int, height: int, settings):
        super().__init__(width, height, settings)
        
        self.gradient_mode = getattr(settings, 'gradient_enabled', False)
        self.overflow_mode = settings.overflow.enabled
        self.bars_enabled = True  # Can be toggled to show only peaks
        self.full_mode = False    # Full mode: entire screen lit, gradient scaled by FFT

        # For a height gradient's rows (see _draw_row_lines), all columns by rows.
        self._rows = np.arange(height)[:, None]
        self._totals = np.zeros(width)
        self._heights = np.zeros(width, np.int64)
        self._tops = np.zeros(width, np.int64)
        self._boundaries = np.zeros(width, np.int64)
        self._inside = np.zeros((height, width), np.bool_)
        self._edges = np.zeros((height, width + 1), np.bool_)
        # The layer each pixel shows, plus one; 0 is unlit, as is a margin each side.
        self._keys = np.zeros((height, width + 2), np.int64)
    
    def toggle_gradient(self) -> bool:
        """Toggle gradient mode. Returns new state."""
        self.gradient_mode = not self.gradient_mode
        return self.gradient_mode
    
    def toggle_overflow(self) -> bool:
        """Toggle overflow mode. Returns new state."""
        self.overflow_mode = not self.overflow_mode
        return self.overflow_mode
    
    def toggle_peak(self) -> bool:
        """Peak mode is owned by the global peak setting."""
        return False
    
    def toggle_bars(self) -> bool:
        """Toggle bar drawing. Returns new state."""
        self.bars_enabled = not self.bars_enabled
        return self.bars_enabled
    
    def toggle_full(self) -> bool:
        """Toggle full mode. Returns new state."""
        self.full_mode = not self.full_mode
        return self.full_mode
    
    def draw(
        self,
        canvas,
        smoothed_bars: np.ndarray,
        peak_heights: Optional[np.ndarray] = None,
    ) -> None:
        """
        Draw vertical bars with configurable gradient and overflow.
        
        Args:
            canvas: RGB matrix canvas to draw on
            smoothed_bars: Normalized bar values (0-1)
            peak_heights: Optional peak indicator positions (0-1)
        """
        if self.theme is None:
            raise RuntimeError("Theme not set. Call set_theme() before draw().")
        
        canvas.Clear()
        self.draw_layer(canvas, smoothed_bars, peak_heights)

    def draw_layer(
        self,
        canvas,
        smoothed_bars: np.ndarray,
        peak_heights: Optional[np.ndarray] = None,
    ) -> None:
        """Draw bars without clearing an ordered plan's shared target."""

        del peak_heights
        if self.theme is None:
            raise RuntimeError("Theme not set. Call set_theme() before draw().")
        
        height = self.height
        shadow_enabled = self.settings.shadow.enabled and self.shadow_buffer is not None
        
        # Full mode: draw full screen with gradient scaled by FFT data
        if self.full_mode:
            num_bins = len(smoothed_bars)
            self._draw_full(canvas, smoothed_bars, num_bins, height)
            return
        
        # Decay shadow buffer once per frame (vectorized)
        if shadow_enabled:
            self.decay_shadow()
            self._draw_shadows(canvas, height)
        
        # Skip bar drawing if disabled (peaks-only mode)
        if not self.bars_enabled:
            return
        
        # Shadows remember each pixel, so they keep the pixel loops.
        line = None if shadow_enabled else line_drawer(canvas)
        if line is not None:
            axis = self.theme.gradient_axis if self.gradient_mode else "column"
            if axis == "column":
                self._draw_column_lines(canvas, line, smoothed_bars)
                return
            if axis == "height":
                self._draw_row_lines(canvas, line, smoothed_bars)
                return

        num_bins = len(smoothed_bars)
        for i, raw_ratio in enumerate(smoothed_bars):
            if np.isnan(raw_ratio):
                raw_ratio = 0.0

            column_ratio = i / num_bins

            if self.overflow_mode:
                self._draw_bar_overflow(canvas, i, raw_ratio, column_ratio, height, shadow_enabled)
            else:
                self._draw_bar_standard(canvas, i, raw_ratio, column_ratio, height, shadow_enabled)
    
    def _draw_column_lines(self, canvas, line: LineDrawer, smoothed_bars: np.ndarray) -> None:
        """Bars whose color doesn't change with height: one line each, or two where a
        column gradient overflows."""
        theme, height, overflow = self.theme, self.height, self.overflow_mode
        num_bins = len(smoothed_bars)
        for col, ratio in enumerate(smoothed_bars.tolist()):
            # Also false for NaN.
            total = int(ratio * height) if ratio > 0.0 else 0
            if total <= 0:
                continue
            column_ratio = col / num_bins
            visible = min(total, height)
            if not overflow:
                # The array's own float32, as the pixel loop passes it: the same rounding.
                color = theme.get_color(min(1.0, smoothed_bars[col]), column_ratio)
                line(canvas, col, height - visible, col, height - 1, color)
                continue
            layer = (total - 1) // height
            boundary = (total - 1) % height + 1  # rows below it show the top layer
            color = theme.get_overflow_color(
                layer, (boundary - 1) / height, column_ratio, self.frame_count, ratio
            )
            if not self.gradient_mode:
                boundary = visible
            line(canvas, col, height - boundary, col, height - 1, color)
            if boundary < visible:
                color = theme.get_overflow_color(
                    layer - 1, 0.0, column_ratio, self.frame_count, ratio
                )
                line(canvas, col, height - visible, col, height - 1 - boundary, color)

    def _draw_row_lines(self, canvas, line: LineDrawer, smoothed_bars: np.ndarray) -> None:
        """A height gradient: each row is one color per layer, so one line spans every
        neighboring bar that shows it.

        Allocates the runs' positions and layers, a few hundred numbers at most.
        """
        theme, height = self.theme, self.height
        totals, tops, boundaries, inside = (
            self._totals, self._tops, self._boundaries, self._inside
        )
        np.fmax(smoothed_bars, 0.0, out=totals)  # NaN becomes 0
        if not self.overflow_mode:
            np.minimum(totals, 1.0, out=totals)
        np.multiply(totals, height, out=totals)
        np.copyto(self._heights, totals, casting="unsafe")
        # Rows below ``boundary`` show the bar's top layer, those above it the one below.
        np.subtract(self._heights, 1, out=boundaries)
        np.floor_divide(boundaries, height, out=tops)
        np.remainder(boundaries, height, out=boundaries)
        np.add(boundaries, 1, out=boundaries)
        keys = self._keys[:, 1:-1]
        np.less(self._rows, boundaries, out=inside)
        np.add(tops, inside, out=keys)
        np.less(self._rows, self._heights, out=inside)
        np.multiply(keys, inside, out=keys)

        np.not_equal(self._keys[:, 1:], self._keys[:, :-1], out=self._edges)
        rows, starts = np.nonzero(self._edges)
        layers = self._keys[rows, starts + 1].tolist()
        rows, starts = rows.tolist(), starts.tolist()
        colors: dict = {}
        for index, key in enumerate(layers):
            if key == 0:
                continue  # where a run ended
            row = rows[index]
            color = colors.get((key, row))
            if color is None:
                color = colors[key, row] = (
                    theme.get_overflow_color(key - 1, row / height, 0.0, self.frame_count)
                    if self.overflow_mode else theme.get_color(row / height)
                )
            y = height - 1 - row
            # Every run ends at the next edge: the right margin is unlit.
            line(canvas, starts[index], y, starts[index + 1] - 1, y, color)

    def _draw_full(self, canvas, smoothed_bars: np.ndarray, num_bins: int, height: int) -> None:
        """
        Draw full mode: entire screen lit with crossfade at bar height.
        
        - Top color from top of screen down to (bar_height + 10)
        - Crossfade zone from (bar_height + 10) to (bar_height - 10)
        - Base color from (bar_height - 10) to bottom
        """
        fade_radius = 10  # pixels above and below bar height for crossfade
        
        # Clean and clamp bar values once
        bar_values = np.nan_to_num(smoothed_bars, nan=0.0)
        bar_values = np.clip(bar_values, 0.0, 1.0)
        
        for col in range(num_bins):
            bar_value = bar_values[col]
            column_ratio = col / num_bins
            
            # Get top and base colors for this column
            top_r, top_g, top_b = self.theme.get_color(1.0, column_ratio)
            base_r, base_g, base_b = self.theme.get_color(0.0, column_ratio)
            
            # Calculate bar height in pixels (j index, 0=bottom)
            bar_height_px = int(bar_value * (height - 1))
            
            # Define crossfade zone boundaries (in j coordinates, 0=bottom)
            fade_top = bar_height_px + fade_radius  # above this = top color
            fade_bottom = bar_height_px - fade_radius  # below this = base color
            
            for j in range(height):
                y = height - 1 - j  # screen y coordinate
                
                if j >= fade_top:
                    # Above crossfade zone: top color
                    r, g, b = top_r, top_g, top_b
                elif j <= fade_bottom:
                    # Below crossfade zone: base color
                    r, g, b = base_r, base_g, base_b
                else:
                    # In crossfade zone: blend between base and top
                    # fade_t goes from 0 (at fade_bottom) to 1 (at fade_top)
                    fade_t = (j - fade_bottom) / (fade_top - fade_bottom)
                    r = int(base_r + (top_r - base_r) * fade_t)
                    g = int(base_g + (top_g - base_g) * fade_t)
                    b = int(base_b + (top_b - base_b) * fade_t)
                
                canvas.SetPixel(col, y, r, g, b)
    
    def _draw_shadows(self, canvas, height: int) -> None:
        """Draw shadow pixels using sparse iteration."""
        shadow_i, shadow_j = np.nonzero(self.shadow_buffer)
        for idx in range(len(shadow_i)):
            i, j = shadow_i[idx], shadow_j[idx]
            shadow_val = self.shadow_buffer[i, j]
            y = height - 1 - j
            sc = self.shadow_colors[i, j]
            sr = int(sc[0] * shadow_val)
            sg = int(sc[1] * shadow_val)
            sb = int(sc[2] * shadow_val)
            canvas.SetPixel(i, y, sr, sg, sb)
    
    def _draw_bar_standard(
        self,
        canvas,
        col: int,
        bar_value: float,
        column_ratio: float,
        height: int,
        shadow_enabled: bool
    ) -> None:
        """Draw a standard bar (clamped to display height)."""
        # Clamp to 0-1 for standard mode
        bar_value = min(1.0, max(0.0, bar_value))
        bar_height = int(bar_value * height)
        
        if bar_height <= 0:
            return
        
        if self.gradient_mode:
            # Per-pixel gradient
            for j in range(bar_height):
                y = height - 1 - j
                height_ratio = j / height
                r, g, b = self.theme.get_color(height_ratio, column_ratio)
                canvas.SetPixel(col, y, r, g, b)
                
                if shadow_enabled:
                    self.shadow_buffer[col, j] = 1.0
                    self.shadow_colors[col, j] = (r, g, b)
        else:
            # Uniform color based on bar height
            r, g, b = self.theme.get_color(bar_value, column_ratio)
            
            for j in range(bar_height):
                y = height - 1 - j
                canvas.SetPixel(col, y, r, g, b)
                
                if shadow_enabled:
                    self.shadow_buffer[col, j] = 1.0
                    self.shadow_colors[col, j] = (r, g, b)
    
    def _draw_bar_overflow(
        self,
        canvas,
        col: int,
        raw_ratio: float,
        column_ratio: float,
        height: int,
        shadow_enabled: bool
    ) -> None:
        """Draw a bar with overflow stacking."""
        total_pixels = int(raw_ratio * height)
        
        if total_pixels <= 0:
            return
        
        if self.gradient_mode:
            # Optimized: draw each pixel exactly once
            # Only at most 2 layers are ever visible on screen
            visible_pixels = min(total_pixels, height)
            
            # Calculate which layers are visible
            top_layer = (total_pixels - 1) // height
            remainder = total_pixels % height
            # boundary = where top layer ends (pixels 0 to boundary-1 are top layer)
            boundary = remainder if remainder > 0 else height
            
            for j in range(visible_pixels):
                y = height - 1 - j
                layer_ratio = j / height
                
                if j < boundary:
                    # This pixel shows the top layer
                    layer = top_layer
                else:
                    # This pixel shows the layer below
                    layer = top_layer - 1
                
                r, g, b = self.theme.get_overflow_color(
                    layer, layer_ratio, column_ratio, self.frame_count, raw_ratio
                )
                canvas.SetPixel(col, y, r, g, b)
                
                if shadow_enabled:
                    self.shadow_buffer[col, j] = 1.0
                    self.shadow_colors[col, j] = (r, g, b)
        else:
            # Uniform color mode: entire bar is one color
            # Color = what the top pixel would be in gradient mode
            # Calculate which layer and position the top pixel is in
            top_layer = (total_pixels - 1) // height
            top_position_in_layer = (total_pixels - 1) % height
            top_ratio = top_position_in_layer / height
            
            # Get the color for the top pixel
            r, g, b = self.theme.get_overflow_color(
                top_layer, top_ratio, column_ratio, self.frame_count, raw_ratio
            )
            
            # Draw entire visible portion with this single color
            visible_pixels = min(total_pixels, height)
            for j in range(visible_pixels):
                y = height - 1 - j
                canvas.SetPixel(col, y, r, g, b)
                
                if shadow_enabled:
                    self.shadow_buffer[col, j] = 1.0
                    self.shadow_colors[col, j] = (r, g, b)
