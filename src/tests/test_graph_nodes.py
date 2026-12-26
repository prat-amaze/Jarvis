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


def test_router_passes_recent_history_to_the_model(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("act", 0.9))

    router(
        {
            "transcript": "anthropic",
            "history": [
                {"role": "user", "text": "research this startup"},
                {"role": "assistant", "text": "which startup?"},
            ],
        }
    )
    text = client.calls[0]["input"]
    assert "research this startup" in text
    assert "which startup?" in text


def test_router_omits_history_when_there_is_none(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("dictation", 0.9))

    router({"transcript": "hello"})
    assert _history_section(client.calls[0]["input"]) == ""


def _history_section(prompt):
    """Pulls just the rendered history out of the router prompt.

    Asserting on the whole prompt is fragile: the few-shot block contains words
    like "folder", so a bare "older" matches it even when history was dropped.
    """
    if "Recent turns:" not in prompt:
        return ""
    return prompt.split("Recent turns:", 1)[1].split("Utterance:", 1)[0]


def test_router_only_sees_the_last_few_turns(monkeypatch):
    client = _patch_client(monkeypatch, FakeAnswer("act", 0.9))

    history = [
        {"role": "user", "text": f"old turn {index}"} for index in range(10)
    ]
    router({"transcript": "and now", "history": history})

    section = _history_section(client.calls[0]["input"])
    assert "old turn 9" in section
    assert "old turn 8" in section
    assert "old turn 7" not in section
    assert "old turn 0" not in section


def test_router_history_window_is_configurable(monkeypatch):
    import graph.router as router_module

    client = _patch_client(monkeypatch, FakeAnswer("act", 0.9))
    monkeypatch.setattr(router_module.settings, "router_history_turns", 1)

    router(
        {
            "transcript": "and now",
            "history": [
                {"role": "user", "text": "older"},
                {"role": "user", "text": "newer"},
            ],
        }
    )

    section = _history_section(client.calls[0]["input"])
    assert "newer" in section
    assert "older" not in section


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
