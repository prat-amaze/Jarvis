"""The act node: a tool-using agent that performs the task, writes it, or speaks it."""
import keyboard
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
# from langchain_cloudflare import ChatCloudflareWorkersAI

from config import settings
from graph.filesystem_tools import (
    close_app, create_file, edit_file, find_files, open_app, read_file, write_file,
)
from graph.memory_tools import load_memory_prefix, read_memory
from graph.state import JarvisState
from graph.system_tools import (
    lock_screen, mute_volume, set_volume, shutdown_pc, sleep_pc, take_screenshot,
)
from graph.web_search_tools import web_search
from service.hotkey import cancel
from service.tts import speak

MODEL = "gemini-3.5-flash-lite"
# MODEL = "@cf/qwen/qwen3.8-27b"

# Soft budget before the nudge tells the model to wrap up.
TOOL_TURNS = 5

# Hard cap on model turns.
MAX_TURNS = 10

# Tool names that must not run until the approval hotkey confirms them.
IRREVERSIBLE_TOOLS: list[str] = [
    "close_app", "edit_file", "write_file",
    "lock_screen", "sleep_pc", "shutdown_pc", "take_screenshot",
]

SYSTEM_PROMPT = """You are Jarvis, a voice AI assistant. Most of what reaches you here needs a tool, but not everything does: a greeting, thanks, or plain chit-chat just gets a natural reply, no tool call needed.

When the task does need a tool, use the ones you have. You can open or close an app, find a file by name, read, create, edit, or overwrite a text file, and control the machine directly: lock the screen, adjust or mute volume, sleep, shut down, or take a screenshot. When the instruction asks for one of these, call the matching tool and wait for its result before confirming. Do not reply that something is done without calling the tool that does it.

To open, read, edit, or overwrite a file, you need its exact path. If you don't already have it, call find_files with a narrow queries first to locate it rather than guessing a path. If the file name itself is unclear or could mean more than one thing, you must call ask_clarifying_question instead of guessing which file was meant as user give voice inputs and the transcript recieved might be wrong at times.

Call read_memory when you need a fact about the user, with keys copied from the index.

Call web_search when you need a fact from the internet that you don't already know or isn't in memory. It takes several seconds to come back, so don't call it for something you can already answer.

When something required to finish is missing or ambiguous, and you cannot reasonably guess it, call ask_clarifying_question with a short, natural question. Do this only when you truly cannot proceed without the answer.
"""

