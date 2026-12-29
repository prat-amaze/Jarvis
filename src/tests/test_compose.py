"""Tests for the compose node and the graph wiring that routes to it."""

import pytest
from langchain_core.messages import AIMessage

import graph.compose as compose_module
import graph.paste as paste_module
from graph.compose import compose
from graph.graph import build_graph


class FakeLLM:
    """Stands in for the Gemini client, recording the prompt it was given.

    Returns a script of messages so a turn can ask for memory before it answers.
    stream() yields each scripted message as a single complete chunk: compose
    only ever calls stream() now, and a fake that answers in one piece exercises
    the same branching stream_and_type does on a real, many-chunk response.
    """

    def __init__(self, script=None, text="COMPOSED TEXT"):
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


@pytest.fixture(autouse=True)
def fake_keyboard(monkeypatch):
    """Stubs keyboard.write so a text turn never sends a real keystroke.

    compose() now types a text answer live, through compose_module.keyboard.
    Autouse because every test in this file reaches that path one way or
    another, not only the ones using the fake_llm fixture.
    """
    typed = []
    monkeypatch.setattr(compose_module.keyboard, "write", lambda text, **kwargs: typed.append(text))
    return typed


@pytest.fixture
def fake_llm(monkeypatch):
    """Replaces the model the compose node calls with one that records its prompts."""
    llm = FakeLLM()
    monkeypatch.setattr(compose_module, "model_with_tools", llm)
    monkeypatch.setattr(compose_module, "llm", llm)
    return llm


@pytest.fixture
def fake_router(monkeypatch):
    import graph.router as router_module

    client = FakeRouterClient("compose")
    monkeypatch.setattr(router_module, "client", client)
    return client


def _messages(state):
    return state.get("messages", [])


def test_compose_returns_the_generated_text(fake_llm, fake_keyboard):
    state = compose({"transcript": "write an email"})
    assert state["final_text"] == "COMPOSED TEXT"
    assert _messages(state)[-1].text == "COMPOSED TEXT"
    assert fake_keyboard == ["COMPOSED TEXT"]


def test_compose_ignores_an_empty_transcript(fake_llm):
    assert compose({"transcript": ""}) == {}
    assert fake_llm.calls == []


def test_compose_ignores_a_missing_transcript(fake_llm):
    assert compose({}) == {}
    assert fake_llm.calls == []


def test_compose_passes_the_transcript_as_the_instruction(fake_llm):
    compose({"transcript": "write an email to my manager"})
    assert "Instruction:\nwrite an email to my manager" in fake_llm.calls[0][1].content


def test_compose_includes_the_selection_when_there_is_one(fake_llm):
    compose({"transcript": "make it shorter", "selection": "the long original text"})
    assert "Selected text:\nthe long original text" in fake_llm.calls[0][1].content


def test_compose_omits_the_selection_block_when_there_is_none(fake_llm):
    compose({"transcript": "write an email", "selection": ""})
    assert "Selected text:" not in fake_llm.calls[0][1].content


def test_compose_puts_the_memory_prefix_in_the_system_message(fake_llm):
    compose({"transcript": "write an email"})
    system = fake_llm.calls[0][0].content
    assert "## Memory index" in system
    assert "read_memory on at most" in system


def test_compose_records_the_model_turn(fake_llm):
    state = compose({"transcript": "write an email"})
    assert state["model_turns"] == 1


def test_compose_sends_a_nudge_once_the_budget_is_spent(monkeypatch):
    from langchain_core.messages import ToolMessage
    from langgraph.graph.message import add_messages

    from graph.compose import should_continue

    llm = FakeLLM(script=[_tool_call(call_id="call-1"), _tool_call(call_id="call-2"), AIMessage(content="ANSWER")])
    monkeypatch.setattr(compose_module, "model_with_tools", llm)
    monkeypatch.setattr(compose_module, "llm", llm)

    state = {"transcript": "write an email"}
    for call_id in ("call-1", "call-2"):
        state = {**state, **compose(state)}
        if should_continue(state) != "tools":
            break
        tool_result = ToolMessage(content="TOOL RESULT", tool_call_id=call_id)
        state = {**state, "messages": add_messages(state["messages"], [tool_result])}
    else:
        state = {**state, **compose(state)}

    nudges = [m for m in _messages(state) if m.type == "human"]
    assert any("do not call read_memory again" in m.content for m in nudges)
    # The nudge restates the instruction, which by then is behind the tool results.
    assert any("Instruction:\nwrite an email" in m.content for m in nudges)


def test_should_continue_goes_to_the_tools_while_the_model_asks(monkeypatch):
    from graph.compose import should_continue

    llm = FakeLLM(script=[_tool_call()])
    monkeypatch.setattr(compose_module, "model_with_tools", llm)
    monkeypatch.setattr(compose_module, "llm", llm)

    state = compose({"transcript": "write an email"})
    assert should_continue(state) == "tools"


def test_should_continue_stops_when_the_model_answers(fake_llm):
    from graph.compose import should_continue

    state = compose({"transcript": "write an email"})
    assert should_continue(state) == "end"


def test_paste_prefers_final_text_over_the_transcript(fake_clipboard):
    paste_module.paste({"transcript": "the instruction", "final_text": "the composed text"})
    assert fake_clipboard.copied == ["the composed text"]


def test_paste_falls_back_to_the_transcript(fake_clipboard):
    paste_module.paste({"transcript": "the instruction"})
    assert fake_clipboard.copied == ["the instruction"]


def test_graph_routes_compose_through_the_compose_node(fake_router, fake_llm, fake_clipboard, fake_keyboard):
    app = build_graph()
    result = app.invoke({"transcript": "write an email", "selection": "old text"})

    assert result["route"] == "compose"
    assert result["final_text"] == "COMPOSED TEXT"
    assert fake_keyboard == ["COMPOSED TEXT"]
    assert fake_clipboard.copied == []  # compose types live now, it never touches the clipboard


def test_graph_pastes_the_transcript_on_dictation(fake_router, fake_clipboard, monkeypatch):
    import graph.router as router_module

    monkeypatch.setattr(router_module, "client", FakeRouterClient("dictation"))

    app = build_graph()
    result = app.invoke({"transcript": "the deployment finished", "selection": ""})

    assert result["route"] == "dictation"
    assert "final_text" not in result
    assert fake_clipboard.copied == ["the deployment finished"]


def test_graph_sends_act_to_paste(fake_router, fake_clipboard, monkeypatch):
    import graph.router as router_module

    monkeypatch.setattr(router_module, "client", FakeRouterClient("act"))

    app = build_graph()
    result = app.invoke({"transcript": "open my email", "selection": ""})

    assert result["route"] == "act"
    assert fake_clipboard.copied == ["open my email"]
