"""State shared between nodes. Every node reads some keys and returns the ones it fills in."""
from typing import TypedDict


class JarvisState(TypedDict, total=False):
    # The transcript, produced by speech-to-text before the graph runs.
    transcript: str
