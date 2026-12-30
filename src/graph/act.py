"""The act node: a tool-using agent that performs the task, writes it, or speaks it."""
import keyboard
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

from config import settings
from graph.memory_tools import load_memory_prefix, read_memory
from graph.state import JarvisState
from service.tts import speak

MODEL = "gemini-3.5-flash-lite"

# Soft budget before the nudge tells the model to wrap up. Mirrors compose's
# TOOL_TURNS, but act's tool use is open-ended, so this is a general "you've
# had a while" nudge, not "you've used your reads."
TOOL_TURNS = 5

# A hard stop. The nudge is a request, not a constraint, so a model that
# ignores it would otherwise loop forever.
MAX_TURNS = 10

# Tool names that must not run until the approval hotkey confirms them. Empty
# for now: read_memory is a read, and ask_clarifying_question never touches
# anything outside the conversation, so neither needs approval.
IRREVERSIBLE_TOOLS: list[str] = []

SYSTEM_PROMPT = """You are Jarvis, a voice AI assistant. Most of what reaches you here needs a tool, but not everything does: a greeting, thanks, or plain chit-chat just gets a natural reply, no tool call needed.

When the task does need a tool, use the ones you have. Call read_memory when you need a fact about the user, with keys copied from the index.

When something required to finish is missing or ambiguous, and you cannot reasonably guess it, call ask_clarifying_question with a short, natural question. Do this only when you truly cannot proceed without the answer.
"""

# Appended once the model is ready to give its final answer. Which one is
# picked depends on the route: compose is a piece of writing that gets typed
# out verbatim, act is a spoken reply.
COMPOSE_SUFFIX = """When you are ready to give your final answer, output only the finished text. No preamble, no explanation, no quotes around it, no markdown code fences.

The instruction says what to write. When a selection is given, it is the source material: work from it and keep what still fits, rather than starting over. When there is no selection, write from scratch.

Use what you know about the user only where it is relevant, and never refer to it or say where the facts came from. Never invent a fact, metric, date, name, or link that is not in the instruction, the selection, or what you have read.

Return only what the instruction asks for. Do not add a notes section, alternatives, or any other extra content unless the instruction explicitly asks for it. When notes are asked for, they are for what the user still needs to do or decide, such as filling in a placeholder or picking a detail about the recipient, never a description or justification of your own writing choices.
"""

ACT_SUFFIX = """When you are ready to give your final answer, reply with plain text: the result, a short confirmation, or just a natural response. This text is spoken aloud, not typed, so write it the way you would say it out loud. No markdown, no bullet points, no code fences.
"""

BUDGET = (
    f"You have about {TOOL_TURNS} turns to use tools before you should act or ask. "
    "After that, finish with what you have."
)

NUDGE = (
    "You're past your turn budget. Either finish the task now with what you have, "
    "or call ask_clarifying_question if there's something you truly cannot proceed without."
)


# ---------------------------------------------------------------- leaf: tools and model

@tool
def ask_clarifying_question(question: str) -> str:
    """Ask the user a clarifying question instead of guessing.

    question: a short, natural question. The user hears it, not reads it, so
    phrase it the way you would say it out loud.
    """
    return question


TOOLS = [read_memory, ask_clarifying_question]

# Act reasons over tool results and decides next steps, it does not just write
# text. The thinking level is part of the request config, and it is the same
# on every turn, so it does not disturb the cached prefix.
llm = ChatGoogleGenerativeAI(
    model=MODEL,
    api_key=settings.gemini_api_key,
    thinking_level="minimal",
    timeout=120, max_retries=1,
)
# Every turn runs with the tools bound, so the cached prefix never changes.
model_with_tools = llm.bind_tools(TOOLS)

# Seconds between keystrokes when typing a compose-routed answer live. Without
# this, a whole chunk lands at once and the gap before the next one reads as
# a stutter; this paces it character by character instead.
TYPE_DELAY_SECONDS = 0.8


# ---------------------------------------------------------------- leaf: prompts

