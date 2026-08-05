"""Animated loading screen shown while the camera and model start up.

The splash owns its own ``Toplevel`` and drives a short animation on Tk's event
loop. Callers push progress into it via :meth:`set_stage` as each startup step
completes, so the messages reflect real work rather than a fake timer.
"""

from __future__ import annotations

import math
import tkinter as tk
from typing import Callable

from src.ui.theme import Theme

#: The startup steps, in order, with the progress fraction each represents.
STARTUP_STAGES: tuple[tuple[str, float], ...] = (
    ("Initializing Camera", 0.30),
    ("Loading AI Model", 0.70),
    ("Ready", 1.0),
)


class SplashScreen:
    """A borderless, centred loading window with a spinner and progress bar."""

    def __init__(self, root: tk.Tk, theme: Theme, width: int = 460, height: int = 300) -> None:
        """
        Args:
            root: The (hidden) application root window.
            theme: Palette to style with.
            width: Splash width in pixels.
            height: Splash height in pixels.
        """
        self.root = root
        self.theme = theme
        self.width = width
        self.height = height

        self._progress = 0.0
        self._target = 0.0
        self._angle = 0.0
        self._message = "Starting up"
        self._closed = False

        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)  # No title bar: looks like a real splash.
        self.window.configure(bg=theme.bg)
        self._centre()

        self.canvas = tk.Canvas(self.window, width=width, height=height,
                                bg=theme.bg, highlightthickness=1,
                                highlightbackground=theme.border)
        self.canvas.pack(fill="both", expand=True)

        self._animate()

    def _centre(self) -> None:
        """Position the splash in the middle of the screen."""
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        x = (screen_w - self.width) // 2
        y = (screen_h - self.height) // 2
        self.window.geometry(f"{self.width}x{self.height}+{x}+{y}")

    def set_stage(self, index: int) -> None:
        """Advance to a named startup stage.

        Args:
            index: Index into :data:`STARTUP_STAGES`.
        """
        if 0 <= index < len(STARTUP_STAGES):
            self._message, self._target = STARTUP_STAGES[index]

    def set_message(self, message: str, progress: float | None = None) -> None:
        """Set an arbitrary message, e.g. an error during startup.

        Args:
            message: Text to display.
            progress: Optional progress fraction to animate toward.
        """
        self._message = message
        if progress is not None:
            self._target = max(0.0, min(1.0, progress))

    def _animate(self) -> None:
        """Repaint one animation frame and schedule the next."""
        if self._closed:
            return

        # Ease the bar toward its target so progress never jumps.
        self._progress += (self._target - self._progress) * 0.12
        self._angle = (self._angle + 6) % 360

        self.canvas.delete("all")
        centre_x = self.width // 2

        self._draw_logo(centre_x, 96)
        self.canvas.create_text(centre_x, 168, text="GESTURE MATH SOLVER",
                                fill=self.theme.text, font=("Segoe UI", 14, "bold"))
        self.canvas.create_text(centre_x, 190, text="AI-Powered Hand Gesture Calculator",
                                fill=self.theme.text_dimmer, font=("Segoe UI", 8))

        # Progress track and fill.
        bar_x, bar_w, bar_y = 70, self.width - 140, 232
        self.canvas.create_rectangle(bar_x, bar_y, bar_x + bar_w, bar_y + 5,
                                     fill=self.theme.border, outline="")
        filled = int(bar_w * self._progress)
        if filled > 0:
            self.canvas.create_rectangle(bar_x, bar_y, bar_x + filled, bar_y + 5,
                                         fill=self.theme.accent, outline="")

        self.canvas.create_text(centre_x, 256, text=self._message,
                                fill=self.theme.text_dim, font=("Consolas", 9))
        self.canvas.create_text(centre_x, 274, text=f"{int(self._progress * 100)}%",
                                fill=self.theme.text_dimmer, font=("Consolas", 8))

        self.window.after(16, self._animate)  # ~60 fps.

    def _draw_logo(self, cx: int, cy: int) -> None:
        """Draw the rotating orbital spinner used as the logo."""
        # Static outer ring.
        self.canvas.create_oval(cx - 34, cy - 34, cx + 34, cy + 34,
                                outline=self.theme.border, width=2)

        # Rotating arc, drawn as a short bright segment.
        self.canvas.create_arc(cx - 34, cy - 34, cx + 34, cy + 34,
                               start=self._angle, extent=70, style="arc",
                               outline=self.theme.accent, width=3)

        # Three orbiting dots, evenly spaced.
        for offset in (0, 120, 240):
            radians = math.radians(self._angle + offset)
            dot_x = cx + 22 * math.cos(radians)
            dot_y = cy + 22 * math.sin(radians)
            self.canvas.create_oval(dot_x - 3, dot_y - 3, dot_x + 3, dot_y + 3,
                                    fill=self.theme.accent_alt, outline="")

        self.canvas.create_text(cx, cy, text="=", fill=self.theme.text,
                                font=("Segoe UI", 20, "bold"))

    def close(self, on_closed: Callable[[], None] | None = None) -> None:
        """Fade the splash out and destroy it.

        Args:
            on_closed: Optional callback fired once the window is gone.
        """
        if self._closed:
            return
        self._closed = True

        def fade(alpha: float = 1.0) -> None:
            """Step the window's alpha down, then destroy it."""
            if alpha <= 0.05:
                try:
                    self.window.destroy()
                except tk.TclError:
                    pass  # Already destroyed; nothing to do.
                if on_closed:
                    on_closed()
                return
            try:
                self.window.attributes("-alpha", alpha)
                self.window.after(16, lambda: fade(alpha - 0.08))
            except tk.TclError:
                if on_closed:
                    on_closed()

        fade()
