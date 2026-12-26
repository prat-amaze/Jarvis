"""Speaks a clarification question when an act session lacks enough information."""
import subprocess

from graph.state import JarvisState

# espeak ships with most Windows dev setups and takes plain text on stdin.
# Replace with a real TTS service when one is configured.
_ENGINE = "espeak"


def speak(text: str) -> str:
    """Says the text out loud and returns it, so callers can log it."""
    if not text:
        return ""
    try:
        subprocess.run([_ENGINE, text], check=False, capture_output=True)
    except FileNotFoundError:
        # No engine on this machine. The text is still in state for the audit log.
        pass
    return text


def tts(state: JarvisState) -> JarvisState:
    """Says the clarification question the act loop wrote to output."""
    text = speak(state.get("output", ""))
    return {"output": text} if text else {}