def build_system_message(route: str) -> str:
    """The system prompt, the route's finishing instructions, the turn budget, and
    the memory that is always in context."""
    suffix = COMPOSE_SUFFIX if route == "compose" else ACT_SUFFIX
    parts = [SYSTEM_PROMPT, suffix, BUDGET]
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


# ---------------------------------------------------------------- leaf: streaming

def stream_act(model, messages, route: str):
    """Streams one model turn, same tool-vs-text split compose used to use.

    A compose-routed text turn is typed live, chunk by chunk, same as compose
    always did: by the time it stops streaming the answer is already at the
    cursor. An act-routed one only accumulates here: Deepgram's TTS call
    takes one complete string and returns complete audio, it does not take a
    stream of partial text, so speaking happens once, after this returns,
    not chunk by chunk inside this loop.

    Returns (mode, response). mode is "tool" or "text". response is the merged
    chunk, shaped the same way invoke() response would be, so the caller can
    still read .tool_calls or .text off it.
    """
    mode = None
    merged = None
    for chunk in model.stream(messages):
        merged = chunk if merged is None else merged + chunk

        if mode is None:
            if chunk.tool_calls:
                mode = "tool"
            elif chunk.text:
                mode = "text"

        if mode == "text" and chunk.text and route == "compose":
            keyboard.write(chunk.text, delay=TYPE_DELAY_SECONDS)

    return mode, merged


# ---------------------------------------------------------------- leaf: resolutions

def build_resolutions(tool_calls: list[dict]) -> dict:
    """One entry per tool call: True if it is safe to run now, else None until resolved.

    ask_clarifying_question and anything in IRREVERSIBLE_TOOLS start at None,
    since both need an answer from the user before anything runs. Everything
    else is safe and starts resolved.
    """
    resolutions = {}
    for call in tool_calls:
        needs_resolution = call["name"] == "ask_clarifying_question" or call["name"] in IRREVERSIBLE_TOOLS
        resolutions[call["id"]] = None if needs_resolution else True
    return resolutions


def first_unresolved(resolutions: dict, tool_calls: list[dict]):
    """The first tool call still waiting on an answer, in the order the model asked for them."""
    for call in tool_calls:
        if resolutions.get(call["id"]) is None:
            return call
    return None


def apply_resolution(resolutions: dict, call_id: str, value) -> dict:
    """The resolutions dict with one entry filled in. Does not touch any other entry."""
    return {**resolutions, call_id: value}


def _awaiting_for(call: dict) -> tuple[str, str]:
    """The (output text, awaiting kind) for a tool call that still needs a human answer."""
    if call["name"] == "ask_clarifying_question":
        return f"Clarification needed: {call['args']['question']}", "clarification"
    return (
        f"Approval needed for {call['name']}. "
        f"Press {settings.approval_hotkey} to approve, {settings.rejection_hotkey} to reject."
    ), "approval"


def _speak_if_act(route: str, result: dict) -> None:
    """Speaks the output, once, for the act route. compose types instead of speaking."""
    if route == "act" and result.get("output"):
        speak(result["output"])


# ---------------------------------------------------------------- leaf: tool execution

TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


def run_tool_call(call: dict, resolution, tools_by_name: dict) -> ToolMessage:
    """The ToolMessage for one resolved tool call.

    False means the user rejected it, so it never runs. ask_clarifying_question
    never actually runs either: its resolution is the spoken answer itself.
    Everything else is a resolution of True, meaning it is safe to run for real.
    """
    if resolution is False:
        content = f"The user rejected running {call['name']}. It did not run."
    elif call["name"] == "ask_clarifying_question":
        content = resolution
    else:
        content = tools_by_name[call["name"]].invoke(call["args"])
    return ToolMessage(content=str(content), tool_call_id=call["id"])


# ---------------------------------------------------------------- dependent: node

