"""Tests for the paste node and the router node."""

from graph.paste import paste
from graph.router import CRITERIA, router


class FakeAnswer:
    def __init__(self, choice, confidence, probabilities=None):
        self.choice = choice
        self.confidence = confidence
        self.probabilities = probabilities or {}


class FakeResult:
    def __init__(self, answer):
        self.answers = {"route": answer}


def _fake_client(answer, module=None):
    """Returns a decisions client that always answers with `answer`, recording calls."""
    import graph.router as router_module

    module = module or router_module

    class FakeClient:
        def __init__(self):
            self.decisions = self
            self.calls = []

        def create(self, **kwargs):
            self.calls.append(kwargs)
            return FakeResult(answer)

    client = FakeClient()
    return client


def _patch_client(monkeypatch, answer):
    import graph.router as router_module

    client = _fake_client(answer)
    monkeypatch.setattr(router_module, "client", client)
    return client


def test_paste_copies_the_transcript_and_sends_the_keystroke(fake_clipboard):
    paste({"transcript": "hello world"})
    assert fake_clipboard.copied == ["hello world"]
    assert fake_clipboard.sent == ["ctrl+v"]


def test_paste_waits_for_the_clipboard_to_settle(fake_clipboard):
    paste({"transcript": "hello"})
    assert fake_clipboard.time.slept == [0.1]


def test_paste_ignores_an_empty_transcript(fake_clipboard):
    assert paste({"transcript": ""}) == {}
    assert fake_clipboard.copied == []
    assert fake_clipboard.sent == []


def test_paste_ignores_a_missing_transcript(fake_clipboard):
    assert paste({}) == {}
    assert fake_clipboard.copied == []
    assert fake_clipboard.sent == []


def test_paste_returns_no_state(fake_clipboard):
    assert paste({"transcript": "x"}) == {}


def test_criteria_covers_every_route():
    assert set(CRITERIA) == {"dictation", "compose", "act"}
    assert all(description for description in CRITERIA.values())


def test_router_picks_the_chosen_route(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("compose", 0.95))

    assert router({"transcript": "write me an email"}) == {"route": "compose"}
    assert client.calls[0]["model"] == "gemini-decision-1"
    assert client.calls[0]["questions"]["route"]["type"] == "choice"


def test_router_passes_the_transcript_to_the_model(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("act", 0.9))

    router({"transcript": "open my email"})
    assert "open my email" in client.calls[0]["input"]


def test_router_includes_recent_turns_when_there_is_history(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("compose", 0.9))

    history = [
        {"role": "human", "text": "write an email to my cofounder"},
        {"role": "ai", "text": "Hey, just checking in on..."},
    ]
    router({"transcript": "tighten it", "history": history})

    sent = client.calls[0]["input"]
    assert "human: write an email to my cofounder" in sent
    assert "ai: Hey, just checking in on..." in sent


def test_router_omits_the_recent_turns_block_when_there_is_no_history(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("dictation", 0.9))

    router({"transcript": "the deployment finished"})
    assert "Recent turns:" not in client.calls[0]["input"]


def test_router_includes_the_selection_when_there_is_one(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("compose", 0.9))

    router({"transcript": "make it shorter", "selection": "the long original text"})
    assert "Selected text:\nthe long original text" in client.calls[0]["input"]


def test_router_omits_the_selection_block_when_there_is_none(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("compose", 0.9))

    router({"transcript": "write an email", "selection": ""})
    assert "Selected text:" not in client.calls[0]["input"]


def test_router_skips_the_model_when_a_session_is_active(monkeypatch):
    client = _fake_client(FakeAnswer("dictation", 0.99))
    import graph.router as router_module

    monkeypatch.setattr(router_module, "client", client)

    state = {"transcript": "anthropic", "session_active": True}
    assert router(state) == {"route": "act"}
    assert client.calls == []


def test_router_falls_back_to_dictation_when_unsure(monkeypatch):
    _patch_client(monkeypatch, FakeAnswer("act", 0.2))
    assert router({"transcript": "asdf qwerty"}) == {"route": "dictation"}


def test_router_handles_a_missing_transcript(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("dictation", 0.9))

    assert router({}) == {"route": "dictation"}
    assert client.calls[0]["input"].endswith("Utterance: ")


def test_graph_runs_router_then_paste(monkeypatch, fake_clipboard):
    _patch_client(monkeypatch, FakeAnswer("dictation", 0.9))

    from graph.graph import build_graph

    app = build_graph()
    result = app.invoke({"transcript": "hello there"})

    assert result["route"] == "dictation"
    assert fake_clipboard.copied == ["hello there"]
