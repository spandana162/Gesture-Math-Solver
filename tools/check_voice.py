"""Voice diagnostic.

Run this to find out exactly why speech is or is not working:

    python tools/check_voice.py

It checks each layer in turn -- package, engine, installed voices, direct
playback, then the app's own threaded assistant -- and reports where it breaks.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

PASS = "[PASS]"
FAIL = "[FAIL]"
INFO = "[INFO]"


def main() -> int:
    """Run every check and print a verdict.

    Returns:
        0 if speech works, 1 otherwise.
    """
    print("=" * 60)
    print("VOICE DIAGNOSTIC")
    print("=" * 60)
    print(f"{INFO} Python  : {sys.version.split()[0]}")
    print(f"{INFO} Platform: {sys.platform} (os.name={os.name})")
    print()

    # --- 1. Is the package installed? --------------------------------
    print("1. pyttsx3 package")
    try:
        import pyttsx3

        version = getattr(pyttsx3, "__version__", "unknown")
        print(f"   {PASS} installed (version {version})")
    except ImportError:
        print(f"   {FAIL} not installed")
        print()
        print("   FIX:  pip install pyttsx3")
        return 1

    # --- 2. Windows COM support --------------------------------------
    if os.name == "nt":
        print("\n2. COM support (Windows SAPI5)")
        try:
            import comtypes

            comtypes.CoInitialize()
            print(f"   {PASS} comtypes available, COM initialised")
        except ImportError:
            print(f"   {FAIL} comtypes missing")
            print("   FIX:  pip install comtypes")
            return 1
        except Exception as exc:  # noqa: BLE001
            print(f"   {INFO} CoInitialize said: {exc} (usually harmless)")
    else:
        print("\n2. COM support")
        print(f"   {INFO} not applicable on this platform")
        if sys.platform.startswith("linux"):
            print(f"   {INFO} Linux needs espeak:  sudo apt install espeak")

    # --- 3. Can an engine be created? --------------------------------
    print("\n3. Engine creation")
    try:
        engine = pyttsx3.init()
        print(f"   {PASS} engine created")
    except Exception as exc:  # noqa: BLE001
        print(f"   {FAIL} could not create engine: {exc}")
        print("\n   Common causes: no audio output device, or the speech")
        print("   subsystem is disabled. Check Windows Settings > System > Sound.")
        return 1

    # --- 4. Are any voices installed? --------------------------------
    print("\n4. Installed voices")
    try:
        voices = engine.getProperty("voices") or []
        if not voices:
            print(f"   {FAIL} no voices installed")
            print("   FIX (Windows): Settings > Time & Language > Speech")
            print("                  > Manage voices > Add voices")
            return 1
        print(f"   {PASS} {len(voices)} voice(s) found:")
        for voice in voices[:5]:
            name = getattr(voice, "name", "unnamed")
            print(f"        - {name}")
    except Exception as exc:  # noqa: BLE001
        print(f"   {FAIL} could not list voices: {exc}")
        return 1

    # --- 5. Direct playback ------------------------------------------
    print("\n5. Direct playback (listen now)")
    print("   Speaking: 'Direct test. One. Two. Three.'")
    try:
        engine.setProperty("rate", 165)
        engine.setProperty("volume", 1.0)
        engine.say("Direct test. One. Two. Three.")
        engine.runAndWait()
        print(f"   {PASS} playback call completed")
    except Exception as exc:  # noqa: BLE001
        print(f"   {FAIL} playback failed: {exc}")
        return 1

    # --- 6. The app's threaded assistant ------------------------------
    print("\n6. Application voice assistant (threaded)")
    print("   Speaking: 'twelve plus seven equals nineteen'")
    from src.features.voice import VoiceAssistant

    assistant = VoiceAssistant(enabled=True, rate=165)
    if not assistant.wait_until_ready(timeout=8.0):
        print(f"   {FAIL} assistant reported unavailable: {assistant.last_error}")
        assistant.shutdown()
        return 1

    assistant.speak_result("12+7", "19")
    time.sleep(4.0)  # Give the worker time to finish speaking.
    assistant.shutdown()
    print(f"   {PASS} assistant ran without error")

    # --- Verdict ------------------------------------------------------
    print()
    print("=" * 60)
    print("All checks passed.")
    print()
    print("If you heard BOTH phrases, voice is working -- make sure the")
    print("toolbar in the app shows 'Voice: On' (click it to toggle).")
    print()
    print("If you heard NOTHING, the speech engine reports success but no")
    print("audio is reaching your speakers. Check:")
    print("  - system volume and the correct output device")
    print("  - Windows Settings > System > Sound > Volume mixer")
    print("    (Python may be muted there individually)")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
