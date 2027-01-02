"""Tests for the act node, its tool-resolution loop, and the graph wiring that routes to it."""

from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

import graph.act as act_module
from graph.act import (
    act,
    act_tools,
    apply_resolution,
    build_resolutions,
    first_unresolved,
    run_tool_call,
    should_continue_act,
)
from graph.graph import build_graph


class FakeLLM:
    """Stands in for the Gemini client, recording the prompt it was given.

    Returns a script of messages so a turn can ask for a tool before it
    answers. stream() yields each scripted message as a single complete
    chunk, same as compose's fake used to.
    """

    def __init__(self, script=None, text="FINAL ANSWER"):
        self.text = text
        self.script = list(script) if script else None
        self.calls = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _next(self):
        if self.script:
            return self.script.pop(0)
        return AIMessage(content=self.text)

    def invoke(self, messages):
        self.calls.append(messages)
        return self._next()

    def stream(self, messages):
        self.calls.append(messages)
        yield self._next()


def _tool_call(name="read_memory", args=None, call_id="call-1"):
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args or {"keys": ["project/sherlock"]}, "id": call_id, "type": "tool_call"}],
    )


def _ask(question="What should I do?", call_id="call-1"):
    return AIMessage(
        content="",
        tool_calls=[{"name": "ask_clarifying_question", "args": {"question": question}, "id": call_id, "type": "tool_call"}],
    )


class FakeAnswer:
    def __init__(self, choice, confidence):
        self.choice = choice
        self.confidence = confidence
        self.probabilities = {}


class FakeResult:
    def __init__(self, choice, confidence):
        self.answers = {"route": FakeAnswer(choice, confidence)}


class FakeRouterClient:
    def __init__(self, choice, confidence=0.95):
        self.choice = choice
        self.confidence = confidence
        self.decisions = self
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return FakeResult(self.choice, self.confidence)


@pytest.fixture
def fake_keyboard(monkeypatch):
    """Stubs keyboard.write so a compose-routed text turn never sends a real keystroke."""
    typed = []
    monkeypatch.setattr(act_module.keyboard, "write", lambda text, **kwargs: typed.append(text))
    return typed


@pytest.fixture
def fake_speak(monkeypatch):
    """Stubs speak so an act-routed output never makes a real Deepgram TTS call."""
    spoken = []
    monkeypatch.setattr(act_module, "speak", lambda text: spoken.append(text))
    return spoken


@pytest.fixture
def fake_llm(monkeypatch):
    """Replaces the model act() calls with one that records its prompts."""
    llm = FakeLLM()
    monkeypatch.setattr(act_module, "model_with_tools", llm)
    monkeypatch.setattr(act_module, "llm", llm)
    return llm


# ---------------------------------------------------------------- irreversible tools

def test_irreversible_tools_includes_every_destructive_filesystem_and_system_tool():
    expected = {
        "close_app", "edit_file", "write_file",
        "lock_screen", "sleep_pc", "shutdown_pc", "take_screenshot",
    }
    assert set(act_module.IRREVERSIBLE_TOOLS) == expected


# ---------------------------------------------------------------- resolutions

def test_build_resolutions_marks_safe_calls_true_and_special_calls_none():
    calls = [{"id": "c1", "name": "read_memory"}, {"id": "c2", "name": "ask_clarifying_question"}]
    assert build_resolutions(calls) == {"c1": True, "c2": None}


def test_first_unresolved_returns_the_first_none_in_order():
    calls = [{"id": "c1", "name": "read_memory"}, {"id": "c2", "name": "ask_clarifying_question"}]
    resolutions = {"c1": True, "c2": None}
    assert first_unresolved(resolutions, calls)["id"] == "c2"


def test_first_unresolved_returns_none_when_everything_is_resolved():
    calls = [{"id": "c1", "name": "read_memory"}]
    assert first_unresolved({"c1": True}, calls) is None


def test_apply_resolution_only_touches_the_given_call():
    resolutions = {"c1": True, "c2": None}
    updated = apply_resolution(resolutions, "c2", "the answer")
    assert updated == {"c1": True, "c2": "the answer"}
    assert resolutions == {"c1": True, "c2": None}  # untouched


# ---------------------------------------------------------------- act(): ordinary model turns

def test_act_ignores_an_empty_transcript(fake_llm):
    assert act({"transcript": ""}) == {}
    assert fake_llm.calls == []


def test_act_ignores_a_missing_transcript(fake_llm):
    assert act({}) == {}


def test_act_passes_the_transcript_as_the_instruction(fake_llm):
    act({"transcript": "open my email", "route": "act"})
    assert "Instruction:\nopen my email" in fake_llm.calls[0][1].content


