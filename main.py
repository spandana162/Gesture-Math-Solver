"""Entry point for the Gesture Math Solver desktop application.

Run with::

    python main.py

Dependencies are checked up front so a missing package produces a clear
instruction rather than a traceback.
"""

from __future__ import annotations

import sys


def check_dependencies() -> list[str]:
    """Return the names of any required packages that are not installed.

    Returns:
        A list of missing pip package names. Empty if everything is present.
    """
    required = {
        "cv2": "opencv-python",
        "mediapipe": "mediapipe",
        "numpy": "numpy",
        "PIL": "Pillow",
    }

    missing: list[str] = []
    for module, package in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    return missing


def main() -> int:
    """Start the application.

    Returns:
        A process exit code: 0 on success, 1 on a fatal error.
    """
    missing = check_dependencies()
    if missing:
        print("Missing required packages:", ", ".join(missing))
        print("\nInstall them with:\n    pip install -r requirements.txt")
        return 1

    try:
        import tkinter  # noqa: F401 - presence check only
    except ImportError:
        print("Tkinter is not available in this Python installation.")
        print("On Debian/Ubuntu install it with:  sudo apt install python3-tk")
        return 1

    # Imported after the dependency check so errors stay readable.
    from src.ui.app import MathSolverApp
    from src.utils.logger import get_logger

    logger = get_logger(__name__)
    logger.info("Starting Gesture Math Solver")

    try:
        MathSolverApp().run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception as exc:  # noqa: BLE001 - last-resort handler
        logger.exception("Fatal error: %s", exc)
        print(f"\nThe application closed unexpectedly: {exc}")
        return 1

    logger.info("Application closed cleanly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
