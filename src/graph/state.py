"""State shared between nodes. Every node reads some keys and returns the ones it fills in."""
from typing import TypedDict


class JarvisState(TypedDict, total=False):
    # The transcript, produced by speech-to-text before the graph runs.
    transcript: str
    # The route the router node picked.
    route: str
    # The text highlighted in the focused window when the turn started. Empty
    # when nothing was selected.
    selection: str
    # Context layer build from transcript + selection
    context_layer: str
    # Recent turns, newest last. Bounded by settings.history_size. dictation and
    # compose close after one turn, act stays open until the loop stops.
    history: list[dict]
    # True while an act session owns the transcript, so the router is skipped and
    # the transcript is treated as the next turn of the loop.
    session_active: bool
    # The tool calls the model asked for, and what each one returned.
    tool_calls: list[dict]
    tool_results: list[dict]
    # The text the act loop produced, or the clarification question it wants to ask.
    output: str
    # The approval channel: an irreversible command waiting on the approval hotkey.
    pending_approval: dict
    # Final text to paste at the cursor. Absent when the turn ends in speech only.
    final_text: str


def trim_history(history: list[dict], limit: int) -> list[dict]:
    """Drops the oldest turns so the window stays bounded.

    Every write to history goes through this, otherwise the bound is only on paper.
    """
    return history[-limit:] if limit > 0 else []
