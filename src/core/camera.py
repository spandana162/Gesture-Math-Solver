"""Webcam capture and MediaPipe hand tracking.

Wrapping OpenCV's ``VideoCapture`` in a class lets the rest of the app treat the
camera as a resource with a lifecycle (open, read, reconnect, release) instead of
a bare global, and gives one place to implement FPS limiting and auto-recovery.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any

# Silence TensorFlow Lite chatter before MediaPipe imports it.
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("GLOG_minloglevel", "3")

import cv2 as cv
import numpy as np

from src.utils.exceptions import CameraError, FrameReadError
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class FrameData:
    """One processed frame and everything detected in it.

    Attributes:
        image: The BGR frame, already mirrored for natural interaction.
        hand_data: ``(landmarks, "Left"/"Right")`` for each detected hand.
        confidence: Highest detection score across the visible hands.
        fps: Smoothed frames-per-second at the moment of capture.
    """

    image: np.ndarray
    hand_data: list[tuple[Any, str]]
    confidence: float
    fps: float

    @property
    def hands_detected(self) -> int:
        """How many hands are visible in this frame."""
        return len(self.hand_data)


class CameraManager:
    """Owns the webcam and the MediaPipe hand tracker.

    Example:
        >>> with CameraManager(camera_index=0) as cam:
        ...     frame = cam.read()
    """

    def __init__(
        self,
        camera_index: int = 0,
        detection_confidence: float = 0.7,
        tracking_confidence: float = 0.7,
        max_fps: int = 30,
        width: int = 1280,
        height: int = 720,
    ) -> None:
        """
        Args:
            camera_index: Which system camera to open (0 is the default device).
            detection_confidence: MediaPipe minimum detection confidence.
            tracking_confidence: MediaPipe minimum tracking confidence.
            max_fps: Upper bound on processed frames per second, to cap CPU use.
            width: Requested capture width in pixels.
            height: Requested capture height in pixels.
        """
        self.camera_index = camera_index
        self.detection_confidence = detection_confidence
        self.tracking_confidence = tracking_confidence
        self.max_fps = max(1, max_fps)
        self.width = width
        self.height = height

        self._capture: cv.VideoCapture | None = None
        self._hands: Any = None
        self._mp_hands: Any = None
        self._mp_drawing: Any = None
        self._mp_styles: Any = None

        self._last_frame_time: float = 0.0
        self._fps: float = 0.0
        self._consecutive_failures: int = 0

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def load_model(self) -> None:
        """Import MediaPipe and build the hand-tracking graph.

        Kept separate from :meth:`open` so the splash screen can report
        "Loading AI Model" and "Initializing Camera" as distinct steps.
        """
        import mediapipe as mp  # Imported lazily; it is slow to load.

        self._mp_hands = mp.solutions.hands
        self._mp_drawing = mp.solutions.drawing_utils
        self._mp_styles = mp.solutions.drawing_styles
        self._hands = self._mp_hands.Hands(
            max_num_hands=2,
            min_detection_confidence=self.detection_confidence,
            min_tracking_confidence=self.tracking_confidence,
            model_complexity=0,  # Lightest model: noticeably lower CPU use.
        )
        logger.info("MediaPipe hand model loaded")

    def open(self) -> None:
        """Open the webcam.

        Raises:
            CameraError: If the device cannot be opened.
        """
        # CAP_DSHOW avoids a multi-second open delay on Windows.
        backend = cv.CAP_DSHOW if os.name == "nt" else cv.CAP_ANY
        capture = cv.VideoCapture(self.camera_index, backend)

        if not capture.isOpened():  # Retry once with the default backend.
            capture.release()
            capture = cv.VideoCapture(self.camera_index)

        if not capture.isOpened():
            raise CameraError(f"Could not open camera index {self.camera_index}")

        capture.set(cv.CAP_PROP_FRAME_WIDTH, self.width)
        capture.set(cv.CAP_PROP_FRAME_HEIGHT, self.height)
        capture.set(cv.CAP_PROP_BUFFERSIZE, 1)  # Prefer fresh frames over queued ones.

        self._capture = capture
        self._consecutive_failures = 0
        logger.info("Camera %d opened", self.camera_index)

    def release(self) -> None:
        """Release the camera and tear down the MediaPipe graph."""
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        if self._hands is not None:
            try:
                self._hands.close()
            except Exception:  # noqa: BLE001 - closing must never raise
                pass
            self._hands = None
        logger.info("Camera released")

    def __enter__(self) -> "CameraManager":
        if self._hands is None:
            self.load_model()
        self.open()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()

    @property
    def is_open(self) -> bool:
        """Whether the camera is currently open."""
        return self._capture is not None and self._capture.isOpened()

    # ------------------------------------------------------------------
    # Capture
    # ------------------------------------------------------------------
    def read(self, draw_landmarks: bool = True) -> FrameData:
        """Grab a frame and run hand detection on it.

        Args:
            draw_landmarks: Whether to draw the MediaPipe skeleton on the frame.

        Returns:
            A populated :class:`FrameData`.

        Raises:
            CameraError: If the camera is not open.
            FrameReadError: After several consecutive failed reads.
        """
        if self._capture is None:
            raise CameraError("Camera is not open")

        self._throttle()

        success, image = self._capture.read()
        if not success or image is None:
            self._consecutive_failures += 1
            logger.warning("Frame grab failed (%d in a row)", self._consecutive_failures)
            if self._consecutive_failures >= 5:
                raise FrameReadError("Camera stopped returning frames")
            # Return the previous-style blank frame rather than crashing.
            blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
            return FrameData(blank, [], 0.0, self._fps)

        self._consecutive_failures = 0
        image = cv.flip(image, 1)  # Mirror so movement feels natural.

        hand_data: list[tuple[Any, str]] = []
        confidence = 0.0

        if self._hands is not None:
            # MediaPipe wants RGB; marking the array read-only speeds it up.
            rgb = cv.cvtColor(image, cv.COLOR_BGR2RGB)
            rgb.flags.writeable = False
            results = self._hands.process(rgb)

            if results.multi_hand_landmarks and results.multi_handedness:
                for landmarks, handedness in zip(
                    results.multi_hand_landmarks, results.multi_handedness
                ):
                    classification = handedness.classification[0]
                    hand_data.append((landmarks, classification.label))
                    confidence = max(confidence, float(classification.score))

                    if draw_landmarks:
                        self._draw(image, landmarks)

        self._update_fps()
        return FrameData(image, hand_data, confidence, self._fps)

    def _draw(self, image: np.ndarray, landmarks: Any) -> None:
        """Draw one hand's skeleton onto the frame."""
        self._mp_drawing.draw_landmarks(
            image,
            landmarks,
            self._mp_hands.HAND_CONNECTIONS,
            self._mp_styles.get_default_hand_landmarks_style(),
            self._mp_styles.get_default_hand_connections_style(),
        )

    def _throttle(self) -> None:
        """Sleep just enough to respect ``max_fps`` and keep CPU use down."""
        target_interval = 1.0 / self.max_fps
        elapsed = time.time() - self._last_frame_time
        if 0 < elapsed < target_interval:
            time.sleep(target_interval - elapsed)

    def _update_fps(self) -> None:
        """Update the exponentially smoothed FPS counter."""
        now = time.time()
        if self._last_frame_time:
            instant = 1.0 / max(now - self._last_frame_time, 1e-6)
            # Smoothing stops the readout flickering frame to frame.
            self._fps = instant if self._fps == 0 else (self._fps * 0.9 + instant * 0.1)
        self._last_frame_time = now

    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------
    @staticmethod
    def list_available_cameras(max_index: int = 5) -> list[int]:
        """Probe for usable camera indices.

        Args:
            max_index: How many indices to test, starting from 0.

        Returns:
            The indices that opened successfully.
        """
        available: list[int] = []
        for index in range(max_index):
            capture = cv.VideoCapture(index, cv.CAP_DSHOW if os.name == "nt" else cv.CAP_ANY)
            if capture.isOpened():
                available.append(index)
            capture.release()
        return available or [0]
