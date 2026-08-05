# Gesture Math Solver

A real-time desktop calculator controlled entirely by hand gestures. Point your webcam at your hands, show finger combinations to build an arithmetic expression, and the application recognises, evaluates, and speaks the answer aloud.

Built with Python, OpenCV, MediaPipe and Tkinter.

---

## Overview

Traditional calculators require touch. This project explores a hands-free alternative built on computer vision: MediaPipe extracts 21 landmarks per hand from a live camera feed, a gesture layer converts finger positions into digits and operators, and a safe expression evaluator computes the result — all at interactive frame rates on a standard laptop webcam.

The application is designed for accessibility use cases and as a practical exercise in real-time computer vision, concurrent programming, and desktop UI architecture.

---

## Features

**Gesture recognition**
- Digits 0–9 and the four arithmetic operators via one- and two-hand poses
- Delete, clear, calculate and exit commands
- Multi-frame stability filtering to eliminate false triggers during hand transitions

**Interface**
- Cinematic animated loading screen with real startup-stage reporting
- Live HUD overlay: expression, result, FPS, camera status, detection confidence, active gesture
- Glowing fingertip cursor with an expanding ripple on every recognised gesture
- Three themes — Dark, Light and Cyberpunk — switchable at runtime without restart
- Collapsible gesture guide, calculation history and workflow panels

**Functionality**
- Calculation history with text and JSON export
- One-click screenshot capture, timestamped into `assets/screenshots/`
- Offline text-to-speech announcement of every result
- Full keyboard input as an alternative to gestures
- Persistent settings for camera, sensitivity, FPS cap, voice and theme

**Engineering**
- Threaded capture pipeline that never blocks the UI
- Typed, documented, modular codebase with a dedicated test suite
- Graceful degradation: missing camera, missing TTS engine, and corrupt config files are all recoverable

---

## Architecture

```
Camera → MediaPipe → Gesture Recognition → Expression Builder → Calculator → Result
```

| Stage | Module | Responsibility |
|---|---|---|
| Camera | `src/core/camera.py` | Frame capture, FPS limiting, auto-recovery |
| MediaPipe | `src/core/camera.py` | 21-landmark hand detection per frame |
| Gesture Recognition | `src/core/gesture.py` | Finger counting, pose → token mapping, debouncing |
| Expression Builder | `src/core/calculator.py` | Token accumulation and input validation |
| Calculator | `src/core/calculator.py` | AST-whitelisted arithmetic evaluation |
| Result | `src/ui/`, `src/features/` | Display, speech, history, screenshots |

```
mathSolver/
├── main.py                     Entry point and dependency check
├── requirements.txt
├── config/settings.json        Created on first run
├── assets/screenshots/         Captured screenshots
├── src/
│   ├── core/
│   │   ├── camera.py           CameraManager, FrameData
│   │   ├── gesture.py          GestureDetector, finger counting
│   │   ├── calculator.py       SafeCalculator, ExpressionBuilder
│   │   └── workflow.py         Pipeline description
│   ├── features/
│   │   ├── history.py          HistoryManager with export
│   │   ├── settings.py         Settings dataclass and persistence
│   │   ├── voice.py            Threaded text-to-speech
│   │   └── screenshot.py       Timestamped capture
│   ├── ui/
│   │   ├── app.py              Main window and camera loop
│   │   ├── theme.py            Dark / Light / Cyberpunk palettes
│   │   ├── splash.py           Animated loading screen
│   │   ├── overlay.py          HUD, cursor and ripple rendering
│   │   ├── panels.py           Guide, history and workflow panels
│   │   ├── settings_window.py  Modal settings dialog
│   │   └── widgets.py          Themed reusable widgets
│   └── utils/
│       ├── logger.py           Centralised logging
│       └── exceptions.py       Typed exception hierarchy
└── tests/test_core.py          Unit tests (no camera required)
```

### Design decisions

**Threading model.** Camera capture runs on a worker thread and hands frames to the UI through a bounded queue. When the UI falls behind, stale frames are dropped rather than queued, keeping input latency low. All Tkinter calls stay on the main thread, since Tk is not thread-safe.

**Safe evaluation.** The original prototype called Python's builtin `eval()` on the expression string. Because the keyboard-input feature makes arbitrary strings reachable, evaluation is now performed by walking an AST with an explicit whitelist of numeric literals and five operators. Anything else — function calls, attribute access, comprehensions, imports — is rejected before execution. This is covered by a dedicated test that asserts seven representative injection payloads are refused.

**Voice threading.** On Windows, `pyttsx3` drives SAPI5 through COM, and COM
objects are bound to the thread that creates them. An engine built on the main
thread and called from a worker thread fails silently — no audio, no exception.
The engine is therefore created *inside* its worker thread, which initialises
COM for itself first. A per-phrase fallback engine covers the case where the
persistent engine stops responding.

