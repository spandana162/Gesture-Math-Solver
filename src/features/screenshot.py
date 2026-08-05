"""Screenshot capture for the live camera view."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import cv2 as cv
import numpy as np

from src.utils.logger import get_logger

logger = get_logger(__name__)


class ScreenshotManager:
    """Writes timestamped PNG captures to a configurable folder."""

    def __init__(self, output_dir: Path | str) -> None:
        """
        Args:
            output_dir: Folder to write screenshots into. Created if missing.
        """
        self.output_dir = Path(output_dir)
        self._last_path: Path | None = None

    def set_output_dir(self, output_dir: Path | str) -> None:
        """Change the destination folder at runtime."""
        self.output_dir = Path(output_dir)

    @property
    def last_path(self) -> Path | None:
        """Path of the most recent capture, if any."""
        return self._last_path

    def capture(self, image: np.ndarray, prefix: str = "mathsolver") -> Path:
        """Save a frame to disk.

        Args:
            image: The BGR frame to write.
            prefix: Filename prefix before the timestamp.

        Returns:
            The path the screenshot was written to.

        Raises:
            OSError: If the folder cannot be created or the file cannot be written.
            ValueError: If the image is empty.
        """
        if image is None or image.size == 0:
            raise ValueError("Cannot capture an empty frame")

        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Millisecond precision stops rapid captures overwriting each other.
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")[:-3]
        destination = self.output_dir / f"{prefix}_{stamp}.png"

        if not cv.imwrite(str(destination), image):
            raise OSError(f"OpenCV could not write {destination}")

        self._last_path = destination
        logger.info("Screenshot saved: %s", destination)
        return destination

    def count(self) -> int:
        """How many screenshots are currently in the output folder."""
        if not self.output_dir.exists():
            return 0
        return len(list(self.output_dir.glob("*.png")))
