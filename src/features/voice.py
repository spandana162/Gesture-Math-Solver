"""Offline text-to-speech for announcing results.

Threading note (important):
    On Windows, ``pyttsx3`` drives SAPI5 through COM, and COM objects are bound
    to the thread that created them. An engine built on the main thread and then
    used from a worker thread fails silently -- no sound, no exception. So the
    engine is created *inside* the worker thread, and that thread initialises
    COM for itself first.

    If the persistent engine ever stops responding (a known SAPI5 quirk after
    long idle periods) the assistant falls back to building a fresh engine per
    phrase, which is slower but reliable.
"""

from __future__ import annotations

import os
import queue
import threading
from typing import Any

from src.utils.logger import get_logger

logger = get_logger(__name__)

#: How long callers will wait for the engine to finish starting up.
_STARTUP_TIMEOUT = 6.0


class VoiceAssistant:
    """Speaks short phrases aloud without blocking the caller.

    Example:
        >>> voice = VoiceAssistant(enabled=True)
        >>> voice.wait_until_ready()
        >>> voice.speak_result("2+2", "4")
        >>> voice.shutdown()
    """

    def __init__(self, enabled: bool = True, rate: int = 165) -> None:
        """
        Args:
            enabled: Whether speech is switched on.
            rate: Speech rate in words per minute.
        """
        self.enabled = enabled
        self.rate = rate
        self.available = False
        self.last_error: str = ""

        self._engine: Any = None
        # Commands are ("say", text) or ("rate", wpm); None means shut down.
        self._queue: queue.Queue[tuple[str, Any] | None] = queue.Queue()
        self._ready = threading.Event()
        self._per_phrase_mode = False  # Set if the persistent engine misbehaves.

        # Cheap check first: if the package is absent there is nothing to start.
        try:
            import pyttsx3  # noqa: F401
        except ImportError:
            self.last_error = "pyttsx3 is not installed"
            logger.warning("Voice unavailable: %s", self.last_error)
            self._ready.set()
            self._worker: threading.Thread | None = None
            return

        # The engine is built on this thread, not here. See the module docstring.
        self._worker = threading.Thread(target=self._run, daemon=True, name="voice-worker")
        self._worker.start()

    # ------------------------------------------------------------------
    # Worker thread
    # ------------------------------------------------------------------
    def _init_com(self) -> None:
        """Initialise COM for this thread on Windows.

        SAPI5 requires every thread that touches it to call ``CoInitialize``.
        Without this the engine is created but never produces audio.
        """
        if os.name != "nt":
            return
        try:
            import comtypes  # Ships as a pyttsx3 dependency on Windows.

            comtypes.CoInitialize()
            logger.debug("COM initialised for the voice thread")
        except Exception as exc:  # noqa: BLE001 - fall through and try anyway
            logger.debug("Could not initialise COM (%s); continuing", exc)

    def _build_engine(self) -> Any:
        """Construct and configure a pyttsx3 engine on the current thread."""
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", self.rate)
        engine.setProperty("volume", 1.0)
        return engine

    def _run(self) -> None:
        """Own the engine for its whole lifetime and speak whatever is queued."""
        self._init_com()

        try:
            self._engine = self._build_engine()
            self.available = True
            logger.info("Voice assistant ready")
        except Exception as exc:  # noqa: BLE001 - any failure means "no voice"
            self.available = False
            self.last_error = str(exc)
            logger.warning("Voice unavailable: %s", exc)
            self._ready.set()
            return
        finally:
            self._ready.set()

        while True:
            command = self._queue.get()
            try:
                if command is None:  # Shutdown sentinel.
                    break
                action, payload = command
                if action == "rate":
                    # The engine may only be touched from its owning thread.
                    self._engine.setProperty("rate", int(payload))
                elif action == "say" and payload:
                    self._speak_now(str(payload))
            except Exception as exc:  # noqa: BLE001 - the worker must survive
                logger.warning("Voice command failed: %s", exc)
            finally:
                self._queue.task_done()

        # Release the engine from the same thread that created it.
        try:
            if self._engine is not None:
                self._engine.stop()
        except Exception:  # noqa: BLE001
            pass

    def _speak_now(self, phrase: str) -> None:
        """Speak one phrase, degrading to per-phrase engines if needed."""
        if not self._per_phrase_mode:
            try:
                self._engine.say(phrase)
                self._engine.runAndWait()
                return
            except RuntimeError as exc:
                # "run loop already started" and friends: rebuild per phrase.
                logger.warning("Persistent engine failed (%s); switching mode", exc)
                self._per_phrase_mode = True

        # Fallback: a throwaway engine per phrase. Slower, but dependable.
        engine = self._build_engine()
        try:
            engine.say(phrase)
            engine.runAndWait()
        finally:
            try:
                engine.stop()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def wait_until_ready(self, timeout: float = _STARTUP_TIMEOUT) -> bool:
        """Block until the engine has finished starting.

        Args:
            timeout: Maximum seconds to wait.

        Returns:
            Whether speech ended up available.
        """
        self._ready.wait(timeout)
        return self.available

    def speak(self, text: str) -> bool:
        """Queue a phrase to be spoken.

        Args:
            text: What to say.

        Returns:
            ``True`` if queued, ``False`` if speech is off or unavailable.
        """
        if not self.enabled or not self.available or not text:
            return False

        # Drop pending *speech* so the newest result is not stuck behind a
        # backlog, but keep configuration commands, which must not be lost.
        preserved: list[tuple[str, Any]] = []
        while not self._queue.empty():
            try:
                command = self._queue.get_nowait()
            except queue.Empty:
                break
            if command is not None and command[0] != "say":
                preserved.append(command)
            self._queue.task_done()

        for command in preserved:
            self._queue.put(command)
        self._queue.put(("say", text))
        return True

    def speak_result(self, expression: str, result: str) -> bool:
        """Announce a completed calculation in natural language.

        Args:
            expression: The expression that was evaluated.
            result: The answer.

        Returns:
            Whether the phrase was queued.
        """
        return self.speak(f"{self._spoken_expression(expression)} equals {result}")

    def test(self) -> bool:
        """Speak a fixed phrase so the user can verify audio works.

        Returns:
            Whether the test phrase was queued.
        """
        was_enabled = self.enabled
        self.enabled = True
        queued = self.speak("Voice output is working correctly.")
        self.enabled = was_enabled
        return queued

    @staticmethod
    def _spoken_expression(expression: str) -> str:
        """Convert symbols to words so the engine reads them naturally."""
        replacements = {
            "+": " plus ",
            "-": " minus ",
            "*": " times ",
            "/": " divided by ",
            "%": " modulo ",
        }
        spoken = expression
        for symbol, word in replacements.items():
            spoken = spoken.replace(symbol, word)
        return " ".join(spoken.split())

    def set_enabled(self, enabled: bool) -> None:
        """Switch speech on or off at runtime."""
        self.enabled = enabled
        logger.info("Voice %s", "enabled" if enabled else "disabled")

    def set_rate(self, rate: int) -> None:
        """Change the speech rate.

        The change applies to the next phrase, since the engine may only be
        touched from its owning thread.
        """
        self.rate = rate
        if self.available:
            self._queue.put(("rate", rate))

    def shutdown(self) -> None:
        """Stop the worker thread and release the engine."""
        if self._worker is not None and self._worker.is_alive():
            self._queue.put(None)
            self._worker.join(timeout=3.0)
        self.available = False