**Gesture debouncing.** A pose must persist for a configurable number of consecutive frames before it registers, and a cooldown prevents repeats. This addressed double-entry when a hand paused mid-transition between two poses.

---

## Installation

**Requirements:** Python 3.10 or newer, and a webcam.

```bash
git clone <repository-url>
cd mathSolver

python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
python main.py
```

On Debian/Ubuntu, Tkinter may need installing separately:

```bash
sudo apt install python3-tk
```

### Python version

MediaPipe 0.10.x is required because it provides the `solutions.hands` API used
here; MediaPipe 1.0.0 removed that API. Version 0.10.21 publishes wheels for
**Python 3.9 through 3.12 only**, so Python 3.13+ will fail to install it.

### Voice output

Voice requires `pyttsx3` (plus `comtypes` on Windows), both listed in
`requirements.txt`. If unavailable the app still runs with speech disabled and
the toolbar shows `Voice: N/A`.

To diagnose no-sound problems:

```bash
python tools/check_voice.py
```

It checks the package, COM initialisation, installed system voices, direct
playback and the threaded assistant in turn, and reports exactly which step
fails. You can also press **Ctrl + Shift + V** in the app, or use
**Settings → Voice Assistant → Test Voice**.

---

## Usage

### Gesture reference

| Gesture | Action |
|---|---|
| 0–5 fingers on one hand | Digits 0–5 |
| 1 + 5 fingers | 6 |
| 2 + 5 fingers | 7 |
| 3 + 5 fingers | 8 |
| 4 + 5 fingers | 9 |
| 1 finger on both hands | Add |
| 1 + 2 fingers | Subtract |
| 1 + 3 fingers | Multiply |
| 1 + 4 fingers | Divide |
| Closed fist, both hands | Calculate |
| 2 fingers on both hands | Delete last input |
| 5 fingers on both hands | Clear |
| Index fingertips touching | Exit |

### Keyboard shortcuts

| Key | Action |
|---|---|
| `0`–`9`, `+ - * / %` | Type into the expression |
| `Enter` | Calculate |
| `Backspace` | Delete last character |
| `Delete` | Clear expression |
| `Ctrl + S` | Capture screenshot |
| `Ctrl + T` | Cycle theme |
| `Ctrl + Shift + V` | Test voice output |
| `Esc` | Exit |

---

## Testing

```bash
python tests/test_core.py
# or, with pytest installed:
python -m pytest tests/ -v
```

The suite covers arithmetic correctness, malicious-input rejection, expression building, finger counting, all twelve two-hand gesture combinations, debouncing, history export, settings persistence and clamping, and theme completeness. It uses fake landmark objects, so no camera is needed.

---

## Technologies

| Technology | Purpose |
|---|---|
| Python 3.10+ | Core language |
| OpenCV | Frame capture, image processing, overlay rendering |
| MediaPipe | Hand landmark detection |
| NumPy | Vector maths for landmark distances |
| Tkinter | Desktop UI |
| Pillow | Bridges OpenCV frames into Tkinter |
| pyttsx3 | Offline text-to-speech |

---

## Screenshots

Capture these with the in-app **Capture** button (`Ctrl + S`); files are written to `assets/screenshots/`.

| Screen | How to reach it |
|---|---|
| Loading screen | Shown automatically at startup |
| Main dashboard | Default view once the camera is live |
| Gesture detection | Hold a hand in frame with the skeleton overlay on |
| Expression builder | Enter several digits and an operator |
| Solved result | Perform the calculate gesture |
| History panel | Right sidebar, after a few calculations |
| Settings window | Toolbar → Settings |
| Theme switcher | Toolbar → Theme (cycles Dark / Light / Cyberpunk) |

---

## Performance

| Optimisation | Effect |
|---|---|
| MediaPipe `model_complexity=0` | Substantially lower CPU than the default model |
| Configurable FPS cap | Prevents the capture loop consuming a full core |
| Frame dropping under load | Keeps latency low when the UI is busy |
| `writeable=False` on RGB frames | Avoids a buffer copy inside MediaPipe |
| Camera buffer size of 1 | Prefers fresh frames over queued stale ones |
| Exponentially smoothed FPS counter | Stable readout instead of per-frame flicker |

---

## Future improvements

- Custom-trained gesture model to replace heuristic finger counting, extending the vocabulary beyond 0–9
- Scientific functions: square root, trigonometry, parentheses via dedicated gestures
- Multi-hand user calibration to adapt thresholds to individual hand shapes
- Gesture macro recording for frequently used expressions
- Packaged executables via PyInstaller for distribution without a Python install
- Optional cloud sync for calculation history

---

## Author

**Murala Chinni Spandana**
B.Tech Computer Science & Engineering (Cybersecurity)

GitHub: [spandana162](https://github.com/spandana162) · LinkedIn: [spandana-murala](https://linkedin.com/in/spandana-murala)
