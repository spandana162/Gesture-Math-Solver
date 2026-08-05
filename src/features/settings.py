"""User settings with JSON persistence.

Settings live in ``config/settings.json`` next to the application. Unknown keys
in that file are ignored and missing keys fall back to defaults, so an older
config file never prevents the app from starting.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from src.utils.exceptions import SettingsError
from src.utils.logger import get_logger

logger = get_logger(__name__)

#: Project root (three levels up from this file).
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "settings.json"
DEFAULT_SCREENSHOT_DIR = PROJECT_ROOT / "assets" / "screenshots"


@dataclass
class Settings:
    """Everything the user can configure.

    Attributes:
        camera_index: Which webcam to use.
        detection_confidence: MediaPipe detection sensitivity, 0.3-0.95.
        tracking_confidence: MediaPipe tracking sensitivity, 0.3-0.95.
        gesture_cooldown: Seconds to wait between accepted gestures.
        stability_frames: Frames a pose must persist before it is accepted.
        max_fps: Upper bound on processed frames per second.
        voice_enabled: Whether results are spoken aloud.
        voice_rate: Speech rate in words per minute.
        theme: Active theme name (``dark``, ``light`` or ``cyberpunk``).
        screenshot_dir: Where captured screenshots are written.
        show_landmarks: Whether to draw the hand skeleton.
        show_guide: Whether the gesture guide panel starts open.
    """

    camera_index: int = 0
    detection_confidence: float = 0.7
    tracking_confidence: float = 0.7
    gesture_cooldown: float = 1.25
    stability_frames: int = 3
    max_fps: int = 30
    voice_enabled: bool = True
    voice_rate: int = 165
    theme: str = "dark"
    screenshot_dir: str = str(DEFAULT_SCREENSHOT_DIR)
    show_landmarks: bool = True
    show_guide: bool = True

    def clamp(self) -> "Settings":
        """Force every value into a sane range.

        Returns:
            ``self``, mutated in place, so calls can be chained.
        """
        self.camera_index = max(0, int(self.camera_index))
        self.detection_confidence = min(0.95, max(0.3, float(self.detection_confidence)))
        self.tracking_confidence = min(0.95, max(0.3, float(self.tracking_confidence)))
        self.gesture_cooldown = min(3.0, max(0.3, float(self.gesture_cooldown)))
        self.stability_frames = min(10, max(1, int(self.stability_frames)))
        self.max_fps = min(60, max(10, int(self.max_fps)))
        self.voice_rate = min(300, max(80, int(self.voice_rate)))
        if self.theme not in {"dark", "light", "cyberpunk"}:
            self.theme = "dark"
        return self


class SettingsManager:
    """Loads and saves :class:`Settings` to disk."""

    def __init__(self, config_path: Path | str = DEFAULT_CONFIG_PATH) -> None:
        """
        Args:
            config_path: Where the JSON config lives.
        """
        self.config_path = Path(config_path)
        self.settings = Settings()

    def load(self) -> Settings:
        """Read settings from disk, falling back to defaults on any problem.

        Returns:
            The loaded (or default) settings.
        """
        if not self.config_path.exists():
            logger.info("No config found; using defaults")
            return self.settings

        try:
            raw: dict[str, Any] = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            # A corrupt config must not stop the app from launching.
            logger.warning("Could not read config (%s); using defaults", exc)
            return self.settings

        valid_keys = {f.name for f in fields(Settings)}
        known = {k: v for k, v in raw.items() if k in valid_keys}
        try:
            self.settings = Settings(**known).clamp()
        except (TypeError, ValueError) as exc:
            logger.warning("Config contained bad values (%s); using defaults", exc)
            self.settings = Settings()

        logger.info("Settings loaded from %s", self.config_path)
        return self.settings

    def save(self, settings: Settings | None = None) -> None:
        """Write settings to disk.

        Args:
            settings: The settings to persist. Defaults to the current ones.

        Raises:
            SettingsError: If the file could not be written.
        """
        if settings is not None:
            self.settings = settings.clamp()

        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(
                json.dumps(asdict(self.settings), indent=2), encoding="utf-8"
            )
        except OSError as exc:
            logger.error("Could not save settings: %s", exc)
            raise SettingsError(str(exc)) from exc

        logger.info("Settings saved to %s", self.config_path)

    def reset(self) -> Settings:
        """Restore and persist factory defaults."""
        self.settings = Settings()
        self.save()
        return self.settings
