"""Side panels: gesture guide, calculation history, and workflow diagram.

Each panel is a self-contained ``tk.Frame`` that knows how to restyle itself
when the theme changes, so the main window only has to call ``apply_theme``.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable

from src.core.gesture import GESTURE_GUIDE
from src.core.workflow import PIPELINE
from src.features.history import HistoryManager
from src.ui.theme import Theme
from src.ui.widgets import FlatButton


class GestureGuidePanel(tk.Frame):
    """A scrollable reference of every supported gesture."""

    def __init__(self, parent: tk.Misc, theme: Theme) -> None:
        """
        Args:
            parent: Parent widget.
            theme: Palette to style with.
        """
        super().__init__(parent, bg=theme.surface, highlightthickness=1,
                         highlightbackground=theme.border)
        self.theme = theme
        self._rows: list[tuple[tk.Label, tk.Label]] = []
        self._build()

    def _build(self) -> None:
        """Create the header and one row per gesture."""
        self.header = tk.Label(self, text="GESTURE GUIDE", bg=self.theme.surface,
                               fg=self.theme.accent, font=("Segoe UI", 9, "bold"),
                               anchor="w", padx=14, pady=10)
        self.header.pack(fill="x")

        self.body = tk.Frame(self, bg=self.theme.surface)
        self.body.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        for gesture, description in GESTURE_GUIDE:
            row = tk.Frame(self.body, bg=self.theme.surface)
            row.pack(fill="x", pady=3)

            key = tk.Label(row, text=gesture, bg=self.theme.surface_alt, fg=self.theme.text,
                           font=("Consolas", 8, "bold"), width=13, anchor="w", padx=6, pady=3)
            key.pack(side="left")

            desc = tk.Label(row, text=description, bg=self.theme.surface, fg=self.theme.text_dim,
                            font=("Segoe UI", 8), anchor="w", justify="left", wraplength=170)
            desc.pack(side="left", padx=(8, 0), fill="x", expand=True)

            self._rows.append((key, desc))

    def apply_theme(self, theme: Theme) -> None:
        """Restyle the panel for a new theme."""
        self.theme = theme
        self.configure(bg=theme.surface, highlightbackground=theme.border)
        self.header.configure(bg=theme.surface, fg=theme.accent)
        self.body.configure(bg=theme.surface)
        for key, desc in self._rows:
            key.configure(bg=theme.surface_alt, fg=theme.text)
            desc.configure(bg=theme.surface, fg=theme.text_dim)
            key.master.configure(bg=theme.surface)  # type: ignore[union-attr]


class HistoryPanel(tk.Frame):
    """Shows recent calculations with clear and export actions."""

    def __init__(self, parent: tk.Misc, theme: Theme, history: HistoryManager,
                 on_change: Callable[[], None] | None = None) -> None:
        """
        Args:
            parent: Parent widget.
            theme: Palette to style with.
            history: The history store to display.
            on_change: Called after the history is mutated.
        """
        super().__init__(parent, bg=theme.surface, highlightthickness=1,
                         highlightbackground=theme.border)
        self.theme = theme
        self.history = history
        self.on_change = on_change
        self._build()
        self.refresh()

    def _build(self) -> None:
        """Create the header, list area and action buttons."""
        header = tk.Frame(self, bg=self.theme.surface)
        header.pack(fill="x", padx=14, pady=(10, 6))
        self.header_label = tk.Label(header, text="HISTORY", bg=self.theme.surface,
                                     fg=self.theme.accent, font=("Segoe UI", 9, "bold"))
        self.header_label.pack(side="left")
        self.count_label = tk.Label(header, text="0", bg=self.theme.surface,
                                    fg=self.theme.text_dimmer, font=("Consolas", 8))
        self.count_label.pack(side="right")
        self._header_frame = header

        # A Text widget gives us a scrollable, selectable log for free.
        self.listbox = tk.Text(self, bg=self.theme.surface_alt, fg=self.theme.text,
                               font=("Consolas", 8), height=10, bd=0,
                               highlightthickness=0, padx=10, pady=8, wrap="none",
                               state="disabled", cursor="arrow")
        self.listbox.pack(fill="both", expand=True, padx=14)

        actions = tk.Frame(self, bg=self.theme.surface)
        actions.pack(fill="x", padx=14, pady=10)
        self._actions_frame = actions

        self.clear_button = FlatButton(actions, "Clear", self._clear, self.theme)
        self.clear_button.pack(side="left", padx=(0, 6))
        self.export_button = FlatButton(actions, "Export", self._export, self.theme)
        self.export_button.pack(side="left")

    def refresh(self) -> None:
        """Redraw the list from the history store."""
        self.listbox.configure(state="normal")
        self.listbox.delete("1.0", "end")

        if self.history.count == 0:
            self.listbox.insert("end", "No calculations yet.\n\nMake a calculation to\nsee it here.")
        else:
            for entry in self.history:
                self.listbox.insert("end", f"{entry.display_time}  {entry.expression}\n")
                self.listbox.insert("end", f"           = {entry.result}\n\n")

        self.listbox.configure(state="disabled")
        self.count_label.configure(text=str(self.history.count))

    def _clear(self) -> None:
        """Clear the history after confirming with the user."""
        if self.history.count == 0:
            return
        if messagebox.askyesno("Clear History", "Delete all stored calculations?"):
            self.history.clear()
            self.refresh()
            if self.on_change:
                self.on_change()

    def _export(self) -> None:
        """Prompt for a path and export the history to disk."""
        if self.history.count == 0:
            messagebox.showinfo("Export History", "There is nothing to export yet.")
            return

        path = filedialog.asksaveasfilename(
            title="Export History",
            defaultextension=".txt",
            initialfile="calculation_history.txt",
            filetypes=[("Text file", "*.txt"), ("JSON file", "*.json")],
        )
        if not path:
            return

        try:
            if path.lower().endswith(".json"):
                self.history.export_json(path)
            else:
                self.history.export_text(path)
        except OSError as exc:
            messagebox.showerror("Export Failed", f"Could not write the file:\n{exc}")
            return

        messagebox.showinfo("Export Complete", f"History saved to:\n{path}")

    def apply_theme(self, theme: Theme) -> None:
        """Restyle the panel for a new theme."""
        self.theme = theme
        self.configure(bg=theme.surface, highlightbackground=theme.border)
        self._header_frame.configure(bg=theme.surface)
        self.header_label.configure(bg=theme.surface, fg=theme.accent)
        self.count_label.configure(bg=theme.surface, fg=theme.text_dimmer)
        self.listbox.configure(bg=theme.surface_alt, fg=theme.text)
        self._actions_frame.configure(bg=theme.surface)
        self.clear_button.apply_theme(theme)
        self.export_button.apply_theme(theme)


class WorkflowPanel(tk.Frame):
    """A compact diagram of the processing pipeline."""

    def __init__(self, parent: tk.Misc, theme: Theme) -> None:
        """
        Args:
            parent: Parent widget.
            theme: Palette to style with.
        """
        super().__init__(parent, bg=theme.surface, highlightthickness=1,
                         highlightbackground=theme.border)
        self.theme = theme
        self._labels: list[tk.Label] = []
        self._build()

    def _build(self) -> None:
        """Create the header and the stage chips."""
        self.header = tk.Label(self, text="HOW IT WORKS", bg=self.theme.surface,
                               fg=self.theme.accent, font=("Segoe UI", 9, "bold"),
                               anchor="w", padx=14, pady=10 )
        self.header.pack(fill="x")

        self.body = tk.Frame(self, bg=self.theme.surface)
        self.body.pack(fill="x", padx=14, pady=(0, 12))

        for index, stage in enumerate(PIPELINE):
            chip = tk.Label(
                self.body,
                text=f"{stage.icon} {stage.name}",
                bg=self.theme.surface_alt, fg=self.theme.text,
                font=("Consolas", 8, "bold"), anchor="w", padx=8, pady=4,
            )
            chip.pack(fill="x")
            self._labels.append(chip)

            # Draw a connector between stages, but not after the final one.
            if index < len(PIPELINE) - 1:
                arrow = tk.Label(self.body, text="v", bg=self.theme.surface,
                                 fg=self.theme.text_dimmer, font=("Consolas", 7))
                arrow.pack()
                self._labels.append(arrow)

    def apply_theme(self, theme: Theme) -> None:
        """Restyle the panel for a new theme."""
        self.theme = theme
        self.configure(bg=theme.surface, highlightbackground=theme.border)
        self.header.configure(bg=theme.surface, fg=theme.accent)
        self.body.configure(bg=theme.surface)
        for label in self._labels:
            if label.cget("text") == "v":
                label.configure(bg=theme.surface, fg=theme.text_dimmer)
            else:
                label.configure(bg=theme.surface_alt, fg=theme.text)
