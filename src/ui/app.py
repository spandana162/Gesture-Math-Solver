"""The main application window.

Owns the widget tree, the camera loop, and the wiring between every subsystem.
The camera runs on a worker thread; frames are handed to Tk through a queue and
rendered on the main thread, because Tk is not thread-safe.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import Any

import cv2 as cv
from PIL import Image, ImageTk

from src.core.calculator import ExpressionBuilder
from src.core.camera import CameraManager, FrameData
from src.core.gesture import GestureDetector, GestureResult, GestureType
from src.features.history import HistoryManager
from src.features.screenshot import ScreenshotManager
from src.features.settings import Settings, SettingsManager
from src.features.voice import VoiceAssistant
from src.ui.overlay import OverlayRenderer, fingertip_pixels
from src.ui.panels import GestureGuidePanel, HistoryPanel, WorkflowPanel
from src.ui.settings_window import SettingsWindow
from src.ui.splash import SplashScreen
from src.ui.theme import get_theme, next_theme
from src.ui.widgets import ConfidenceBar, FlatButton, StatusChip
from src.utils.exceptions import CalculationError, CameraError, MathSolverError
from src.utils.logger import get_logger

logger = get_logger(__name__)

#: Keys accepted for direct keyboard entry.
_TYPEABLE = set("0123456789+-*/.%()")


class MathSolverApp:
    """The Gesture Math Solver desktop application."""

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()  # Stay hidden until the splash finishes.
        self.root.title("Gesture Math Solver")
        self.root.minsize(1080, 700)

        # --- Subsystems -------------------------------------------------
        self.settings_manager = SettingsManager()
        self.settings: Settings = self.settings_manager.load()
        self.theme = get_theme(self.settings.theme)

        self.expression_builder = ExpressionBuilder()
        self.history = HistoryManager()
        self.screenshots = ScreenshotManager(self.settings.screenshot_dir)
        self.voice = VoiceAssistant(self.settings.voice_enabled, self.settings.voice_rate)
        self.overlay = OverlayRenderer(self.theme)
        self.detector = GestureDetector(
            cooldown=self.settings.gesture_cooldown,
            stability_frames=self.settings.stability_frames,
        )
        self.camera = CameraManager(
            camera_index=self.settings.camera_index,
            detection_confidence=self.settings.detection_confidence,
            tracking_confidence=self.settings.tracking_confidence,
            max_fps=self.settings.max_fps,
        )

        # --- Runtime state ----------------------------------------------
        self._frame_queue: queue.Queue[FrameData] = queue.Queue(maxsize=2)
        self._capture_thread: threading.Thread | None = None
        self._running = threading.Event()
        self._latest_render: Any = None       # Last composited frame, for screenshots.
        self._photo: ImageTk.PhotoImage | None = None  # Held to prevent GC.
        self._status_message = ""
        self._status_is_error = False
        self._active_gesture = ""
        self._guide_visible = self.settings.show_guide

        self._build_ui()
        self._bind_keys()
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

    # ------------------------------------------------------------------
    # Startup
    # ------------------------------------------------------------------
    def run(self) -> None:
        """Show the splash, start the camera, then hand over to Tk."""
        splash = SplashScreen(self.root, self.theme)

        def start_pipeline() -> None:
            """Walk through the startup stages, updating the splash as we go."""
            try:
                splash.set_stage(0)  # Initializing Camera
                self.root.after(500, stage_model)
            except Exception as exc:  # noqa: BLE001
                fail(exc)

        def stage_model() -> None:
            try:
                splash.set_stage(1)  # Loading AI Model
                self.camera.load_model()
                self.root.after(400, stage_open)
            except Exception as exc:  # noqa: BLE001
                fail(exc)

        def stage_open() -> None:
            try:
                self.camera.open()
                splash.set_stage(2)  # Ready
                self.root.after(600, finish)
            except CameraError as exc:
                fail(exc)

        def finish() -> None:
            self._start_capture()
            splash.close(on_closed=self._reveal_window)

        def fail(exc: Exception) -> None:
            """Show the failure on the splash, then explain it in a dialog."""
            logger.error("Startup failed: %s", exc)
            message = exc.user_message if isinstance(exc, MathSolverError) else "Startup Failed"
            splash.set_message(message, progress=1.0)
            self.root.after(1200, lambda: self._startup_failed(exc))

        self.root.after(400, start_pipeline)
        self.root.mainloop()

    def _reveal_window(self) -> None:
        """Show and centre the main window once startup completes."""
        self.root.deiconify()
        self.root.update_idletasks()
        width, height = 1180, 760
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2
        self.root.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
        self._update_frame()  # Kick off the render loop.
        # The voice engine starts on its own thread, so its availability is not
        # known yet. Re-label the button once it has settled.
        self.root.after(2500, self._refresh_voice_label)

    def _startup_failed(self, exc: Exception) -> None:
        """Explain a fatal startup error and offer to continue without a camera."""
        detail = exc.user_message if isinstance(exc, MathSolverError) else str(exc)
        self.root.deiconify()
        messagebox.showerror(
            "Cannot Start Camera",
            f"{detail}\n\nCheck that a webcam is connected and not in use by "
            f"another application, then reopen the app.\n\n"
            f"You can still type expressions using the keyboard.",
        )
        self._set_status("Camera Not Found - keyboard input still works", is_error=True)
        self._reveal_window()

    # ------------------------------------------------------------------
    # Widget tree
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        """Construct the full widget tree."""
        self.root.configure(bg=self.theme.bg)

        self.header = self._build_header()
        self.header.pack(fill="x", side="top")

        body = tk.Frame(self.root, bg=self.theme.bg)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self._body = body

        # Left column: live video + status bar.
        left = tk.Frame(body, bg=self.theme.bg)
        left.pack(side="left", fill="both", expand=True)
        self._left = left

        self.video_frame = tk.Frame(left, bg="#000000", highlightthickness=1,
                                    highlightbackground=self.theme.border)
        self.video_frame.pack(fill="both", expand=True)
        self.video_label = tk.Label(self.video_frame, bg="#000000",
                                    text="Waiting for camera...",
                                    fg=self.theme.text_dimmer, font=("Segoe UI", 11))
        self.video_label.pack(fill="both", expand=True)

        self.status_bar = self._build_status_bar(left)
        self.status_bar.pack(fill="x", pady=(10, 0))

        # Right column: the collapsible panel stack.
        self.sidebar = tk.Frame(body, bg=self.theme.bg, width=260)
        self.sidebar.pack(side="right", fill="y", padx=(14, 0))
        self.sidebar.pack_propagate(False)

        self.guide_panel = GestureGuidePanel(self.sidebar, self.theme)
        self.history_panel = HistoryPanel(self.sidebar, self.theme, self.history)
        self.workflow_panel = WorkflowPanel(self.sidebar, self.theme)

        if self._guide_visible:
            self.guide_panel.pack(fill="x", pady=(0, 10))
        self.history_panel.pack(fill="both", expand=True, pady=(0, 10))
        self.workflow_panel.pack(fill="x")

    def _build_header(self) -> tk.Frame:
        """Build the title bar and its action buttons."""
        header = tk.Frame(self.root, bg=self.theme.surface, height=62)
        header.pack_propagate(False)

        title_box = tk.Frame(header, bg=self.theme.surface)
        title_box.pack(side="left", padx=18, pady=10)
        self.title_label = tk.Label(title_box, text="Gesture Math Solver",
                                    bg=self.theme.surface, fg=self.theme.text,
                                    font=("Segoe UI", 13, "bold"))
        self.title_label.pack(anchor="w")
        self.subtitle_label = tk.Label(title_box, text="AI hand-gesture calculator",
                                       bg=self.theme.surface, fg=self.theme.text_dimmer,
                                       font=("Segoe UI", 8))
        self.subtitle_label.pack(anchor="w")

        actions = tk.Frame(header, bg=self.theme.surface)
        actions.pack(side="right", padx=18)
        self._header_actions = actions

        self.btn_theme = FlatButton(actions, f"Theme: {self.theme.display_name}",
                                    self._cycle_theme, self.theme)
        self.btn_theme.pack(side="left", padx=4)
        self.btn_guide = FlatButton(actions, "Hide Guide" if self._guide_visible else "Show Guide",
                                    self._toggle_guide, self.theme)
        self.btn_guide.pack(side="left", padx=4)
        self.btn_voice = FlatButton(actions, self._voice_label(), self._toggle_voice, self.theme)
        self.btn_voice.pack(side="left", padx=4)
        self.btn_capture = FlatButton(actions, "Capture", self._capture_screenshot, self.theme)
        self.btn_capture.pack(side="left", padx=4)
        self.btn_settings = FlatButton(actions, "Settings", self._open_settings,
                                       self.theme, primary=True)
        self.btn_settings.pack(side="left", padx=4)

        self._title_box = title_box
        return header

    def _build_status_bar(self, parent: tk.Misc) -> tk.Frame:
        """Build the strip of live performance indicators."""
        bar = tk.Frame(parent, bg=self.theme.surface, highlightthickness=1,
                       highlightbackground=self.theme.border, padx=16, pady=10)

        self.chip_expression = StatusChip(bar, "EXPRESSION", "-", self.theme)
        self.chip_expression.pack(side="left", padx=(0, 26))
        self.chip_result = StatusChip(bar, "RESULT", "-", self.theme)
        self.chip_result.pack(side="left", padx=(0, 26))
        self.chip_gesture = StatusChip(bar, "GESTURE", "-", self.theme)
        self.chip_gesture.pack(side="left", padx=(0, 26))
        self.chip_fps = StatusChip(bar, "FPS", "0.0", self.theme)
        self.chip_fps.pack(side="left", padx=(0, 26))

        confidence_box = tk.Frame(bar, bg=self.theme.surface)
        confidence_box.pack(side="left")
        self.confidence_caption = tk.Label(confidence_box, text="CONFIDENCE",
                                           bg=self.theme.surface, fg=self.theme.text_dimmer,
                                           font=("Consolas", 8))
        self.confidence_caption.pack(anchor="w")
        self.confidence_bar = ConfidenceBar(confidence_box, self.theme)
        self.confidence_bar.pack(anchor="w", pady=(4, 0))
        self._confidence_box = confidence_box

        self.status_label = tk.Label(bar, text="Ready", bg=self.theme.surface,
                                     fg=self.theme.text_dim, font=("Segoe UI", 9))
        self.status_label.pack(side="right")

        return bar

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------
    def _bind_keys(self) -> None:
        """Wire up keyboard shortcuts and typed input."""
        self.root.bind("<Key>", self._on_key)
        self.root.bind("<Return>", lambda _e: self._calculate())
        self.root.bind("<KP_Enter>", lambda _e: self._calculate())
        self.root.bind("<BackSpace>", lambda _e: self._delete())
        self.root.bind("<Delete>", lambda _e: self._clear())
        self.root.bind("<Escape>", lambda _e: self.shutdown())
        self.root.bind("<Control-s>", lambda _e: self._capture_screenshot())
        self.root.bind("<Control-t>", lambda _e: self._cycle_theme())
        self.root.bind("<Control-Shift-V>", lambda _e: self._test_voice())

    def _on_key(self, event: tk.Event) -> None:
        """Append typed digits and operators to the expression."""
        if event.char in _TYPEABLE:
            if self.expression_builder.append(event.char):
                self._set_status(f"Typed '{event.char}'")
                self._refresh_chips()

    # ------------------------------------------------------------------
    # Camera loop
    # ------------------------------------------------------------------
    def _start_capture(self) -> None:
        """Start the background frame-capture thread."""
        if not self.camera.is_open:
            logger.warning("Camera not open; skipping capture thread")
            return
        self._running.set()
        self._capture_thread = threading.Thread(target=self._capture_loop, daemon=True,
                                                name="capture")
        self._capture_thread.start()

    def _capture_loop(self) -> None:
        """Continuously read frames on a worker thread.

        Only the newest frame is kept: if the UI falls behind, older frames are
        dropped rather than queued, which keeps latency low.
        """
        while self._running.is_set():
            try:
                frame = self.camera.read(draw_landmarks=self.settings.show_landmarks)
            except MathSolverError as exc:
                logger.error("Capture stopped: %s", exc)
                self.root.after(0, lambda e=exc: self._set_status(
                    e.user_message if isinstance(e, MathSolverError) else "Camera Error",
                    is_error=True))
                break
            except Exception as exc:  # noqa: BLE001 - worker must never die silently
                logger.exception("Unexpected capture error: %s", exc)
                break

            if self._frame_queue.full():
                try:
                    self._frame_queue.get_nowait()  # Drop the stale frame.
                except queue.Empty:
                    pass
            self._frame_queue.put(frame)

    def _update_frame(self) -> None:
        """Pull the newest frame, process gestures, and repaint the video label."""
        try:
            frame = self._frame_queue.get_nowait()
        except queue.Empty:
            frame = None

        if frame is not None:
            self._process_frame(frame)

        # ~60 Hz UI refresh, independent of camera FPS.
        self.root.after(16, self._update_frame)

    def _process_frame(self, frame: FrameData) -> None:
        """Run gesture recognition on a frame and render it."""
        height, width = frame.image.shape[:2]

        # --- Gestures ---------------------------------------------------
        if frame.hands_detected == 0:
            self._set_status("No Hand Detected")
        else:
            result = self.detector.detect(frame.hand_data, frame.confidence)
            if result is not None:
                self._apply_gesture(result, frame, width, height)

        # --- Render -----------------------------------------------------
        composited = self.overlay.render(
            frame.image,
            expression=self.expression_builder.expression,
            result=self.expression_builder.result,
            fps=frame.fps,
            confidence=frame.confidence,
            hands_detected=frame.hands_detected,
            active_gesture=self._active_gesture,
            status_message=self._status_message,
            is_error=self._status_is_error,
            fingertips=fingertip_pixels(frame.hand_data, width, height),
        )
        self._latest_render = composited
        self._show(composited)
        self._refresh_chips(frame)

    def _apply_gesture(self, result: GestureResult, frame: FrameData,
                       width: int, height: int) -> None:
        """Act on a recognised gesture."""
        self._active_gesture = result.token

        # A ripple at the fingertip confirms the gesture registered.
        tips = fingertip_pixels(frame.hand_data, width, height)
        if tips:
            self.overlay.add_ripple(*tips[0])

        if result.kind is GestureType.EXIT:
            self._set_status("Exit gesture detected")
            self.root.after(300, self.shutdown)
            return

        if result.kind is GestureType.CLEAR:
            self._clear()
        elif result.kind is GestureType.DELETE:
            self._delete()
        elif result.kind is GestureType.EQUALS:
            self._calculate()
        else:
            if self.expression_builder.append(result.token):
                self._set_status(f"Added '{result.token}'")
            else:
                self._set_status("Expression too long", is_error=True)

    # ------------------------------------------------------------------
    # Expression actions
    # ------------------------------------------------------------------
    def _calculate(self) -> None:
        """Evaluate the expression, then record and announce the result."""
        expression = self.expression_builder.expression
        if not expression:
            self._set_status("Nothing to Calculate", is_error=True)
            return

        try:
            result = self.expression_builder.calculate()
        except CalculationError as exc:
            self._set_status(exc.user_message, is_error=True)
            self._refresh_chips()
            return

        self.history.add(expression, result)
        self.history_panel.refresh()
        self.voice.speak_result(expression, result)
        self._set_status(f"{expression} = {result}")
        self._refresh_chips()

    def _delete(self) -> None:
        """Remove the last character."""
        self.expression_builder.delete()
        self._set_status("Deleted last input")
        self._refresh_chips()

    def _clear(self) -> None:
        """Reset the expression and result."""
        self.expression_builder.clear()
        self._active_gesture = ""
        self._set_status("Cleared")
        self._refresh_chips()

    # ------------------------------------------------------------------
    # Toolbar actions
    # ------------------------------------------------------------------
    def _cycle_theme(self) -> None:
        """Switch to the next theme without restarting."""
        self.settings.theme = next_theme(self.settings.theme)
        self.theme = get_theme(self.settings.theme)
        self._apply_theme()
        self._persist_settings()
        self._set_status(f"Theme: {self.theme.display_name}")

    def _toggle_guide(self) -> None:
        """Show or hide the gesture guide panel."""
        self._guide_visible = not self._guide_visible
        if self._guide_visible:
            # Re-insert above the history panel to preserve panel order.
            self.guide_panel.pack(fill="x", pady=(0, 10), before=self.history_panel)
            self.btn_guide.set_text("Hide Guide")
        else:
            self.guide_panel.pack_forget()
            self.btn_guide.set_text("Show Guide")
        self.settings.show_guide = self._guide_visible
        self._persist_settings()

    def _toggle_voice(self) -> None:
        """Enable or disable spoken results."""
        if not self.voice.available:
            messagebox.showinfo(
                "Voice Unavailable",
                "Text-to-speech is not available.\n\n"
                "Install it with:  pip install pyttsx3",
            )
            return
        self.settings.voice_enabled = not self.settings.voice_enabled
        self.voice.set_enabled(self.settings.voice_enabled)
        self.btn_voice.set_text(self._voice_label())
        self._persist_settings()
        self._set_status(f"Voice {'on' if self.settings.voice_enabled else 'off'}")

    def _refresh_voice_label(self) -> None:
        """Re-read voice availability and update the toolbar button."""
        self.btn_voice.set_text(self._voice_label())
        if not self.voice.available and self.voice.last_error:
            logger.info("Voice unavailable: %s", self.voice.last_error)

    def _test_voice(self) -> None:
        """Speak a fixed phrase so the user can confirm audio works."""
        if not self.voice.available:
            messagebox.showwarning(
                "Voice Unavailable",
                f"Text-to-speech could not start.\n\n"
                f"Reason: {self.voice.last_error or 'unknown'}\n\n"
                f"Run this for a full diagnosis:\n"
                f"    python tools/check_voice.py",
            )
            return
        self.voice.test()
        self._set_status("Speaking test phrase...")

    def _voice_label(self) -> str:
        """Label for the voice toggle, reflecting availability."""
        if not self.voice.available:
            return "Voice: N/A"
        return f"Voice: {'On' if self.settings.voice_enabled else 'Off'}"

    def _capture_screenshot(self) -> None:
        """Save the current composited frame to disk."""
        if self._latest_render is None:
            self._set_status("Nothing to capture yet", is_error=True)
            return
        try:
            path = self.screenshots.capture(self._latest_render)
        except (OSError, ValueError) as exc:
            logger.error("Screenshot failed: %s", exc)
            messagebox.showerror("Capture Failed", f"Could not save the screenshot:\n{exc}")
            return
        self._set_status(f"Saved {Path(path).name}")

    def _open_settings(self) -> None:
        """Open the modal settings dialog."""
        SettingsWindow(self.root, self.theme, self.settings,
                       self._on_settings_saved, on_test_voice=self._test_voice)

    def _on_settings_saved(self, updated: Settings) -> None:
        """Apply saved settings, restarting the camera only if it must change."""
        camera_changed = (
            updated.camera_index != self.settings.camera_index
            or updated.detection_confidence != self.settings.detection_confidence
            or updated.tracking_confidence != self.settings.tracking_confidence
        )
        theme_changed = updated.theme != self.settings.theme

        self.settings = updated
        self.settings_manager.save(updated)

        # Apply the settings that take effect immediately.
        self.camera.max_fps = updated.max_fps
        self.detector.cooldown = updated.gesture_cooldown
        self.detector.stability_frames = updated.stability_frames
        self.voice.set_enabled(updated.voice_enabled)
        self.voice.set_rate(updated.voice_rate)
        self.screenshots.set_output_dir(updated.screenshot_dir)
        self._refresh_voice_label()

        if theme_changed:
            self.theme = get_theme(updated.theme)
            self._apply_theme()

        if camera_changed:
            self._restart_camera()

        self._set_status("Settings saved")

    def _restart_camera(self) -> None:
        """Reopen the camera with the current settings."""
        self._set_status("Restarting camera...")
        self._running.clear()
        if self._capture_thread is not None:
            self._capture_thread.join(timeout=2.0)

        self.camera.release()
        self.camera = CameraManager(
            camera_index=self.settings.camera_index,
            detection_confidence=self.settings.detection_confidence,
            tracking_confidence=self.settings.tracking_confidence,
            max_fps=self.settings.max_fps,
        )
        self.detector.reset()

        try:
            self.camera.load_model()
            self.camera.open()
        except CameraError as exc:
            logger.error("Camera restart failed: %s", exc)
            self._set_status(exc.user_message, is_error=True)
            messagebox.showerror("Camera Error", f"{exc.user_message}\n\nReverting is recommended.")
            return

        self._start_capture()
        self._set_status("Camera restarted")

    # ------------------------------------------------------------------
    # Rendering helpers
    # ------------------------------------------------------------------
    def _show(self, image: Any) -> None:
        """Convert a BGR frame to a Tk image and display it, preserving aspect."""
        label_w = max(self.video_label.winfo_width(), 320)
        label_h = max(self.video_label.winfo_height(), 240)
        frame_h, frame_w = image.shape[:2]

        scale = min(label_w / frame_w, label_h / frame_h)
        target = (max(1, int(frame_w * scale)), max(1, int(frame_h * scale)))
        resized = cv.resize(image, target, interpolation=cv.INTER_AREA)

        rgb = cv.cvtColor(resized, cv.COLOR_BGR2RGB)
        # Keep a reference on self, otherwise Tk garbage-collects the image.
        self._photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        self.video_label.configure(image=self._photo, text="")

    def _refresh_chips(self, frame: FrameData | None = None) -> None:
        """Update the status-bar indicators."""
        expression = self.expression_builder.expression or "-"
        self.chip_expression.set_value(expression[-18:])
        self.chip_result.set_value(self.expression_builder.result or "-",
                                   colour=self.theme.accent)
        self.chip_gesture.set_value(self._active_gesture or "-")

        if frame is not None:
            fps_colour = (
                self.theme.success if frame.fps >= 20
                else self.theme.warning if frame.fps >= 12
                else self.theme.error
            )
            self.chip_fps.set_value(f"{frame.fps:.1f}", colour=fps_colour)
            self.confidence_bar.set_value(frame.confidence)

    def _set_status(self, message: str, is_error: bool = False) -> None:
        """Update the status text shown in the bar and the overlay."""
        self._status_message = message
        self._status_is_error = is_error
        colour = self.theme.error if is_error else self.theme.text_dim
        self.status_label.configure(text=message, fg=colour)

    def _apply_theme(self) -> None:
        """Repaint every widget with the current theme."""
        theme = self.theme
        self.root.configure(bg=theme.bg)
        self.overlay.set_theme(theme)

        self.header.configure(bg=theme.surface)
        self._title_box.configure(bg=theme.surface)
        self._header_actions.configure(bg=theme.surface)
        self.title_label.configure(bg=theme.surface, fg=theme.text)
        self.subtitle_label.configure(bg=theme.surface, fg=theme.text_dimmer)

        for button in (self.btn_theme, self.btn_guide, self.btn_voice,
                       self.btn_capture, self.btn_settings):
            button.apply_theme(theme)
        self.btn_theme.set_text(f"Theme: {theme.display_name}")

        self._body.configure(bg=theme.bg)
        self._left.configure(bg=theme.bg)
        self.sidebar.configure(bg=theme.bg)
        self.video_frame.configure(highlightbackground=theme.border)

        self.status_bar.configure(bg=theme.surface, highlightbackground=theme.border)
        for chip in (self.chip_expression, self.chip_result, self.chip_gesture, self.chip_fps):
            chip.apply_theme(theme)
        self._confidence_box.configure(bg=theme.surface)
        self.confidence_caption.configure(bg=theme.surface, fg=theme.text_dimmer)
        self.confidence_bar.apply_theme(theme)
        self.status_label.configure(bg=theme.surface, fg=theme.text_dim)

        self.guide_panel.apply_theme(theme)
        self.history_panel.apply_theme(theme)
        self.workflow_panel.apply_theme(theme)

    def _persist_settings(self) -> None:
        """Save settings, tolerating a read-only filesystem."""
        try:
            self.settings_manager.save(self.settings)
        except MathSolverError as exc:
            logger.warning("Could not persist settings: %s", exc)

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------
    def shutdown(self) -> None:
        """Stop every subsystem and close the window."""
        logger.info("Shutting down")
        self._running.clear()
        if self._capture_thread is not None:
            self._capture_thread.join(timeout=2.0)

        self.camera.release()
        self.voice.shutdown()
        self._persist_settings()

        try:
            self.root.quit()
            self.root.destroy()
        except tk.TclError:
            pass  # Window already gone.
