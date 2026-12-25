"""Pastes the transcript wherever your cursor is."""
import time

import keyboard
import pyperclip

from src.graph.state import JarvisState
from src.service.config import settings


def paste(state: JarvisState) -> JarvisState:
    """Copies the transcript to the clipboard and pastes it at the cursor."""
    text = state.get("transcript", "")
    if not text:
        return {}

    pyperclip.copy(text)
    time.sleep(settings.paste_settle_ms / 1000)
    keyboard.send(settings.paste_keystroke)
    return {}
