"""Hand-gesture recognition built on MediaPipe hand landmarks.

The recognition rules are carried over unchanged from the original prototype so
behaviour stays identical for existing users. What is new here is the packaging:
the raw tuples the prototype passed around are now a typed
:class:`GestureResult`, and a debounce/stability filter reduces the misfires you
get when a hand is mid-transition between two poses.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Final, Sequence

import numpy as np

from src.utils.logger import get_logger

logger = get_logger(__name__)

#: MediaPipe landmark indices for the five fingertips.
_TIP_IDS: Final[tuple[int, ...]] = (4, 8, 12, 16, 20)

#: Distance (in normalised coords) below which two index fingers count as touching.
_EXIT_TOUCH_DISTANCE: Final[float] = 0.06


class GestureType(str, Enum):
    """The kinds of gesture the application understands."""

    DIGIT = "digit"
    OPERATOR = "operator"
    DELETE = "del"
    CLEAR = "clear"
    EQUALS = "="
    EXIT = "exit"


@dataclass(frozen=True)
class GestureResult:
    """A single recognised gesture.

    Attributes:
        token: The character to act on, e.g. ``"7"``, ``"+"``, ``"clear"``.
        kind: The category of gesture.
        confidence: MediaPipe's detection confidence, 0.0-1.0.
        fingers: How many fingers were up on each detected hand.
    """

    token: str
    kind: GestureType
    confidence: float = 0.0
    fingers: tuple[int, ...] = field(default_factory=tuple)

    @property
    def is_actionable(self) -> bool:
        """Whether this gesture should mutate the expression."""
        return self.kind is not GestureType.EXIT


#: Human-readable reference used by the on-screen gesture guide.
GESTURE_GUIDE: Final[tuple[tuple[str, str], ...]] = (
    ("0 - 5", "Show that many fingers on ONE hand"),
    ("6", "One hand 1 finger + other hand 5"),
    ("7", "One hand 2 fingers + other hand 5"),
    ("8", "One hand 3 fingers + other hand 5"),
    ("9", "One hand 4 fingers + other hand 5"),
    ("+  Add", "1 finger on BOTH hands"),
    ("-  Subtract", "1 finger + 2 fingers"),
    ("*  Multiply", "1 finger + 3 fingers"),
    ("/  Divide", "1 finger + 4 fingers"),
    ("=  Calculate", "Closed fist on BOTH hands"),
    ("Delete", "2 fingers on BOTH hands"),
    ("Clear", "5 fingers on BOTH hands"),
    ("Exit", "Touch both index fingertips together"),
)


def euclidean_distance(point_a: Any, point_b: Any) -> float:
    """Return the 2D distance between two MediaPipe landmarks.

    Args:
        point_a: A landmark exposing ``.x`` and ``.y``.
        point_b: A landmark exposing ``.x`` and ``.y``.

    Returns:
        The straight-line distance in MediaPipe's normalised coordinate space.
    """
    return float(np.sqrt((point_a.x - point_b.x) ** 2 + (point_a.y - point_b.y) ** 2))


def count_fingers(hand_landmarks: Any, label: str) -> int:
    """Count how many fingers are extended on one hand.

    The thumb is judged horizontally (and mirrored for left vs right hands);
    the other four fingers are judged vertically by comparing the fingertip to
    the joint two positions below it.

    Args:
        hand_landmarks: A MediaPipe ``NormalizedLandmarkList`` for one hand.
        label: ``"Left"`` or ``"Right"`` as reported by MediaPipe.

    Returns:
        The number of extended fingers, 0-5.
    """
    fingers: list[int] = []
    landmarks = hand_landmarks.landmark

    # Thumb: compare x against the joint below it, mirrored per hand.
    thumb_tip, thumb_joint = landmarks[_TIP_IDS[0]], landmarks[_TIP_IDS[0] - 1]
    if label == "Left":
        fingers.append(1 if thumb_tip.x > thumb_joint.x else 0)
    else:
        fingers.append(1 if thumb_tip.x < thumb_joint.x else 0)

    # Remaining fingers: a fingertip above its PIP joint means the finger is up.
    for tip_id in _TIP_IDS[1:]:
        fingers.append(1 if landmarks[tip_id].y < landmarks[tip_id - 2].y else 0)

    return sum(fingers)


class GestureDetector:
    """Turns MediaPipe hand landmarks into :class:`GestureResult` objects.

    A gesture must be held steady for ``stability_frames`` consecutive frames
    before it is emitted, and the same gesture cannot fire again until
    ``cooldown`` seconds have passed. Together these remove the double-entry
    problem the original prototype had when a hand paused mid-pose.
    """

    def __init__(self, cooldown: float = 1.25, stability_frames: int = 3) -> None:
        """
        Args:
            cooldown: Minimum seconds between two accepted gestures.
            stability_frames: How many consecutive frames a pose must persist.
        """
        self.cooldown = cooldown
        self.stability_frames = max(1, stability_frames)
        self._last_emit_time: float = 0.0
        self._candidate: str | None = None
        self._candidate_streak: int = 0

    def reset(self) -> None:
        """Forget any in-progress gesture (used when the camera restarts)."""
        self._candidate = None
        self._candidate_streak = 0
        self._last_emit_time = 0.0

    @property
    def seconds_until_ready(self) -> float:
        """Seconds remaining before another gesture will be accepted."""
        return max(0.0, self.cooldown - (time.time() - self._last_emit_time))

    def detect(self, hand_data: Sequence[tuple[Any, str]], confidence: float = 0.0) -> GestureResult | None:
        """Recognise a gesture from the hands visible in the current frame.

        Args:
            hand_data: Up to two ``(landmarks, label)`` pairs.
            confidence: MediaPipe detection confidence for this frame.

        Returns:
            A :class:`GestureResult` if a stable, non-throttled gesture was
            recognised, otherwise ``None``.
        """
        token, kind, fingers = self._classify(hand_data)

        if token is None:
            # Nothing recognised: drop any partially-held candidate.
            self._candidate = None
            self._candidate_streak = 0
            return None

        # The exit gesture bypasses debouncing so quitting always feels instant.
        if kind is GestureType.EXIT:
            return GestureResult(token, kind, confidence, fingers)

        # Require the same pose across several frames before trusting it.
        if token == self._candidate:
            self._candidate_streak += 1
        else:
            self._candidate = token
            self._candidate_streak = 1

        if self._candidate_streak < self.stability_frames:
            return None

        if time.time() - self._last_emit_time < self.cooldown:
            return None

        self._last_emit_time = time.time()
        self._candidate_streak = 0
        logger.debug("Gesture accepted: %s (%s)", token, kind.value)
        return GestureResult(token, kind, confidence, fingers)

    def _classify(
        self, hand_data: Sequence[tuple[Any, str]]
    ) -> tuple[str | None, GestureType, tuple[int, ...]]:
        """Map the visible hands to a token without any timing logic.

        Split out from :meth:`detect` so the pure recognition rules can be
        unit-tested independently of debouncing.
        """
        # --- One hand: the digits 0 through 5 -----------------------------
        if len(hand_data) == 1:
            landmarks, label = hand_data[0]
            count = count_fingers(landmarks, label)
            if 0 <= count <= 5:
                return str(count), GestureType.DIGIT, (count,)
            return None, GestureType.DIGIT, (count,)

        # --- Two hands: operators, digits 6-9, and commands ---------------
        if len(hand_data) == 2:
            (hand1, label1), (hand2, label2) = hand_data
            f1 = count_fingers(hand1, label1)
            f2 = count_fingers(hand2, label2)
            pair = (f1, f2)
            fingers = (f1, f2)

            if pair == (1, 1):
                # Index fingers touching means exit; apart means addition.
                distance = euclidean_distance(hand1.landmark[8], hand2.landmark[8])
                if distance < _EXIT_TOUCH_DISTANCE:
                    return "exit", GestureType.EXIT, fingers
                return "+", GestureType.OPERATOR, fingers

            # Order-independent comparisons, so either hand can lead.
            unordered = {f1, f2}
            if unordered == {1, 2}:
                return "-", GestureType.OPERATOR, fingers
            if unordered == {1, 3}:
                return "*", GestureType.OPERATOR, fingers
            if unordered == {1, 4}:
                return "/", GestureType.OPERATOR, fingers
            if unordered == {1, 5}:
                return "6", GestureType.DIGIT, fingers
            if unordered == {2, 5}:
                return "7", GestureType.DIGIT, fingers
            if unordered == {3, 5}:
                return "8", GestureType.DIGIT, fingers
            if unordered == {4, 5}:
                return "9", GestureType.DIGIT, fingers
            if pair == (2, 2):
                return "del", GestureType.DELETE, fingers
            if pair == (0, 0):
                return "=", GestureType.EQUALS, fingers
            if pair == (5, 5):
                return "clear", GestureType.CLEAR, fingers

        return None, GestureType.DIGIT, ()
