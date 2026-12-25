import time
import keyboard
import pyperclip
from src.service.config import Settings

def paste_text(text: str, settings: Settings) -> None:
    """Copies text to clipboard and triggers paste at the current cursor."""
    if not text:
        return

    pyperclip.copy(text)
    time.sleep(settings.paste_settle_ms / 1000)
    keyboard.send(settings.paste_keystroke)