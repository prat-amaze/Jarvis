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
    "compose": "The user wants text written for them, a draft, reply, email, message or paragraph, or an answer that needs nothing from the machine.",
    "act": "The task can be normal chit chat or might need a tool: open a file or app, run a command, search the web, or look something up in memory.",
}

FEW_SHOT = """Classify the utterance into one route.

"the deployment finished successfully so we can tell the team" -> dictation
"i think we should probably go with postgres instead of mysql" -> dictation
"thanks for doing that earlier" -> dictation

"draft a cold linkedin message to the founder of this startup" -> compose
"write an email to my manager asking for two more days" -> compose
"rewrite this paragraph to sound more concise" -> compose
"what's the difference between rust and go for backend work" -> compose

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


def _render_history(history: list[dict]) -> str:
    """Renders the last few turns so the model can place the utterance.

    The window is deliberately short. The router only needs enough context to
    tell an elliptical follow-up apart, not the session. The executor keeps the
    long history.
    """
    lines = []
    for turn in history[-settings.router_history_turns:]:
        role = turn.get("role", "user")
        text = turn.get("text", "")
        if text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines)


def router(state: JarvisState) -> JarvisState:
    """Picks what to do with the transcript."""
    if state.get("session_active"):
        # An open act session owns the transcript. Routing it again would classify
        # follow-ups like "anthropic" as dictation.
        return {"route": "act"}

    parts = [FEW_SHOT]
    history = _render_history(state.get("history", []))
    if history:
        parts.append(f"Recent turns:\n{history}")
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
