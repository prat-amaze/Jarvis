"""State shared between nodes. Every node reads some keys and returns the ones it fills in."""
from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class JarvisState(TypedDict, total=False):
    transcript: str  # The transcript from speech-to-text.
    history: list  # The previous finished task's messages, for the router.
    route: str  # The route the router node picked.
    selection: str  # Text highlighted in the focused window, empty if none.
    system_prompt: str  # The system prompt the agent ran with.
    messages: Annotated[list, add_messages]  # The conversation for the task in progress.
    model_turns: int  # Model calls spent on the turn in progress.
    session_active: bool  # True while an act session is paused, awaiting a resume.
    output: str  # The act loop's answer, or its clarifying question.
    tool_resolutions: dict  # Per tool_call_id: True, False, an answer, or None.
    clarifying_transcript: str  # A resumed answer to act's clarifying question.
    approval_response: bool  # Approval/rejection hotkey answer for a pending tool call.
    awaiting: str  # "clarification" or "approval", when act is paused.
    final_text: str  # Final text to paste at the cursor.
