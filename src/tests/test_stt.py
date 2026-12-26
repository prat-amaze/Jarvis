"""Tests for src.service.stt."""

import service.stt as stt_module
from service.stt import LiveTranscriber


def test_start_opens_a_connection_with_the_right_settings(fake_dg):
    t = LiveTranscriber()
    t.start()
    assert fake_dg.connect_kwargs["model"] == "nova-3"
    assert fake_dg.connect_kwargs["sample_rate"] == "16000"
    assert fake_dg.connect_kwargs["channels"] == "1"
    assert fake_dg.connect_kwargs["encoding"] == "linear16"


def test_start_begins_listening(fake_dg):
    t = LiveTranscriber()
    t.start()
    assert fake_dg.connection.listening


def test_push_sends_audio(fake_dg):
    t = LiveTranscriber()
    t.start()
    t.push(b"\x01\x02")
    assert fake_dg.connection.sent == [b"\x01\x02"]


def test_push_without_a_connection_is_a_no_op(fake_dg):
    t = LiveTranscriber()
    t.push(b"\x01\x02")
    assert fake_dg.connection.sent == []


def test_final_transcripts_are_collected(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hello there")
    fake_dg.connection.emit_message("general kenobi")
    assert t.finish() == "hello there general kenobi"


def test_interim_transcripts_are_dropped(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hel", is_final=False)
    fake_dg.connection.emit_message("hello there")
    assert t.finish() == "hello there"


def test_interim_text_is_not_duplicated_by_the_final(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hello", is_final=False)
    fake_dg.connection.emit_message("hello there")
    assert t.finish() == "hello there"


def test_messages_without_a_transcript_channel_are_ignored(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_metadata()
    assert t.finish() == ""


def test_empty_transcripts_are_ignored(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("   ")
    assert t.finish() == ""


def test_finish_finalizes_and_closes(fake_dg):
    t = LiveTranscriber()
    t.start()
    t.finish()
    assert fake_dg.connection.finalized
    assert fake_dg.exited


def test_finish_without_a_connection_returns_empty(fake_dg):
    t = LiveTranscriber()
    assert t.finish() == ""


def test_start_resets_previous_results(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("stale text")
    t.finish()

    t.start()
    assert t.finish() == ""


def test_finish_joins_parts_with_single_spaces(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("one")
    fake_dg.connection.emit_message("two")
    assert t.finish() == "one two"
