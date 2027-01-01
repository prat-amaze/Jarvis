"""Tests for the paste node and the router node."""

from graph.paste import paste
from graph.router import router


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


def test_router_routes_scribe_to_compose():
    assert router({"transcript": "Scribe an email to my manager"}) == {"route": "compose"}


def test_router_routes_jarvis_to_act():
    assert router({"transcript": "Jarvis open my email"}) == {"route": "act"}


def test_router_routes_anything_else_to_dictation():
    assert router({"transcript": "the deployment finished successfully"}) == {"route": "dictation"}


def test_router_wake_word_match_is_case_insensitive():
    assert router({"transcript": "SCRIBE a reply"}) == {"route": "compose"}
    assert router({"transcript": "jarvis what time is it"}) == {"route": "act"}


def test_router_wake_word_tolerates_trailing_punctuation():
    assert router({"transcript": "Scribe, a reply to this"}) == {"route": "compose"}
    assert router({"transcript": "Jarvis! what time is it"}) == {"route": "act"}


def test_router_wake_word_must_be_the_first_word():
    assert router({"transcript": "hey Jarvis what time is it"}) == {"route": "dictation"}
    assert router({"transcript": "please Scribe a reply"}) == {"route": "dictation"}


def test_router_skips_the_rule_when_a_session_is_active():
    state = {"transcript": "anthropic", "session_active": True}
    assert router(state) == {"route": "act"}


def test_router_handles_a_missing_transcript():
    assert router({}) == {"route": "dictation"}


def test_graph_runs_router_then_paste(fake_clipboard):
    from graph.graph import build_graph

    app = build_graph()
    result = app.invoke({"transcript": "hello there"}, {"configurable": {"thread_id": "test-thread"}})

    assert result["route"] == "dictation"
    assert fake_clipboard.copied == ["hello there"]
