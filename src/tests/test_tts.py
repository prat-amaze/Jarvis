"""Tests for the tts node, which speaks clarification questions during an act session."""

from graph.tts import speak, tts


def test_tts_speaks_the_output_and_returns_it(monkeypatch):
    import graph.tts as tts_module

    said = []
    monkeypatch.setattr(tts_module.subprocess, "run", lambda *a, **k: said.append(a))

    assert tts({"output": "which startup?"}) == {"output": "which startup?"}
    assert said == [(["espeak", "which startup?"],)]


def test_tts_says_nothing_when_there_is_no_output(monkeypatch):
    import graph.tts as tts_module

    called = []
    monkeypatch.setattr(tts_module.subprocess, "run", lambda *a, **k: called.append(a))

    assert tts({}) == {}
    assert tts({"output": ""}) == {}
    assert called == []


def test_tts_survives_a_machine_with_no_engine(monkeypatch):
    import graph.tts as tts_module

    def raise_missing(*args, **kwargs):
        raise FileNotFoundError("no espeak here")

    monkeypatch.setattr(tts_module.subprocess, "run", raise_missing)

    # The text still reaches the audit log even when nothing is spoken aloud.
    assert tts({"output": "which startup?"}) == {"output": "which startup?"}


def test_speak_returns_empty_for_empty_text():
    assert speak("") == ""