def test_act_includes_the_selection_when_there_is_one(fake_llm):
    act({"transcript": "make it shorter", "selection": "the long original text", "route": "compose"})
    assert "Selected text:\nthe long original text" in fake_llm.calls[0][1].content


def test_act_records_the_model_turn(fake_llm):
    state = act({"transcript": "open my email", "route": "act"})
    assert state["model_turns"] == 1


def test_act_puts_the_memory_prefix_in_the_system_message(fake_llm):
    act({"transcript": "open my email", "route": "act"})
    system = fake_llm.calls[0][0].content
    assert "## Memory index" in system


# ---------------------------------------------------------------- route decides delivery

def test_compose_route_types_the_answer_live_and_sets_final_text(fake_llm, fake_keyboard, fake_speak):
    fake_llm.text = "COMPOSED TEXT"
    state = act({"transcript": "write an email", "route": "compose"})
    assert fake_keyboard == ["COMPOSED TEXT"]
    assert state["final_text"] == "COMPOSED TEXT"
    assert state["output"] == "COMPOSED TEXT"
    assert fake_speak == []  # compose types, it never speaks


def test_act_route_does_not_type_and_speaks_the_answer_instead(fake_llm, fake_keyboard, fake_speak):
    fake_llm.text = "Done, I sent the email."
    state = act({"transcript": "send the email", "route": "act"})
    assert fake_keyboard == []
    assert "final_text" not in state
    assert state["output"] == "Done, I sent the email."
    assert state["session_active"] is False
    assert fake_speak == ["Done, I sent the email."]


def test_compose_route_gets_the_writing_suffix_act_route_gets_the_spoken_suffix(fake_llm, fake_speak):
    act({"transcript": "write an email", "route": "compose"})
    assert "output only the finished text" in fake_llm.calls[0][0].content

    fake_llm.calls.clear()
    act({"transcript": "tell me the time", "route": "act"})
    assert "spoken aloud" in fake_llm.calls[0][0].content


# ---------------------------------------------------------------- pausing on a tool call

def test_act_pauses_on_a_clarifying_question(monkeypatch, fake_speak):
    llm = FakeLLM(script=[_ask("Which project?")])
    monkeypatch.setattr(act_module, "model_with_tools", llm)
    monkeypatch.setattr(act_module, "llm", llm)

    state = act({"transcript": "email the team about it", "route": "act"})
    assert state["awaiting"] == "clarification"
    assert state["session_active"] is True
    assert state["output"] == "Clarification needed: Which project?"
    assert state["tool_resolutions"] == {"call-1": None}
    assert fake_speak == ["Clarification needed: Which project?"]


def test_act_speaks_a_pause_on_the_compose_route_too(monkeypatch, fake_speak, fake_keyboard):
    """A pause is a system interrupt, not typed document text, so it is spoken on any route."""
    llm = FakeLLM(script=[_ask("Which project?")])
    monkeypatch.setattr(act_module, "model_with_tools", llm)
    monkeypatch.setattr(act_module, "llm", llm)

    state = act({"transcript": "write an email about it", "route": "compose"})
    assert state["awaiting"] == "clarification"
    assert fake_speak == ["Clarification needed: Which project?"]
    assert fake_keyboard == []  # never typed, since it isn't the final answer


def test_should_continue_act_ends_while_awaiting():
    state = {"awaiting": "clarification", "messages": [_ask()]}
    assert should_continue_act(state) == "end"


def test_should_continue_act_goes_to_tools_once_resolved():
    state = {"awaiting": None, "messages": [_tool_call()], "tool_resolutions": {"call-1": True}}
    assert should_continue_act(state) == "tools"


def test_should_continue_act_ends_on_plain_text():
    state = {"awaiting": None, "messages": [AIMessage(content="done")]}
    assert should_continue_act(state) == "end"


# ---------------------------------------------------------------- resuming a pause

def test_act_resume_fills_in_the_clarifying_answer_and_continues(fake_speak):
    state = {
        "messages": [_ask("Which project?", call_id="call-1")],
        "tool_resolutions": {"call-1": None},
        "clarifying_transcript": "the Sherlock project",
        "route": "act",
    }
    result = act(state)
    assert result["tool_resolutions"] == {"call-1": "the Sherlock project"}
    assert result["awaiting"] is None
    assert result["clarifying_transcript"] is None
    assert fake_speak == []  # nothing left to announce, so nothing is spoken


def test_act_resume_pauses_again_when_another_call_is_still_pending(fake_speak):
    state = {
        "messages": [AIMessage(content="", tool_calls=[
            {"name": "ask_clarifying_question", "args": {"question": "Q1"}, "id": "call-1", "type": "tool_call"},
            {"name": "ask_clarifying_question", "args": {"question": "Q2"}, "id": "call-2", "type": "tool_call"},
        ])],
        "tool_resolutions": {"call-1": None, "call-2": None},
        "clarifying_transcript": "answer one",
        "route": "act",
    }
    result = act(state)
    assert result["tool_resolutions"] == {"call-1": "answer one", "call-2": None}
    assert result["awaiting"] == "clarification"
    assert result["output"] == "Clarification needed: Q2"
    assert fake_speak == ["Clarification needed: Q2"]


