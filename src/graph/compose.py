"""The compose node: writes the text the instruction asks for."""
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from config import settings
from graph.state import JarvisState
from service.index import build_memory_context

MODEL = "gemini-3.5-flash"

llm = ChatGoogleGenerativeAI(model=MODEL, api_key=settings.gemini_api_key)

SYSTEM_PROMPT = """You are an Voice AI assistant, you write text for the user in their own voice.

Output only the finished text. No preamble, no explanation, no quotes around it, no markdown code fences.

The instruction says what to write. When a selection is given, it is the source material: work from it and keep what still fits, rather than starting over. When there is no selection, write from scratch.

Use the context only where it is relevant, and never refer to it or say where the facts came from. Never invent a fact, metric, date, name, or link that is not in the instruction, the selection, or the context.
"""


def _retrieval_query(transcript: str, selection: str) -> str:
    """The query memory is searched with: the selected text and the instruction."""
    return f"{selection}\n{transcript}".strip()


def _build_prompt(transcript: str, selection: str) -> str:
    """Lays out the working text: context, then the material, then the instruction."""
    parts = []

    context = build_memory_context(_retrieval_query(transcript, selection))
    if context:
        parts.append(f"Context:\n{context}")

    if selection:
        parts.append(f"Selected text:\n{selection}")

    parts.append(f"Instruction:\n{transcript}")
    return "\n\n".join(parts)


def compose(state: JarvisState) -> JarvisState:
    """Writes the text and hands it to the paste node through final_text."""
    transcript = state.get("transcript", "")
    if not transcript:
        return {}

    selection = state.get("selection") or ""
    context_layer= _build_prompt(transcript, selection)
    response = llm.invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content= context_layer),
        ]
    )
    text = response.text.strip()
    if not text:
        return {}
    return {"final_text": text, "context_layer": context_layer}


if __name__ == "__main__":
    import sys

    transcript = " ".join(sys.argv[1:]) or "write a short intro about my Sherlock project"
    try:
        selection = input("Selected text (empty to skip): ").strip()
    except EOFError:
        selection = ""

    state = {"transcript": transcript}
    if selection:
        state["selection"] = selection

    print()
    print(compose(state).get("final_text", ""))
