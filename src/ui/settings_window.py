"""Modal settings dialog.

Edits a copy of the current :class:`Settings`; nothing is applied until the user
presses Save, so Cancel is always safe.
"""

from __future__ import annotations

import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

from src.core.camera import CameraManager
from src.features.settings import Settings
from src.ui.theme import THEME_ORDER, Theme, get_theme
from src.ui.widgets import FlatButton


class SettingsWindow(tk.Toplevel):
    """A modal window exposing every user-configurable option."""

    def __init__(
        self,
        parent: tk.Misc,
        theme: Theme,
        settings: Settings,
        on_save: Callable[[Settings], None],
        on_test_voice: Callable[[], None] | None = None,
    ) -> None:
        """
        Args:
            parent: The main window.
            theme: Palette to style with.
            settings: The settings to edit.
            on_save: Called with the updated settings when the user saves.
            on_test_voice: Called when the user presses "Test Voice".
        """
        super().__init__(parent)
        self.theme = theme
        self.settings = settings
        self.on_save = on_save
        self.on_test_voice = on_test_voice

        self.title("Settings")
        self.configure(bg=theme.bg)
        self.resizable(False, False)
        self.transient(parent)  # type: ignore[arg-type]
        self.grab_set()  # Modal: block interaction with the main window.

        self._build_variables()
        self._build_ui()
        self._centre_on_parent(parent)

    def _build_variables(self) -> None:
        """Create Tk variables seeded from the current settings."""
        s = self.settings
        self.var_camera = tk.IntVar(value=s.camera_index)
        self.var_detection = tk.DoubleVar(value=s.detection_confidence)
        self.var_tracking = tk.DoubleVar(value=s.tracking_confidence)
        self.var_cooldown = tk.DoubleVar(value=s.gesture_cooldown)
        self.var_fps = tk.IntVar(value=s.max_fps)
        self.var_voice = tk.BooleanVar(value=s.voice_enabled)
        self.var_voice_rate = tk.IntVar(value=s.voice_rate)
        self.var_theme = tk.StringVar(value=s.theme)
        self.var_screenshot_dir = tk.StringVar(value=s.screenshot_dir)
        self.var_landmarks = tk.BooleanVar(value=s.show_landmarks)

    def _build_ui(self) -> None:
        """Lay out every settings section."""
        container = tk.Frame(self, bg=self.theme.bg, padx=22, pady=18)
        container.pack(fill="both", expand=True)

        tk.Label(container, text="SETTINGS", bg=self.theme.bg, fg=self.theme.text,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(container, text="Changes are saved to config/settings.json",
                 bg=self.theme.bg, fg=self.theme.text_dimmer,
                 font=("Segoe UI", 8)).pack(anchor="w", pady=(0, 14))

        # --- Camera -----------------------------------------------------
        camera_section = self._section(container, "CAMERA")
        available = CameraManager.list_available_cameras(max_index=4)
        camera_row = tk.Frame(camera_section, bg=self.theme.surface)
        camera_row.pack(fill="x", pady=4)
        tk.Label(camera_row, text="Device", bg=self.theme.surface, fg=self.theme.text_dim,
                 font=("Segoe UI", 9), width=18, anchor="w").pack(side="left")
        for index in available:
            tk.Radiobutton(
                camera_row, text=f"Camera {index}", value=index, variable=self.var_camera,
                bg=self.theme.surface, fg=self.theme.text, selectcolor=self.theme.surface_alt,
                activebackground=self.theme.surface, activeforeground=self.theme.accent,
                font=("Segoe UI", 8), bd=0, highlightthickness=0,
            ).pack(side="left", padx=(0, 8))

        self._slider(camera_section, "Max FPS", self.var_fps, 10, 60, 1)
        self._checkbox(camera_section, "Draw hand skeleton", self.var_landmarks)

        # --- Detection --------------------------------------------------
        detection_section = self._section(container, "HAND DETECTION")
        self._slider(detection_section, "Detection sensitivity", self.var_detection, 0.3, 0.95, 0.05)
        self._slider(detection_section, "Tracking sensitivity", self.var_tracking, 0.3, 0.95, 0.05)
        self._slider(detection_section, "Gesture cooldown (s)", self.var_cooldown, 0.3, 3.0, 0.05)

        # --- Voice ------------------------------------------------------
        voice_section = self._section(container, "VOICE ASSISTANT")
        self._checkbox(voice_section, "Read results aloud", self.var_voice)
        self._slider(voice_section, "Speech rate (wpm)", self.var_voice_rate, 80, 300, 5)
        if self.on_test_voice is not None:
            test_row = tk.Frame(voice_section, bg=self.theme.surface)
            test_row.pack(fill="x", pady=(6, 2))
            FlatButton(test_row, "Test Voice", self._run_voice_test,
                       self.theme).pack(side="left")
            tk.Label(test_row, text="Plays a sample phrase", bg=self.theme.surface,
                     fg=self.theme.text_dimmer,
                     font=("Segoe UI", 8)).pack(side="left", padx=(10, 0))

        # --- Appearance -------------------------------------------------
        appearance_section = self._section(container, "APPEARANCE")
        theme_row = tk.Frame(appearance_section, bg=self.theme.surface)
        theme_row.pack(fill="x", pady=4)
        tk.Label(theme_row, text="Theme", bg=self.theme.surface, fg=self.theme.text_dim,
                 font=("Segoe UI", 9), width=18, anchor="w").pack(side="left")
        for name in THEME_ORDER:
            tk.Radiobutton(
                theme_row, text=get_theme(name).display_name, value=name, variable=self.var_theme,
                bg=self.theme.surface, fg=self.theme.text, selectcolor=self.theme.surface_alt,
                activebackground=self.theme.surface, activeforeground=self.theme.accent,
                font=("Segoe UI", 8), bd=0, highlightthickness=0,
            ).pack(side="left", padx=(0, 8))

        # --- Screenshots ------------------------------------------------
        screenshot_section = self._section(container, "SCREENSHOTS")
        folder_row = tk.Frame(screenshot_section, bg=self.theme.surface)
        folder_row.pack(fill="x", pady=4)
        tk.Label(folder_row, text="Save folder", bg=self.theme.surface, fg=self.theme.text_dim,
                 font=("Segoe UI", 9), width=18, anchor="w").pack(side="left")
        self.folder_label = tk.Label(
            folder_row, textvariable=self.var_screenshot_dir, bg=self.theme.surface_alt,
            fg=self.theme.text, font=("Consolas", 8), anchor="w", padx=8, pady=4, width=30,
        )
        self.folder_label.pack(side="left", fill="x", expand=True)
        FlatButton(folder_row, "Browse", self._choose_folder, self.theme).pack(side="left", padx=(6, 0))

        # --- Actions ----------------------------------------------------
        actions = tk.Frame(container, bg=self.theme.bg)
        actions.pack(fill="x", pady=(18, 0))
        FlatButton(actions, "Save", self._save, self.theme, primary=True).pack(side="right")
        FlatButton(actions, "Cancel", self.destroy, self.theme).pack(side="right", padx=(0, 8))
        FlatButton(actions, "Reset Defaults", self._reset, self.theme).pack(side="left")

    # ------------------------------------------------------------------
    # Layout helpers
    # ------------------------------------------------------------------
    def _section(self, parent: tk.Misc, title: str) -> tk.Frame:
        """Create a titled card to group related settings."""
        tk.Label(parent, text=title, bg=self.theme.bg, fg=self.theme.accent,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(10, 4))
        frame = tk.Frame(parent, bg=self.theme.surface, highlightthickness=1,
                         highlightbackground=self.theme.border, padx=12, pady=8)
        frame.pack(fill="x")
        return frame

    def _slider(self, parent: tk.Misc, label: str, variable: tk.Variable,
                minimum: float, maximum: float, step: float) -> None:
        """Add a labelled slider row."""
        row = tk.Frame(parent, bg=self.theme.surface)
        row.pack(fill="x", pady=4)
        tk.Label(row, text=label, bg=self.theme.surface, fg=self.theme.text_dim,
                 font=("Segoe UI", 9), width=18, anchor="w").pack(side="left")
        tk.Scale(
            row, from_=minimum, to=maximum, resolution=step, orient="horizontal",
            variable=variable, bg=self.theme.surface, fg=self.theme.text,
            troughcolor=self.theme.surface_alt, activebackground=self.theme.accent,
            highlightthickness=0, bd=0, font=("Consolas", 7), length=220,
            sliderrelief="flat",
        ).pack(side="left", fill="x", expand=True)

    def _checkbox(self, parent: tk.Misc, label: str, variable: tk.BooleanVar) -> None:
        """Add a labelled checkbox row."""
        tk.Checkbutton(
            parent, text=label, variable=variable, bg=self.theme.surface, fg=self.theme.text,
            selectcolor=self.theme.surface_alt, activebackground=self.theme.surface,
            activeforeground=self.theme.accent, font=("Segoe UI", 9), bd=0,
            highlightthickness=0, anchor="w",
        ).pack(fill="x", pady=4)

    def _centre_on_parent(self, parent: tk.Misc) -> None:
        """Position this dialog over the middle of its parent window."""
        self.update_idletasks()
        try:
            parent_x, parent_y = parent.winfo_rootx(), parent.winfo_rooty()
            parent_w, parent_h = parent.winfo_width(), parent.winfo_height()
        except tk.TclError:
            return
        x = parent_x + (parent_w - self.winfo_width()) // 2
        y = parent_y + (parent_h - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _run_voice_test(self) -> None:
        """Trigger the parent window's voice test."""
        if self.on_test_voice is not None:
            self.on_test_voice()

    def _choose_folder(self) -> None:
        """Prompt for the screenshot destination folder."""
        chosen = filedialog.askdirectory(
            title="Choose screenshot folder", initialdir=self.var_screenshot_dir.get()
        )
        if chosen:
            self.var_screenshot_dir.set(chosen)

    def _reset(self) -> None:
        """Restore every field to its factory default."""
        if not messagebox.askyesno("Reset Settings", "Restore all default settings?"):
            return
        defaults = Settings()
        self.var_camera.set(defaults.camera_index)
        self.var_detection.set(defaults.detection_confidence)
        self.var_tracking.set(defaults.tracking_confidence)
        self.var_cooldown.set(defaults.gesture_cooldown)
        self.var_fps.set(defaults.max_fps)
        self.var_voice.set(defaults.voice_enabled)
        self.var_voice_rate.set(defaults.voice_rate)
        self.var_theme.set(defaults.theme)
        self.var_screenshot_dir.set(defaults.screenshot_dir)
        self.var_landmarks.set(defaults.show_landmarks)

    def _save(self) -> None:
        """Validate the folder, build the new settings, and hand them back."""
        folder = Path(self.var_screenshot_dir.get())
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Invalid Folder", f"Cannot use that folder:\n{exc}")
            return

        updated = replace(
            self.settings,
            camera_index=self.var_camera.get(),
            detection_confidence=self.var_detection.get(),
            tracking_confidence=self.var_tracking.get(),
            gesture_cooldown=self.var_cooldown.get(),
            max_fps=self.var_fps.get(),
            voice_enabled=self.var_voice.get(),
            voice_rate=self.var_voice_rate.get(),
            theme=self.var_theme.get(),
            screenshot_dir=str(folder),
            show_landmarks=self.var_landmarks.get(),
        ).clamp()

        self.on_save(updated)
        self.destroy()
