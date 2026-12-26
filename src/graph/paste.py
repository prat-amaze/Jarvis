"""Pastes the transcript wherever your cursor is."""
import time

import keyboard
import pyperclip

from config import settings
from graph.state import JarvisState


def paste(state: JarvisState) -> JarvisState:
    """Copies the text to the clipboard and pastes it at the cursor."""
    text = state.get("final_text") or state.get("transcript", "")
    if not text:
        return {}

    pyperclip.copy(text)
    time.sleep(settings.paste_settle_ms / 1000)
    keyboard.send(settings.paste_keystroke)
    return {}
