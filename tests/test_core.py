"""Unit tests for the pure-logic layers (no camera or GUI required).

Run with::

    python -m pytest tests/ -v
    python tests/test_core.py      # also works without pytest
"""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.calculator import ExpressionBuilder, SafeCalculator
from src.core.gesture import GestureDetector, GestureType, count_fingers
from src.features.history import HistoryManager
from src.features.settings import Settings, SettingsManager
from src.ui.theme import THEMES, get_theme, next_theme
from src.utils.exceptions import CalculationError


# ----------------------------------------------------------------------
# Test doubles for MediaPipe landmarks
# ----------------------------------------------------------------------
@dataclass
class FakeLandmark:
    """Stands in for a MediaPipe normalised landmark."""

    x: float
    y: float
    z: float = 0.0


class FakeHand:
    """A hand whose finger states we control directly.

    Builds the 21 landmarks MediaPipe would supply, positioned so that
    :func:`count_fingers` sees exactly the fingers we asked for.
    """

    def __init__(self, fingers_up: int, label: str = "Right", index_x: float = 0.5) -> None:
        self.landmark = [FakeLandmark(0.5, 0.5) for _ in range(21)]
        tip_ids = (4, 8, 12, 16, 20)

        # Thumb: for a "Right" hand, tip.x < joint.x means extended.
        thumb_extended = fingers_up >= 1
        self.landmark[4] = FakeLandmark(0.30 if thumb_extended else 0.50, 0.5)
        self.landmark[3] = FakeLandmark(0.40, 0.5)

        # Four fingers: tip.y < joint.y means extended.
        remaining = max(0, fingers_up - (1 if thumb_extended else 0))
        for position, tip_id in enumerate(tip_ids[1:]):
            extended = position < remaining
            self.landmark[tip_id] = FakeLandmark(index_x, 0.20 if extended else 0.80)
            self.landmark[tip_id - 2] = FakeLandmark(index_x, 0.50)

        # Landmark 8 is the index fingertip, used for the exit-distance check.
        self.landmark[8] = FakeLandmark(index_x, self.landmark[8].y)


def make_hand(fingers: int, label: str = "Right", index_x: float = 0.5) -> tuple[FakeHand, str]:
    """Build a ``(hand, label)`` pair with a known finger count."""
    return FakeHand(fingers, label, index_x), label


# ----------------------------------------------------------------------
# Calculator
# ----------------------------------------------------------------------
def test_calculator_arithmetic() -> None:
    """Basic arithmetic evaluates correctly."""
    calc = SafeCalculator()
    cases = {
        "2+2": "4",
        "10-3": "7",
        "6*7": "42",
        "10/4": "2.5",
        "2+3*4": "14",       # Precedence is respected.
        "10%3": "1",
        "2**8": "256",
        "-5+8": "3",
    }
    for expression, expected in cases.items():
        actual = calc.evaluate(expression)
        assert actual == expected, f"{expression} -> {actual}, expected {expected}"
    print("PASS  calculator arithmetic")


def test_calculator_rejects_malicious_input() -> None:
    """The AST whitelist blocks code execution -- the key security fix."""
    calc = SafeCalculator()
    attacks = [
        "__import__('os').system('echo pwned')",
        "open('/etc/passwd').read()",
        "[x for x in range(10)]",
        "eval('2+2')",
        "().__class__.__bases__",
        "lambda: 1",
        "print('hi')",
    ]
    for attack in attacks:
        try:
            calc.evaluate(attack)
        except CalculationError:
            continue  # Correctly refused.
        raise AssertionError(f"SECURITY: {attack!r} was not rejected")
    print(f"PASS  calculator rejected {len(attacks)} malicious inputs")


def test_calculator_error_handling() -> None:
    """Bad arithmetic produces friendly errors, not crashes."""
    calc = SafeCalculator()
    for bad in ("1/0", "", "2++", "9**999"):
        try:
            calc.evaluate(bad)
        except CalculationError as exc:
            assert exc.user_message, "error must carry a user-facing message"
            continue
        raise AssertionError(f"{bad!r} should have raised")
    print("PASS  calculator error handling")


def test_expression_builder() -> None:
    """Tokens accumulate, delete and clear behave, and results are stored."""
    builder = ExpressionBuilder()
    for token in "12+7":
        assert builder.append(token)
    assert builder.expression == "12+7"

    assert builder.calculate() == "19"
    assert builder.result == "19"

    builder.delete()
    assert builder.expression == "12+"

    builder.clear()
    assert builder.expression == "" and builder.result == ""

    # Consecutive operators collapse instead of creating "5++".
    for token in "5++":
        builder.append(token)
    assert builder.expression == "5+", builder.expression

    # Disallowed characters are refused.
    assert not builder.append("a")

    # The length cap holds.
    builder.clear()
    for _ in range(ExpressionBuilder.MAX_LENGTH + 20):
        builder.append("1")
    assert len(builder.expression) == ExpressionBuilder.MAX_LENGTH
    print("PASS  expression builder")


# ----------------------------------------------------------------------
# Gestures
# ----------------------------------------------------------------------
def test_count_fingers() -> None:
    """The finger counter reads each configured hand correctly."""
    for expected in range(6):
        hand, label = make_hand(expected)
        actual = count_fingers(hand, label)
        assert actual == expected, f"expected {expected} fingers, counted {actual}"
    print("PASS  count_fingers 0-5")


