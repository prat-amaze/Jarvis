"""State shared between nodes. Every node reads some keys and returns the ones it fills in."""
from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class JarvisState(TypedDict, total=False):
    transcript: str # The transcript, produced by speech-to-text before the graph runs.
    # The previous finished task's own messages, carried forward so the
    # router can place an elliptical follow-up like "tighten it" against.
    # Independent of messages, which only ever holds the task in progress.
    # Nothing is filtered out here: router.py slices it to
    # settings.router_history_turns and renders it where it is read.
    history: list
    route: str # The route the router node picked.
    selection: str # The text highlighted in the focused window when the turn started. Empty when nothing was selected.
    system_prompt: str # The system prompt the agent ran with, before any memory was added to it.
    # The conversation: the instruction, each model turn, and each tool result.
    # The source of truth for a session's turns, so recent turns are sliced from
    # here rather than kept in a second list.
    messages: Annotated[list, add_messages]
    model_turns: int # Model calls spent on the turn in progress, so a tool loop can be bounded.
    session_active: bool # True while a session is going on, howt key stays paused while it is enabled
    output: str # The text the act loop produced, or the clarification question it wants to ask.
    # One entry per tool call from the turn in progress, keyed by tool_call_id.
    # True once it is safe to run, False if the user rejected it, the spoken
    # answer if it was a clarifying question, None while still waiting on one.
    tool_resolutions: dict
    # A resumed utterance that answers act's pending clarifying question. Kept
    # separate from transcript so the original instruction is not overwritten.
    clarifying_transcript: str
    approval_response: bool # True or False from the approval/rejection hotkey, answering act's pending irreversible tool call.
    awaiting: str # What act is paused on: "clarification" or "approval". Tells main.py which hotkey channel to wait on next.
    final_text: str # Final text to paste at the cursor. Absent when the turn ends in speech only.