def test_act_resume_records_an_approval_decision(monkeypatch):
    monkeypatch.setattr(act_module, "IRREVERSIBLE_TOOLS", ["delete_file"])
    state = {
        "messages": [_tool_call(name="delete_file", call_id="call-1")],
        "tool_resolutions": {"call-1": None},
        "approval_response": True,
    }
    result = act(state)
    assert result["tool_resolutions"] == {"call-1": True}
    assert result["approval_response"] is None
    assert result["awaiting"] is None


def test_act_resume_records_a_rejection(monkeypatch):
    monkeypatch.setattr(act_module, "IRREVERSIBLE_TOOLS", ["delete_file"])
    state = {
        "messages": [_tool_call(name="delete_file", call_id="call-1")],
        "tool_resolutions": {"call-1": None},
        "approval_response": False,
    }
    result = act(state)
    assert result["tool_resolutions"] == {"call-1": False}


# ---------------------------------------------------------------- tool execution

def test_run_tool_call_runs_a_safe_tool():
    tools_by_name = {"read_memory": SimpleNamespace(invoke=lambda args: "RESULT")}
    call = {"id": "c1", "name": "read_memory", "args": {"keys": []}}
    message = run_tool_call(call, True, tools_by_name)
    assert message.content == "RESULT"
    assert message.tool_call_id == "c1"


def test_run_tool_call_returns_the_clarifying_answer():
    call = {"id": "c1", "name": "ask_clarifying_question", "args": {"question": "Q"}}
    message = run_tool_call(call, "the answer", {})
    assert message.content == "the answer"


def test_run_tool_call_returns_a_rejection_notice():
    call = {"id": "c1", "name": "delete_file", "args": {}}
    message = run_tool_call(call, False, {})
    assert "rejected" in message.content.lower()


def test_act_tools_runs_every_resolved_call_and_clears_resolutions(monkeypatch):
    # read_memory is a pydantic StructuredTool, so its invoke can't be patched
    # directly; swap the whole table entry for a stand-in instead.
    monkeypatch.setitem(
        act_module.TOOLS_BY_NAME, "read_memory", SimpleNamespace(invoke=lambda args: "MEMORY RESULT")
    )
    state = {
        "messages": [_tool_call(call_id="call-1")],
        "tool_resolutions": {"call-1": True},
    }
    result = act_tools(state)
    assert result["tool_resolutions"] == {}
    assert result["messages"][0].content == "MEMORY RESULT"
    assert result["messages"][0].tool_call_id == "call-1"


# ---------------------------------------------------------------- graph wiring

def test_graph_routes_compose_through_act_and_types_live(fake_llm, fake_clipboard, fake_keyboard, fake_speak, monkeypatch):
    import graph.router as router_module

    monkeypatch.setattr(router_module, "client", FakeRouterClient("compose"))
    fake_llm.text = "COMPOSED TEXT"

    app = build_graph()
    result = app.invoke({"transcript": "write an email", "selection": "old text"}, {"configurable": {"thread_id": "test-thread"}})

    assert result["route"] == "compose"
    assert result["final_text"] == "COMPOSED TEXT"
    assert fake_keyboard == ["COMPOSED TEXT"]
    assert fake_clipboard.copied == []  # it types live, it never touches the clipboard
    assert fake_speak == []


def test_graph_routes_act_through_act_without_typing(fake_llm, fake_clipboard, fake_keyboard, fake_speak, monkeypatch):
    import graph.router as router_module

    monkeypatch.setattr(router_module, "client", FakeRouterClient("act"))
    fake_llm.text = "Done."

    app = build_graph()
    result = app.invoke({"transcript": "open my email", "selection": ""}, {"configurable": {"thread_id": "test-thread"}})

    assert result["route"] == "act"
    assert result["output"] == "Done."
    assert fake_keyboard == []
    assert fake_clipboard.copied == []
    assert fake_speak == ["Done."]


def test_graph_pastes_the_transcript_on_dictation(fake_clipboard, monkeypatch):
    import graph.router as router_module

    monkeypatch.setattr(router_module, "client", FakeRouterClient("dictation"))

    app = build_graph()
    result = app.invoke({"transcript": "the deployment finished", "selection": ""}, {"configurable": {"thread_id": "test-thread"}})

    assert result["route"] == "dictation"
    assert "final_text" not in result
    assert fake_clipboard.copied == ["the deployment finished"]
