"""Small reusable Tkinter widgets styled to match the active theme.

Tkinter's stock widgets look dated, so these thin wrappers apply flat styling,
hover states and rounded-ish framing consistently across the app.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from src.ui.theme import Theme


class FlatButton(tk.Frame):
    """A flat, themed button with a hover state.

    Built from a Frame + Label rather than ``tk.Button`` because Tk buttons
    ignore background colour on macOS and add an unwanted bevel on Windows.
    """

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], None],
        theme: Theme,
        primary: bool = False,
        width: int | None = None,
        **kwargs: object,
    ) -> None:
        """
        Args:
            parent: Parent widget.
            text: Button label.
            command: Called on click.
            theme: Palette to style with.
            primary: Whether to use the accent (filled) style.
            width: Optional fixed character width.
        """
        self.theme = theme
        self.primary = primary
        self.command = command

        background = theme.accent if primary else theme.surface_alt
        super().__init__(parent, bg=background, cursor="hand2",
                         highlightthickness=1, highlightbackground=theme.border, **kwargs)  # type: ignore[arg-type]

        foreground = "#ffffff" if primary else theme.text
        self.label = tk.Label(
            self, text=text, bg=background, fg=foreground,
            font=("Segoe UI", 9, "bold" if primary else "normal"),
            padx=14, pady=7, cursor="hand2",
        )
        if width:
            self.label.configure(width=width)
        self.label.pack(fill="both", expand=True)

        for widget in (self, self.label):
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def _on_click(self, _event: tk.Event) -> None:
        self.command()

    def _on_enter(self, _event: tk.Event) -> None:
        colour = self.theme.accent_alt if self.primary else self.theme.border
        self.configure(bg=colour)
        self.label.configure(bg=colour)

    def _on_leave(self, _event: tk.Event) -> None:
        colour = self.theme.accent if self.primary else self.theme.surface_alt
        self.configure(bg=colour)
        self.label.configure(bg=colour)

    def set_text(self, text: str) -> None:
        """Change the button label."""
        self.label.configure(text=text)

    def apply_theme(self, theme: Theme) -> None:
        """Restyle the button for a new theme."""
        self.theme = theme
        background = theme.accent if self.primary else theme.surface_alt
        foreground = "#ffffff" if self.primary else theme.text
        self.configure(bg=background, highlightbackground=theme.border)
        self.label.configure(bg=background, fg=foreground)


class ConfidenceBar(tk.Canvas):
    """A slim progress indicator for hand-detection confidence."""

    def __init__(self, parent: tk.Misc, theme: Theme, width: int = 180, height: int = 8) -> None:
        """
        Args:
            parent: Parent widget.
            theme: Palette to style with.
            width: Bar width in pixels.
            height: Bar height in pixels.
        """
        super().__init__(parent, width=width, height=height, bg=theme.surface,
                         highlightthickness=0, bd=0)
        self.theme = theme
        self._width = width
        self._height = height
        self._value = 0.0
        self._redraw()

    def set_value(self, value: float) -> None:
        """Update the bar.

        Args:
            value: Confidence from 0.0 to 1.0.
        """
        self._value = max(0.0, min(1.0, value))
        self._redraw()

    def apply_theme(self, theme: Theme) -> None:
        """Restyle for a new theme."""
        self.theme = theme
        self.configure(bg=theme.surface)
        self._redraw()

    def _redraw(self) -> None:
        """Repaint the track and the filled portion."""
        self.delete("all")
        self.create_rectangle(0, 0, self._width, self._height,
                              fill=self.theme.border, outline="")
        filled = int(self._width * self._value)
        if filled > 0:
            colour = (
                self.theme.success if self._value >= 0.75
                else self.theme.warning if self._value >= 0.5
                else self.theme.error
            )
            self.create_rectangle(0, 0, filled, self._height, fill=colour, outline="")


class StatusChip(tk.Frame):
    """A small label + value pair used in the status bar."""

    def __init__(self, parent: tk.Misc, label: str, value: str, theme: Theme) -> None:
        """
        Args:
            parent: Parent widget.
            label: Static caption, e.g. ``"FPS"``.
            value: Initial value text.
            theme: Palette to style with.
        """
        super().__init__(parent, bg=theme.surface)
        self.theme = theme
        self.caption = tk.Label(self, text=label, bg=theme.surface, fg=theme.text_dimmer,
                                font=("Consolas", 8))
        self.value = tk.Label(self, text=value, bg=theme.surface, fg=theme.text,
                              font=("Consolas", 11, "bold"))
        self.caption.pack(anchor="w")
        self.value.pack(anchor="w")

    def set_value(self, value: str, colour: str | None = None) -> None:
        """Update the displayed value and optionally its colour."""
        self.value.configure(text=value, fg=colour or self.theme.text)

    def apply_theme(self, theme: Theme) -> None:
        """Restyle for a new theme."""
        self.theme = theme
        self.configure(bg=theme.surface)
        self.caption.configure(bg=theme.surface, fg=theme.text_dimmer)
        self.value.configure(bg=theme.surface, fg=theme.text)
