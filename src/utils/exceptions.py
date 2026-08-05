"""Custom exception hierarchy for the Gesture Math Solver.

Using specific exceptions (instead of bare `except:`) lets the UI layer show
user-friendly messages and decide what is recoverable and what is fatal.
"""


class MathSolverError(Exception):
    """Base class for every error raised by this application."""

    #: Message shown to the end user. Subclasses override this.
    user_message: str = "Something went wrong."

    def __init__(self, message: str = "", user_message: str | None = None) -> None:
        super().__init__(message or self.user_message)
        if user_message is not None:
            self.user_message = user_message


class CameraError(MathSolverError):
    """Raised when the webcam cannot be opened or a frame cannot be read."""

    user_message = "Camera Not Found"


class FrameReadError(CameraError):
    """Raised when the camera is open but a frame could not be grabbed."""

    user_message = "Lost Camera Feed"


class GestureError(MathSolverError):
    """Raised when a gesture cannot be interpreted."""

    user_message = "Invalid Gesture"


class CalculationError(MathSolverError):
    """Raised when an expression cannot be evaluated safely."""

    user_message = "Invalid Expression"


class SettingsError(MathSolverError):
    """Raised when settings cannot be loaded or saved."""

    user_message = "Could not save settings"


class VoiceError(MathSolverError):
    """Raised when the text-to-speech engine is unavailable."""

    user_message = "Voice output unavailable"
