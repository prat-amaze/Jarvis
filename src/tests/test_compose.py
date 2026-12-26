"""Tests for the compose node and the graph wiring that routes to it."""

import pytest

import graph.compose as compose_module
import graph.paste as paste_module
from graph.compose import compose
from graph.graph import build_graph


class FakeResponse:
    def __init__(self, text):
        self.text = text


class FakeLLM:
    """Stands in for the Gemini client, recording the prompt it was given."""

    def __init__(self, text="COMPOSED TEXT"):
        self.text = text
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return FakeResponse(self.text)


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
def fake_llm(monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr(compose_module, "llm", llm)
    return llm


@pytest.fixture
def fake_router(monkeypatch):
    import graph.router as router_module

    client = FakeRouterClient("compose")
    monkeypatch.setattr(router_module, "client", client)
    return client


def test_compose_returns_the_generated_text(fake_llm):
    assert compose({"transcript": "write an email"}) == {"final_text": "COMPOSED TEXT"}


def test_compose_ignores_an_empty_transcript(fake_llm):
    assert compose({"transcript": ""}) == {}
    assert fake_llm.calls == []


def test_compose_ignores_a_missing_transcript(fake_llm):
    assert compose({}) == {}
    assert fake_llm.calls == []


def test_compose_skips_the_model_when_the_output_is_empty(monkeypatch):
    monkeypatch.setattr(compose_module, "llm", FakeLLM(text="   "))
    assert compose({"transcript": "write an email"}) == {}


def test_compose_passes_the_transcript_as_the_instruction(fake_llm):
    compose({"transcript": "write an email to my manager"})
    prompt = fake_llm.calls[0][1].content
    assert "Instruction:\nwrite an email to my manager" in prompt


def test_compose_includes_the_selection_when_there_is_one(fake_llm):
    compose({"transcript": "make it shorter", "selection": "the long original text"})
    prompt = fake_llm.calls[0][1].content
    assert "Selected text:\nthe long original text" in prompt


def test_compose_omits_the_selection_block_when_there_is_none(fake_llm):
    compose({"transcript": "write an email", "selection": ""})
    prompt = fake_llm.calls[0][1].content
    assert "Selected text:" not in prompt


def test_compose_omits_the_selection_block_when_the_key_is_missing(fake_llm):
    compose({"transcript": "write an email"})
    prompt = fake_llm.calls[0][1].content
    assert "Selected text:" not in prompt


def test_compose_searches_memory_with_the_selection_and_the_transcript(fake_llm, monkeypatch):
    queries = []

    def fake_context(query, root=None):
        queries.append(query)
        return "CONTEXT"

    monkeypatch.setattr(compose_module, "build_memory_context", fake_context)
    compose({"transcript": "write an email", "selection": "the old text"})

    assert queries == ["the old text\nwrite an email"]


def test_compose_includes_the_memory_context(fake_llm, monkeypatch):
    monkeypatch.setattr(compose_module, "build_memory_context", lambda query, root=None: "CONTEXT")
    compose({"transcript": "write an email"})
    assert "Context:\nCONTEXT" in fake_llm.calls[0][1].content


def test_compose_leaves_out_the_context_when_there_is_none(fake_llm, monkeypatch):
    monkeypatch.setattr(compose_module, "build_memory_context", lambda query, root=None: "")
    compose({"transcript": "write an email"})
    assert "Context:" not in fake_llm.calls[0][1].content


def test_paste_prefers_final_text_over_the_transcript(fake_clipboard):
    paste_module.paste({"transcript": "the instruction", "final_text": "the composed text"})
    assert fake_clipboard.copied == ["the composed text"]


def test_paste_falls_back_to_the_transcript(fake_clipboard):
    paste_module.paste({"transcript": "the instruction"})
    assert fake_clipboard.copied == ["the instruction"]


def test_graph_routes_compose_through_the_compose_node(fake_router, fake_llm, fake_clipboard):
    app = build_graph()
    result = app.invoke({"transcript": "write an email", "selection": "old text"})

    assert result["route"] == "compose"
    assert result["final_text"] == "COMPOSED TEXT"
    assert fake_clipboard.copied == ["COMPOSED TEXT"]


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