def act(state: JarvisState) -> JarvisState:
    """Takes one step: a resume merge, or a model turn.

    A resume (clarifying_transcript or approval_response present) only
    updates tool_resolutions for the pending call and checks what is still
    waiting; it never touches the model. Every other call is an ordinary
    model turn: the first one lays down the system prompt and the
    instruction, every later one just adds the model's reply.
    """
    messages = state.get("messages") or []
    route = state.get("route")

    clarifying_transcript = state.get("clarifying_transcript")
    approval_response = state.get("approval_response")

    if clarifying_transcript is not None or approval_response is not None:
        last = messages[-1]
        resolutions = state.get("tool_resolutions", {})
        pending_call = first_unresolved(resolutions, last.tool_calls)
        value = clarifying_transcript if clarifying_transcript is not None else approval_response
        resolutions = apply_resolution(resolutions, pending_call["id"], value)

        result = {
            "tool_resolutions": resolutions,
            "clarifying_transcript": None,
            "approval_response": None,
        }

        next_pending = first_unresolved(resolutions, last.tool_calls)
        if next_pending is not None:
            # Another call is still waiting on a human answer. Announce it and
            # pause again, same as the first time.
            output, awaiting = _awaiting_for(next_pending)
            result["output"] = output
            result["awaiting"] = awaiting
            result["session_active"] = True
        else:
            # Nothing left to ask. should_continue sends this on to act_tools.
            result["awaiting"] = None
        _speak_if_act(route, result)
        return result

    transcript = state.get("transcript", "")
    if not transcript:
        return {}

    opening = []
    if not messages:
        opening = [
            SystemMessage(content=build_system_message(route)),
            HumanMessage(content=build_human_message(transcript, state.get("selection") or "")),
        ]
        messages = opening

    turns = state.get("model_turns", 0)

    # Past the budget, restate the instruction and tell the model to wrap up.
    # The instruction goes back in because by now it is several turns up the
    # history, behind the tool results.
    nudge = []
    if turns >= TOOL_TURNS:
        nudge = [HumanMessage(content=f"{NUDGE}\n\n{build_human_message(transcript, state.get('selection') or '')}")]

    # Safety path: the model ignored the nudge for long enough to reach the hard
    # cap, so this last turn answers with no tools bound.
    model = llm if turns + 1 >= MAX_TURNS else model_with_tools
    mode, response = stream_act(model, messages + nudge, route)

    result = {"messages": opening + nudge + [response], "model_turns": turns + 1}

    if mode == "tool":
        resolutions = build_resolutions(response.tool_calls)
        result["tool_resolutions"] = resolutions

        pending_call = first_unresolved(resolutions, response.tool_calls)
        if pending_call is not None:
            # ask_clarifying_question or an irreversible tool. Caught here,
            # not in the tool node, because neither should run until a human
            # answers: a question needs a spoken reply, an irreversible tool
            # needs the approval hotkey.
            output, awaiting = _awaiting_for(pending_call)
            result["output"] = output
            result["awaiting"] = awaiting
            result["session_active"] = True
        else:
            # Every call is already safe to run. should_continue sends this
            # turn to act_tools. 
            result["awaiting"] = None

    elif mode == "text":
        result["output"] = response.text
        result["session_active"] = False
        if route == "compose":
            # The text is already at the cursor, typed live. final_text is
            # kept only as a record of what was written, nothing reads it.
            result["final_text"] = response.text

    _speak_if_act(route, result)
    return result


# ---------------------------------------------------------------- dependent: tool node

def act_tools(state: JarvisState) -> JarvisState:
    """Runs every resolved call from the last turn, and clears resolutions for the next one."""
    messages = state.get("messages") or []
    last = messages[-1]
    resolutions = state.get("tool_resolutions", {})

    tool_messages = [
        run_tool_call(call, resolutions.get(call["id"]), TOOLS_BY_NAME)
        for call in last.tool_calls
    ]

    return {"messages": tool_messages, "tool_resolutions": {}}


# ---------------------------------------------------------------- dependent: routing

def should_continue_act(state: JarvisState) -> str:
    """Ends on a pause or a finished answer, else sends a resolved turn to act_tools.

    No turn-count check here: act() already enforces MAX_TURNS by unbinding
    the tools on the hard-cap turn, so a message with tool_calls is always
    one that is safe to run.
    """
    if state.get("awaiting"):
        return "end"

    messages = state.get("messages") or []
    if not messages:
        return "end"

    last = messages[-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return "end"
