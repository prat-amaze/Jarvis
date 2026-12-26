import time
import keyboard
import pyperclip


def get_selected_text(settle_ms: int = 100) -> str:
    """Copies any currently highlighted text via Ctrl+C and returns it."""
    # 1. Clear clipboard first so we can tell if nothing was actually selected
    pyperclip.copy("")
    time.sleep(0.05)

    # 2. Simulate Ctrl+C in whatever window is currently focused
    keyboard.send("ctrl+c")
    time.sleep(settle_ms / 1000)

    # 3. Read what landed in the clipboard (empty string "" if nothing was highlighted)
    try:
        return pyperclip.paste().strip()
    except Exception:
        return ""

time.sleep(2)
get_selected_text()
