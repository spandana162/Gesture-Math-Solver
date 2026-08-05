"""Heads-up display drawn directly onto the camera frame.

This replaces the two bare ``cv.putText`` calls in the original prototype with a
composited overlay: translucent panels, a live expression readout, status chips
for FPS and camera state, a confidence meter, and an animated fingertip cursor.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import cv2 as cv
import numpy as np

from src.ui.theme import Theme

#: How long a ripple takes to expand and fade, in seconds.
_RIPPLE_DURATION: float = 0.6

#: Font used consistently across the overlay.
_FONT = cv.FONT_HERSHEY_SIMPLEX


@dataclass
class Ripple:
    """An expanding circle emitted when a gesture is recognised.

    Attributes:
        x: Centre x in pixels.
        y: Centre y in pixels.
        born: ``time.time()`` when the ripple started.
    """

    x: int
    y: int
    born: float = field(default_factory=time.time)

    @property
    def progress(self) -> float:
        """Animation progress from 0.0 (new) to 1.0 (finished)."""
        return min(1.0, (time.time() - self.born) / _RIPPLE_DURATION)

    @property
    def is_alive(self) -> bool:
        """Whether the ripple still has frames left to draw."""
        return self.progress < 1.0


class OverlayRenderer:
    """Draws the HUD onto BGR frames.

    Example:
        >>> renderer = OverlayRenderer(theme)
        >>> frame = renderer.render(frame, expression="2+2", result="4", fps=30.0)
    """

    def __init__(self, theme: Theme) -> None:
        """
        Args:
            theme: Palette to draw with. Swap via :meth:`set_theme`.
        """
        self.theme = theme
        self._ripples: list[Ripple] = []

    def set_theme(self, theme: Theme) -> None:
        """Switch the palette used for subsequent frames."""
        self.theme = theme

    def add_ripple(self, x: int, y: int) -> None:
        """Emit a ripple at a pixel position.

        Args:
            x: Centre x in pixels.
            y: Centre y in pixels.
        """
        self._ripples.append(Ripple(x, y))
        # Cap the list so a burst of gestures cannot grow it without bound.
        if len(self._ripples) > 8:
            self._ripples = self._ripples[-8:]

    # ------------------------------------------------------------------
    # Composition
    # ------------------------------------------------------------------
    def render(
        self,
        frame: np.ndarray,
        expression: str = "",
        result: str = "",
        fps: float = 0.0,
        confidence: float = 0.0,
        hands_detected: int = 0,
        active_gesture: str = "",
        status_message: str = "",
        is_error: bool = False,
        fingertips: list[tuple[int, int]] | None = None,
    ) -> np.ndarray:
        """Draw the complete HUD onto a copy of the frame.

        Args:
            frame: The BGR camera frame.
            expression: Expression entered so far.
            result: Latest computed result.
            fps: Current frames per second.
            confidence: Hand-detection confidence, 0.0-1.0.
            hands_detected: Number of visible hands.
            active_gesture: Label of the most recent gesture.
            status_message: Message shown in the status strip.
            is_error: Whether ``status_message`` is an error.
            fingertips: Index-fingertip pixel positions to draw cursors at.

        Returns:
            A new frame with the overlay composited on top.
        """
        canvas = frame.copy()
        height, width = canvas.shape[:2]

        self._draw_ripples(canvas)
        if fingertips:
            for x, y in fingertips:
                self._draw_cursor(canvas, x, y)

        self._draw_top_bar(canvas, width, fps, confidence, hands_detected)
        self._draw_expression_panel(canvas, width, height, expression, result)
        self._draw_status_strip(canvas, width, height, active_gesture, status_message, is_error)
        return canvas

    # ------------------------------------------------------------------
    # HUD sections
    # ------------------------------------------------------------------
    def _draw_top_bar(
        self, canvas: np.ndarray, width: int, fps: float, confidence: float, hands: int
    ) -> None:
        """Draw the status chips and confidence meter along the top."""
        self._panel(canvas, (0, 0), (width, 74), alpha=0.55)

        # Camera status chip: green dot means frames are arriving.
        cv.circle(canvas, (24, 26), 6, self._bgr(self.theme.success), -1)
        self._text(canvas, "CAMERA LIVE", (40, 31), 0.46, self.theme.text)

        # FPS chip, coloured by how healthy the frame rate is.
        fps_colour = (
            self.theme.success if fps >= 20 else self.theme.warning if fps >= 12 else self.theme.error
        )
        self._text(canvas, f"{fps:5.1f} FPS", (width - 250, 31), 0.5, fps_colour)

        # Hand counter.
        hand_label = f"{hands} HAND{'S' if hands != 1 else ''}"
        hand_colour = self.theme.text if hands else self.theme.text_dimmer
        self._text(canvas, hand_label, (width - 130, 31), 0.5, hand_colour)

        # Confidence meter: a rounded track with a filled bar.
        self._text(canvas, "CONFIDENCE", (24, 60), 0.4, self.theme.text_dim)
        bar_x, bar_y, bar_w, bar_h = 132, 51, width - 300, 11
        cv.rectangle(canvas, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h),
                     self._bgr(self.theme.border), -1)
        filled = int(bar_w * max(0.0, min(1.0, confidence)))
        if filled:
            meter_colour = (
                self.theme.success if confidence >= 0.75
                else self.theme.warning if confidence >= 0.5
                else self.theme.error
            )
            cv.rectangle(canvas, (bar_x, bar_y), (bar_x + filled, bar_y + bar_h),
                         self._bgr(meter_colour), -1)
        self._text(canvas, f"{confidence * 100:3.0f}%", (bar_x + bar_w + 12, bar_y + 10),
                   0.44, self.theme.text)

    def _draw_expression_panel(
        self, canvas: np.ndarray, width: int, height: int, expression: str, result: str
    ) -> None:
        """Draw the large expression and result readout.

        Expression sits on the left and result on the right of a single band, so
        neither can overflow into the status strip below no matter how long the
        text gets.
        """
        panel_top = height - 150
        panel_bottom = height - 46
        self._panel(canvas, (0, panel_top), (width, panel_bottom), alpha=0.62)

        # Reserve the right-hand third for the result so the two never collide.
        result_zone_x = int(width * 0.62)

        # --- Left: the expression ---------------------------------------
        self._text(canvas, "EXPRESSION", (24, panel_top + 28), 0.42, self.theme.text_dim)
        shown = expression or "-"
        # Trim from the left so the most recent input stays visible.
        max_chars = max(8, int((result_zone_x - 48) / 22))
        if len(shown) > max_chars:
            shown = "..." + shown[-(max_chars - 3):]
        self._text(canvas, shown, (24, panel_top + 76), 1.05, self.theme.text, thickness=2)

        # --- Right: the result ------------------------------------------
        if result:
            self._text(canvas, "RESULT", (result_zone_x, panel_top + 28), 0.42,
                       self.theme.text_dim)
            display = result if len(result) <= 12 else result[:11] + "..."
            self._text(canvas, f"= {display}", (result_zone_x, panel_top + 80), 1.15,
                       self.theme.overlay_accent, thickness=3, use_bgr=True)

    def _draw_status_strip(
        self,
        canvas: np.ndarray,
        width: int,
        height: int,
        active_gesture: str,
        status_message: str,
        is_error: bool,
    ) -> None:
        """Draw the bottom strip showing the active gesture and any message."""
        self._panel(canvas, (0, height - 46), (width, height), alpha=0.75)

        if active_gesture:
            self._text(canvas, f"GESTURE: {active_gesture}", (24, height - 17), 0.52,
                       self.theme.overlay_accent, use_bgr=True)

        if status_message:
            colour = self.theme.error if is_error else self.theme.text_dim
            (text_w, _), _ = cv.getTextSize(status_message, _FONT, 0.5, 1)
            self._text(canvas, status_message, (width - text_w - 24, height - 17), 0.5, colour)

    # ------------------------------------------------------------------
    # Cursor and ripples
    # ------------------------------------------------------------------
    def _draw_cursor(self, canvas: np.ndarray, x: int, y: int) -> None:
        """Draw a glowing dot at a fingertip.

        The glow is built from progressively larger, fainter circles blended
        into the frame, which reads as a soft halo rather than a hard ring.
        """
        colour = self.theme.cursor
        glow = canvas.copy()
        for radius, weight in ((22, 0.10), (15, 0.16), (9, 0.28)):
            cv.circle(glow, (x, y), radius, colour, -1)
            cv.addWeighted(glow, weight, canvas, 1 - weight, 0, canvas)
            glow = canvas.copy()
        cv.circle(canvas, (x, y), 5, colour, -1)
        cv.circle(canvas, (x, y), 5, (255, 255, 255), 1)

    def _draw_ripples(self, canvas: np.ndarray) -> None:
        """Draw and retire the active ripples."""
        self._ripples = [r for r in self._ripples if r.is_alive]
        for ripple in self._ripples:
            progress = ripple.progress
            radius = int(18 + progress * 46)          # Expands outward.
            alpha = max(0.0, 0.55 * (1.0 - progress))  # Fades as it grows.
            if alpha <= 0.01:
                continue
            layer = canvas.copy()
            cv.circle(layer, (ripple.x, ripple.y), radius, self.theme.cursor, 2)
            cv.addWeighted(layer, alpha, canvas, 1 - alpha, 0, canvas)

    # ------------------------------------------------------------------
    # Primitives
    # ------------------------------------------------------------------
    def _panel(
        self,
        canvas: np.ndarray,
        top_left: tuple[int, int],
        bottom_right: tuple[int, int],
        alpha: float = 0.6,
    ) -> None:
        """Blend a translucent rectangle into the frame."""
        layer = canvas.copy()
        cv.rectangle(layer, top_left, bottom_right, self.theme.overlay_bg, -1)
        cv.addWeighted(layer, alpha, canvas, 1 - alpha, 0, canvas)

    def _text(
        self,
        canvas: np.ndarray,
        text: str,
        origin: tuple[int, int],
        scale: float,
        colour: str | tuple[int, int, int],
        thickness: int = 1,
        use_bgr: bool = False,
    ) -> None:
        """Draw text with a subtle shadow so it stays legible on any background."""
        bgr = colour if use_bgr else self._bgr(colour)  # type: ignore[arg-type]
        shadow_origin = (origin[0] + 1, origin[1] + 1)
        cv.putText(canvas, text, shadow_origin, _FONT, scale, (0, 0, 0), thickness + 1, cv.LINE_AA)
        cv.putText(canvas, text, origin, _FONT, scale, bgr, thickness, cv.LINE_AA)

    @staticmethod
    def _bgr(hex_colour: str) -> tuple[int, int, int]:
        """Convert a ``#rrggbb`` string to an OpenCV BGR tuple.

        Args:
            hex_colour: Colour in hex form.

        Returns:
            The equivalent ``(blue, green, red)`` tuple.
        """
        value = hex_colour.lstrip("#")
        red, green, blue = (int(value[i : i + 2], 16) for i in (0, 2, 4))
        return (blue, green, red)


def fingertip_pixels(hand_data: list, width: int, height: int) -> list[tuple[int, int]]:
    """Convert index-fingertip landmarks to pixel coordinates.

    Args:
        hand_data: ``(landmarks, label)`` pairs from the camera.
        width: Frame width in pixels.
        height: Frame height in pixels.

    Returns:
        One ``(x, y)`` pair per detected hand.
    """
    points: list[tuple[int, int]] = []
    for landmarks, _label in hand_data:
        tip = landmarks.landmark[8]  # Landmark 8 is the index fingertip.
        points.append((int(tip.x * width), int(tip.y * height)))
    return points