def test_single_hand_digits() -> None:
    """One hand showing N fingers produces the digit N."""
    detector = GestureDetector(cooldown=0.0, stability_frames=1)
    for digit in range(6):
        detector.reset()
        result = detector.detect([make_hand(digit)])
        assert result is not None, f"no gesture for {digit} fingers"
        assert result.token == str(digit)
        assert result.kind is GestureType.DIGIT
    print("PASS  single-hand digits 0-5")


def test_two_hand_gestures() -> None:
    """Two-hand combinations map to the original prototype's tokens."""
    detector = GestureDetector(cooldown=0.0, stability_frames=1)
    # (left fingers, right fingers) -> expected token
    expectations = {
        (1, 1): "+",
        (1, 2): "-",
        (2, 1): "-",     # Order does not matter.
        (1, 3): "*",
        (1, 4): "/",
        (1, 5): "6",
        (2, 5): "7",
        (3, 5): "8",
        (4, 5): "9",
        (2, 2): "del",
        (0, 0): "=",
        (5, 5): "clear",
    }
    for (left, right), expected in expectations.items():
        detector.reset()
        # Keep the index fingertips far apart so (1,1) is "+" and not "exit".
        hands = [make_hand(left, index_x=0.2), make_hand(right, index_x=0.9)]
        result = detector.detect(hands)
        assert result is not None, f"no gesture for {left}+{right}"
        assert result.token == expected, f"{left}+{right} -> {result.token}, want {expected}"
    print(f"PASS  two-hand gestures ({len(expectations)} combinations)")


def test_exit_gesture() -> None:
    """Touching index fingertips triggers exit rather than addition."""
    detector = GestureDetector(cooldown=0.0, stability_frames=1)
    hands = [make_hand(1, index_x=0.50), make_hand(1, index_x=0.51)]
    result = detector.detect(hands)
    assert result is not None and result.kind is GestureType.EXIT
    print("PASS  exit gesture")


def test_gesture_debounce() -> None:
    """A pose must be held for several frames before it registers."""
    detector = GestureDetector(cooldown=0.0, stability_frames=3)
    hands = [make_hand(3)]
    assert detector.detect(hands) is None, "fired on frame 1"
    assert detector.detect(hands) is None, "fired on frame 2"
    assert detector.detect(hands) is not None, "should fire on frame 3"
    print("PASS  gesture debounce")


# ----------------------------------------------------------------------
# History, settings, themes
# ----------------------------------------------------------------------
def test_history() -> None:
    """History stores newest-first and exports to text and JSON."""
    history = HistoryManager(max_entries=3)
    history.add("1+1", "2")
    history.add("2+2", "4")
    assert history.count == 2
    assert history.entries[0].expression == "2+2", "newest entry should be first"

    # The cap evicts the oldest entries.
    history.add("3+3", "6")
    history.add("4+4", "8")
    assert history.count == 3
    assert all(e.expression != "1+1" for e in history)

    with tempfile.TemporaryDirectory() as tmp:
        text_path = history.export_text(Path(tmp) / "history.txt")
        assert text_path.exists() and "4+4 = 8" in text_path.read_text()

        json_path = history.export_json(Path(tmp) / "history.json")
        assert json_path.exists() and '"entries"' in json_path.read_text()

    history.clear()
    assert history.count == 0
    print("PASS  history store and export")


def test_settings_roundtrip() -> None:
    """Settings survive a save/load cycle and bad values are clamped."""
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "settings.json"
        manager = SettingsManager(config)

        settings = Settings(theme="cyberpunk", max_fps=45, voice_enabled=False)
        manager.save(settings)
        assert config.exists()

        reloaded = SettingsManager(config).load()
        assert reloaded.theme == "cyberpunk"
        assert reloaded.max_fps == 45
        assert reloaded.voice_enabled is False

        # Out-of-range values are pulled back into bounds.
        wild = Settings(max_fps=9999, detection_confidence=5.0, theme="nonsense").clamp()
        assert wild.max_fps == 60
        assert wild.detection_confidence == 0.95
        assert wild.theme == "dark"

        # A corrupt config falls back to defaults instead of crashing.
        config.write_text("{ not valid json")
        assert SettingsManager(config).load().theme == "dark"
    print("PASS  settings persistence and clamping")


def test_themes() -> None:
    """Every theme is complete and the switcher cycles through them."""
    for name, theme in THEMES.items():
        assert theme.name == name
        for field_name in ("bg", "surface", "text", "accent", "error"):
            value = getattr(theme, field_name)
            assert value.startswith("#") and len(value) == 7, f"{name}.{field_name} bad"
        for field_name in ("overlay_bg", "overlay_text", "cursor"):
            value = getattr(theme, field_name)
            assert len(value) == 3 and all(0 <= c <= 255 for c in value)

    assert get_theme("nope").name == "dark", "unknown theme should fall back"

    # Cycling visits every theme and returns to the start.
    seen, current = [], "dark"
    for _ in range(len(THEMES)):
        seen.append(current)
        current = next_theme(current)
    assert current == "dark" and len(set(seen)) == len(THEMES)
    print(f"PASS  themes ({len(THEMES)} complete palettes)")


def run_all() -> int:
    """Run every test and report the outcome."""
    tests = [
        test_calculator_arithmetic,
        test_calculator_rejects_malicious_input,
        test_calculator_error_handling,
        test_expression_builder,
        test_count_fingers,
        test_single_hand_digits,
        test_two_hand_gestures,
        test_exit_gesture,
        test_gesture_debounce,
        test_history,
        test_settings_roundtrip,
        test_themes,
    ]

    failures = 0
    print("=" * 58)
    for test in tests:
        try:
            test()
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAIL  {test.__name__}: {exc}")
    print("=" * 58)
    print(f"{len(tests) - failures}/{len(tests)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run_all())
