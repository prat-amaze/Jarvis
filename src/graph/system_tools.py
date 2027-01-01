"""System control tools for the act agent: lock, volume, sleep, shutdown, screenshot."""

import ctypes
import subprocess
from datetime import datetime
from pathlib import Path

import keyboard
from langchain_core.tools import tool
from PIL import ImageGrab
from pycaw.pycaw import AudioUtilities

# Default save location when a screenshot isn't given a path.
SCREENSHOT_DIR = Path.home() / "Pictures" / "Jarvis Screenshots"


# ---------------------------------------------------------------- leaf: lock

@tool
def lock_screen() -> str:
    """Locks the Windows session, same as Win+L."""
    ctypes.windll.user32.LockWorkStation()
    return "Locked the screen."


# ---------------------------------------------------------------- leaf: volume

@tool
def mute_volume() -> str:
    """Toggles system mute, like pressing the physical mute key."""
    keyboard.send("volume mute")
    return "Toggled mute."


@tool
def set_volume(level: int) -> str:
    """Sets the system volume to an exact level.

    level: 1 to 100. Returns an error string if out of range.
    """
    if not 1 <= level <= 100:
        return f"Volume must be between 1 and 100, got {level}."
    AudioUtilities.GetSpeakers().volume_percent = level
    return f"Volume set to {level}."


# ---------------------------------------------------------------- leaf: sleep

@tool
def sleep_pc() -> str:
    """Puts the machine to sleep."""
    ctypes.windll.powrprof.SetSuspendState(False, True, False)
    return "Sleeping."


# ---------------------------------------------------------------- leaf: shutdown

@tool
def shutdown_pc() -> str:
    """Shuts down the machine immediately."""
    result = subprocess.run(
        ["shutdown", "/s", "/t", "0"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        error = result.stderr.strip() or result.stdout.strip()
        return f"Could not shut down: {error}"
    return "Shutting down."


# ---------------------------------------------------------------- leaf: screenshot

@tool
def take_screenshot(path: str | None = None) -> str:
    """Takes a screenshot and saves it as a PNG.

    path: where to save it. Defaults to a timestamped file under
    Pictures/Jarvis Screenshots if not given. Creates missing parent folders.
    """
    if path is None:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        path = str(SCREENSHOT_DIR / f"{datetime.now():%Y-%m-%d %H-%M-%S}.png")
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    ImageGrab.grab().save(path)
    return f"Saved screenshot to {path}."
