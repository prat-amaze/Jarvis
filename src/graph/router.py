"""Picks what to do with the transcript: dictation, compose, or act."""
from google import genai

from config import settings
from graph.state import JarvisState

MODEL = "gemini-decision-1"

# Below this confidence we assume the user was just dictating.
MIN_CONFIDENCE = 0.6

ROUTE = "route"

CRITERIA = {
    "dictation": "The user is speaking a sentence to be typed out as is, no question and no task.",
    "compose": "The deliverable is a piece of writing to type out at the cursor: a draft, a reply, an edit to the selected text, a message, a paragraph. It is meant to be read where it lands, not heard.",
    "act": "Everything else: a task that needs a tool, a question to answer out loud, a greeting, or chit chat. The reply is meant to be heard, not typed.",
}

FEW_SHOT = """Classify the utterance into one route.

"the deployment finished successfully so we can tell the team" -> dictation
"i think we should probably go with postgres instead of mysql" -> dictation
"thanks for doing that earlier" -> dictation

"draft a cold linkedin message to the founder of this startup" -> compose
"write an email to my manager asking for two more days" -> compose
"rewrite this paragraph to sound more concise" -> compose

"hey jarvis, how's it going" -> act
"what's the difference between rust and go for backend work" -> act
"open my email" -> act
"search google for the latest news on ai regulation" -> act
"open the folder with my tax documents" -> act
"look up my linkedin url" -> act
"research this startup and write a custom linkedin message to the founder" -> act
"""

client = genai.Client(
    api_key=settings.gemini_api_key,
    http_options={"api_version": "v1beta"},
)


def _render_history(history: list) -> str:
    """Renders the last settings.router_history_turns messages of the previous task.

    Without this, "tighten it" right after a finished compose task reads as
    a dictation-worthy sentence on its own. Nothing is filtered out beyond
    the system prompt: a clarifying question carries its real content in
    tool_calls, not .content, so it is pulled out explicitly here rather
    than skipped as an empty turn. Its answer, like any tool result, is a
    ToolMessage, and renders the same way a normal tool result would.

    A turn can ask for more than one tool at once, so a tool-call message
    becomes one line per call rather than just the first -- otherwise a
    clarifying question asked alongside another tool call would silently
    disappear if it were not first in the list.
    """
    lines = []
    for message in history[-settings.router_history_turns:]:
        role = getattr(message, "type", "human")
        if role == "system":
            continue

        if message.content:
            lines.append(f"{role}: {message.content}")
            continue

        for call in getattr(message, "tool_calls", None) or []:
            if call["name"] == "ask_clarifying_question":
                lines.append(f"{role}: {call['args']['question']}")
            else:
                lines.append(f"{role}: called {call['name']}")
    return "\n".join(lines)


def router(state: JarvisState) -> JarvisState:
    """Picks what to do with the transcript."""
    if state.get("session_active"):
        # An open act session owns the transcript. Routing it again would classify
        # follow-ups like "anthropic" as dictation.
        return {"route": "act"}

    parts = [FEW_SHOT]
    history = _render_history(state.get("history") or [])
    if history:
        parts.append(f"Recent turns:\n{history}")
    selection = state.get("selection")
    if selection:
        parts.append(f"Selected text:\n{selection}")
    parts.append(f"Utterance: {state.get('transcript', '')}")

    result = client.decisions.create(
        model=MODEL,
        input="\n".join(parts),
        questions={
            ROUTE: {
                "type": "choice",
                "instructions": "Pick the route for the utterance.",
                "criteria": CRITERIA,
            }
        },
    )
    answer = result.answers[ROUTE]
    if answer.confidence < MIN_CONFIDENCE:
        return {"route": "dictation"}
    return {"route": answer.choice}
