"""Picks what to do with the transcript: dictation, compose, or act.

Wake-word rule, first word only (how Alexa/Siri wake words work):
"Scribe ..." -> compose, "Jarvis ..." -> act, anything else -> dictation.
"""
from graph.state import JarvisState

COMPOSE_WAKE_WORD = "scribe"
ACT_WAKE_WORD = "jarvis"


# --- leaf: pick a route from a transcript alone ---

def _first_word(transcript: str) -> str:
    """Lowercases and strips punctuation off the first word, empty string if there is none."""
    words = transcript.split()
    if not words:
        return ""
    return words[0].strip(".,!?;:—-").lower()


def _route_for(transcript: str) -> str:
    """The deterministic wake-word rule, transcript in isolation."""
    first = _first_word(transcript)
    if first == COMPOSE_WAKE_WORD:
        return "compose"
    if first == ACT_WAKE_WORD:
        return "act"
    return "dictation"


# --- node ---

def router(state: JarvisState) -> JarvisState:
    """Picks what to do with the transcript."""
    if state.get("session_active"):
        # An open act session owns the transcript.
        return {"route": "act"}
    return {"route": _route_for(state.get("transcript", ""))}