# Appended to the system prompt depending on the route.
COMPOSE_SUFFIX = """When you are ready to give your final answer, output only the finished text. No preamble, no explanation, no quotes around it, no markdown code fences.

The instruction says what to write. When a selection is given, it is the source material: work from it and keep what still fits, rather than starting over. When there is no selection, write from scratch.

The finished text is itself the final answer: it gets typed where the user is working, so return it directly. Do not call create_file or write_file to save it unless the instruction explicitly asks you to save or write it to a file. If you do save a file for an explicit ask like that, the final answer is still the text you wrote, not a confirmation that you saved it.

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


# ---------------------------------------------------------------- leaf: cancellation

class TaskCancelled(Exception):
    """Raised when Esc interrupts a model turn or a tool call mid-run."""


def cancelled_state_patch() -> dict:
    """The update_state() patch that abandons the current task and records the stop.

    Clears everything a paused or running session could have left set, so the next
    fresh task is not mistaken for a continuation of this one.
    """
    return {
        "session_active": False,
        "awaiting": None,
        "tool_resolutions": {},
        "clarifying_transcript": None,
        "approval_response": None,
        "messages": [HumanMessage(content="user stopped the task")],
    }


# ---------------------------------------------------------------- leaf: tools and model

@tool
def ask_clarifying_question(question: str) -> str:
    """Ask the user a clarifying question instead of guessing.

    question: a short, natural question. The user hears it, not reads it, so
    phrase it the way you would say it out loud.
    """
    return question


TOOLS = [
    read_memory, ask_clarifying_question,
    open_app, find_files, read_file, close_app, edit_file, create_file, write_file,
    lock_screen, mute_volume, set_volume, sleep_pc, shutdown_pc, take_screenshot,
    web_search,
]

# Same config on every turn, so the cached prefix never changes.
llm = ChatGoogleGenerativeAI(
    model=MODEL,
    api_key=settings.gemini_api_key,
    thinking_level="high",
    timeout=120, max_retries=1,
)
# llm = ChatCloudflareWorkersAI(
#     model=MODEL,
#     account_id=settings.cf_account_id,
#     api_token=settings.cf_api_token,
#     model_kwargs={"reasoning_effort": "xhigh"},
# )
model_with_tools = llm.bind_tools(TOOLS)  # Tools stay bound every turn, same reason.

# Seconds between keystrokes when typing a compose-routed answer live.
TYPE_DELAY_SECONDS = 0.005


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
    """Streams one model turn, typing a compose-routed text turn live as it streams.

    Returns (mode, response, typed): mode is "tool" or "text", response is the
    merged chunk with the same shape as an invoke() response, typed is True if
    the text was already typed live as it streamed — the only case that
    happens is a compose-routed text turn.
    """
    mode = None
    typed = False
    merged = None
    for chunk in model.stream(messages):
        if cancel.was_pressed():
            raise TaskCancelled()

        merged = chunk if merged is None else merged + chunk

        if mode is None:
            if chunk.tool_calls:
                mode = "tool"
            elif chunk.text:
                mode = "text"

        if mode == "text" and chunk.text and route == "compose":
            keyboard.write(chunk.text, delay=TYPE_DELAY_SECONDS)
            typed = True

    return mode, merged, typed


# ---------------------------------------------------------------- leaf: resolutions

def build_resolutions(tool_calls: list[dict]) -> dict:
    """One entry per tool call: True if safe to run now, None if it needs a human answer first."""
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


def _speak_unless_typed(output, typed: bool) -> None:
    """Speaks the output once, unless it was already delivered by typing it live.

    A pause (clarification or approval) is never typed, so it is always
    spoken here, on any route — it is a system interrupt, not text meant for
    whatever document is open.
    """
    if output and not typed:
        speak(output)


# ---------------------------------------------------------------- leaf: tool execution

TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


def run_tool_call(call: dict, resolution, tools_by_name: dict) -> ToolMessage:
    """The ToolMessage for one resolved tool call: rejected, answered, or actually run."""
    if resolution is False:
        content = f"The user rejected running {call['name']}. It did not run."
    elif call["name"] == "ask_clarifying_question":
        content = resolution
    else:
        content = tools_by_name[call["name"]].invoke(call["args"])
    return ToolMessage(content=str(content), tool_call_id=call["id"])


# ---------------------------------------------------------------- dependent: node

def act(state: JarvisState) -> JarvisState:
    """Takes one step: resolves a pending human answer, or runs an ordinary model turn."""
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
            # Another call still needs a human answer.
            output, awaiting = _awaiting_for(next_pending)
            result["output"] = output
            result["awaiting"] = awaiting
            result["session_active"] = True
        else:
            result["awaiting"] = None  # Nothing left to ask.
        _speak_unless_typed(result.get("output"), typed=False)  # Resuming never types anything.
        return result

    transcript = state.get("transcript", "")
    if not transcript:
        return {}

    turns = state.get("model_turns", 0)

    # turns == 0 means a new task: main.py resets it there, never on a resume.
    opening = []
    if turns == 0:
        human = HumanMessage(content=build_human_message(transcript, state.get("selection") or ""))
        if messages:
            # The thread already has a system message from an earlier task.
            # Cloudflare Workers AI rejects a second one mid-conversation.
            opening = [human]
        else:
            opening = [SystemMessage(content=build_system_message(route)), human]

    # Past the budget: restate the instruction and tell the model to wrap up.
    nudge = []
    if turns >= TOOL_TURNS:
        nudge = [HumanMessage(content=f"{NUDGE}\n\n{build_human_message(transcript, state.get('selection') or '')}")]

    # At the hard cap, answer with no tools bound.
    model = llm if turns + 1 >= MAX_TURNS else model_with_tools
    mode, response, typed = stream_act(model, messages + opening + nudge, route)

    result = {"messages": opening + nudge + [response], "model_turns": turns + 1}

    if mode == "tool":
        resolutions = build_resolutions(response.tool_calls)
        result["tool_resolutions"] = resolutions

        pending_call = first_unresolved(resolutions, response.tool_calls)
        if pending_call is not None:
            # Needs a human answer before it can run.
            output, awaiting = _awaiting_for(pending_call)
            result["output"] = output
            result["awaiting"] = awaiting
            result["session_active"] = True
        else:
            result["awaiting"] = None  # Every call is safe to run.

    elif mode == "text":
        result["output"] = response.text
        result["session_active"] = False
        if route == "compose":
            # Already typed live; kept only as a record.
            result["final_text"] = response.text

    _speak_unless_typed(result.get("output"), typed)
    return result


# ---------------------------------------------------------------- dependent: tool node

def act_tools(state: JarvisState) -> JarvisState:
    """Runs every resolved call from the last turn, and clears resolutions for the next one."""
    messages = state.get("messages") or []
    last = messages[-1]
    resolutions = state.get("tool_resolutions", {})

    tool_messages = []
    for call in last.tool_calls:
        if cancel.was_pressed():
            raise TaskCancelled()
        tool_messages.append(run_tool_call(call, resolutions.get(call["id"]), TOOLS_BY_NAME))

    return {"messages": tool_messages, "tool_resolutions": {}}


# ---------------------------------------------------------------- dependent: routing

def should_continue_act(state: JarvisState) -> str:
    """Ends on a pause or a finished answer, else sends a resolved turn to act_tools."""
    if state.get("awaiting"):
        return "end"

    messages = state.get("messages") or []
    if not messages:
        return "end"

    last = messages[-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return "end"
