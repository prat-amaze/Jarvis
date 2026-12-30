import time
import keyboard
import pyperclip


def get_selected_text(settle_ms: int = 100) -> str:
    """Copies any currently highlighted text via Ctrl+C and returns it."""
    pyperclip.copy("")  # Clear first, so an empty result means nothing was selected.
    time.sleep(0.05)

    keyboard.send("ctrl+c")  # Simulate copy in whatever window is focused.
    time.sleep(settle_ms / 1000)

    try:
        return pyperclip.paste().strip()  # Whatever landed in the clipboard.
    except Exception:
        return ""
