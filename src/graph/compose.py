"""The compose node: writes the text the instruction asks for."""
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import ToolNode

from config import settings
from graph.memory_tools import load_memory_prefix, read_memory
from graph.state import JarvisState

MODEL = "gemini-3.6-flash"

# How many model turns compose may spend reading memory before it is told to
# answer. Stated in the system prompt, and enforced by the nudge below.
TOOL_TURNS = 2

# A hard stop. The nudge is a request, not a constraint, so a model that ignores
# it would otherwise loop forever.
MAX_TURNS = 6

TOOLS = [read_memory]


# Compose writes text, it does not reason hard about it. The thinking level is
# part of the request config, and it is the same on every turn, so it does not
# disturb the cached prefix.
llm = ChatGoogleGenerativeAI(
    model=MODEL,
    api_key=settings.gemini_api_key,
    thinking_level="minimal",
    timeout=120, max_retries=1
)
# Every turn runs with the tools bound, so the cached prefix never changes. The
# nudge below is what ends the reading, not the binding.
model_with_tools = llm.bind_tools(TOOLS)
tool_node = ToolNode(TOOLS)

# Where the tuned prompt from the enhancer is written, and where compose reads it from.
PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
COMPOSE_PROMPT_FILE = PROMPTS_DIR / "compose.txt"

BUDGET = (
    f"You may call read_memory on at most {TOOL_TURNS} turns. "
    "Once you have, answer with what you already have."
)

NUDGE = (
    "You have used your memory reads. Answer now with what you have, "
    "and do not call read_memory again."
)

SYSTEM_PROMPT = """You are an Voice AI assistant, you write text for the user in their own voice.

Output only the finished text. No preamble, no explanation, no quotes around it, no markdown code fences.

The instruction says what to write. When a selection is given, it is the source material: work from it and keep what still fits, rather than starting over. When there is no selection, write from scratch.

Use what you know about the user only where it is relevant, and never refer to it or say where the facts came from. Never invent a fact, metric, date, name, or link that is not in the instruction, the selection, or what you have read.
"""


# ---------------------------------------------------------------- leaf: prompts

def load_system_prompt() -> str:
    """The prompt compose writes with: the tuned one on disk if there is one, else the inline default."""
    if COMPOSE_PROMPT_FILE.exists():
        tuned = COMPOSE_PROMPT_FILE.read_text(encoding="utf-8").strip()
        if tuned:
            return tuned
    return SYSTEM_PROMPT


def build_system_message() -> str:
    """The system prompt, the memory read budget, and the memory that is always in context."""
    parts = [load_system_prompt(), BUDGET]
    prefix = load_memory_prefix()
    if prefix:
        parts.append(prefix)
    return "\n\n".join(parts)


def build_human_message(transcript: str, selection: str) -> str:
    """The turn itself: the selected text, when there is one, then the instruction."""
    parts = []
    if selection:
        parts.append(f"Selected text:\n{selection}")
    parts.append(f"Instruction:\n{transcript}")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- dependent: node

def compose(state: JarvisState) -> JarvisState:
    """Takes one model turn: either the finished text, or a request to read memory.

    On the first turn it lays down the system prompt and the instruction. After
    that the turn is already in messages, so this only adds the model's reply.
    """
    transcript = state.get("transcript", "")
    if not transcript:
        return {}

    messages = state.get("messages") or []
    opening = []
    if not messages:
        opening = [
            SystemMessage(content=build_system_message()),
            HumanMessage(content=build_human_message(transcript, state.get("selection") or "")),
        ]
        messages = opening

    turns = state.get("model_turns", 0)

    # Past the budget, restate the instruction and tell the model to answer. The
    # instruction goes back in because by now it is several turns up the history,
    # behind the tool results.
    nudge = []
    if turns >= TOOL_TURNS:
        nudge = [HumanMessage(content=f"{NUDGE}\n\n{build_human_message(transcript, state.get('selection') or '')}")]

    # Safety path: the model ignored the nudge for long enough to reach the hard
    # cap, so this last turn answers with no tools bound. It costs a cache miss,
    # but it guarantees the turn ends in text instead of an unanswered tool call.
    model = llm if turns + 1 >= MAX_TURNS else model_with_tools
    response = model.invoke(messages + nudge)

    # The opening messages ride along on the first turn, so the turns after it
    # see the system prompt and the instruction too.
    return {"messages": opening + nudge + [response], "model_turns": turns + 1}


# ---------------------------------------------------------------- dependent: router

def should_continue(state: JarvisState) -> str:
    """Sends the turn to the tools while the model is still asking, else to paste."""
    messages = state.get("messages") or []
    if not messages:
        return "end"

    last = messages[-1]
    asking = bool(getattr(last, "tool_calls", None))
    turns = state.get("model_turns", 0)

    # The budget is soft, so a model that ignores the nudge is stopped here.
    if asking and turns < MAX_TURNS:
        return "tools"
    return "end"


def final_text(state: JarvisState) -> str:
    """The text to paste: the model's answer, read off the last message."""
    messages = state.get("messages") or []
    if not messages:
        return ""
    return getattr(messages[-1], "text", "").strip()


def finish(state: JarvisState) -> JarvisState:
    """The finished text, ready for the paste node."""
    return {"final_text": final_text(state)}


if __name__ == "__main__":
    import sys

    from langgraph.graph import END, START, StateGraph

    from graph.paste import paste

    # A throwaway graph for running compose on its own. graph.py wires the real
    # one, with the router in front of it.
    builder = StateGraph(JarvisState)
    builder.add_node("compose", compose)
    builder.add_node("memory_tools", tool_node)
    builder.add_edge(START, "compose")
    builder.add_conditional_edges("compose", should_continue, {"tools": "memory_tools", "end": END})
    builder.add_edge("memory_tools", "compose")
    app = builder.compile()

    transcript = " ".join(sys.argv[1:]) or "write a cold linkedin message template to startup founders. Include my Sherlock work"
    try:
        selection = input("Selected text (empty to skip): ").strip()
    except EOFError:
        selection = ""

    state: JarvisState = {"transcript": transcript}
    if selection:
        state["selection"] = selection

    result = app.invoke(state)

    print()
    for message in result["messages"]:
        for call in getattr(message, "tool_calls", []):
            print(f"  tool call: {call['name']} {call['args']}")

    text = final_text(result)
    print()
    print(text)
    paste({"final_text": text})

