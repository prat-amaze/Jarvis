"""Tests for src.service.stt."""

from service.stt import LiveTranscriber


def test_start_opens_a_connection_with_the_right_settings(fake_dg):
    LiveTranscriber().start()
    kwargs = fake_dg.connect_kwargs[0]
    assert kwargs["model"] == "nova-3"
    assert kwargs["sample_rate"] == "16000"
    assert kwargs["channels"] == "1"
    assert kwargs["encoding"] == "linear16"


def test_start_includes_the_vault_keys_as_keyterms(fake_dg):
    LiveTranscriber().start()
    keyterms = fake_dg.connect_kwargs[0]["keyterm"]
    assert "Jarvis" in keyterms
    assert "sherlock demo" in keyterms


def test_start_starts_listening(fake_dg):
    LiveTranscriber().start()
    assert fake_dg.connection.listening


def test_push_sends_audio_when_the_socket_is_open(fake_dg):
    t = LiveTranscriber()
    t.start()
    t.push(b"\x01\x02")
    assert fake_dg.connection.sent == [b"\x01\x02"]


def test_push_before_start_is_held_until_the_socket_opens(fake_dg):
    t = LiveTranscriber()
    t.push(b"\x01\x02")
    assert fake_dg.connections == []

    t.start()
    assert fake_dg.connection.sent == [b"\x01\x02"]


def test_held_audio_is_sent_in_order(fake_dg):
    t = LiveTranscriber()
    t.push(b"\x01")
    t.push(b"\x02")
    t.push(b"\x03")
    t.start()
    assert fake_dg.connection.sent == [b"\x01", b"\x02", b"\x03"]


def test_final_transcripts_are_collected(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hello there")
    fake_dg.connection.emit_message("general kenobi")
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == "hello there general kenobi"


def test_interim_transcripts_are_dropped(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hel", is_final=False)
    fake_dg.connection.emit_message("hello there")
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == "hello there"


def test_interim_text_is_not_duplicated_by_the_final(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hello", is_final=False)
    fake_dg.connection.emit_message("hello there")
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == "hello there"


def test_messages_without_a_transcript_channel_are_ignored(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_metadata()
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == ""


def test_empty_transcripts_are_ignored(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("   ")
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == ""


def test_finish_finalizes_and_closes_the_socket(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("", from_finalize=True)
    t.finish()
    assert fake_dg.connection.finalized
    assert fake_dg.context.exited


def test_finish_without_a_connection_returns_empty(fake_dg):
    assert LiveTranscriber().finish() == ""


def test_finish_joins_parts_with_single_spaces(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("one")
    fake_dg.connection.emit_message("two")
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == "one two"


def test_a_new_session_does_not_carry_the_previous_text(fake_dg):
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("stale text")
    fake_dg.connection.emit_message("", from_finalize=True)
    t.finish()

    t.start()
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == ""


def test_each_session_opens_its_own_socket(fake_dg):
    t = LiveTranscriber()

    t.start()
    fake_dg.connection.emit_message("first")
    fake_dg.connection.emit_message("", from_finalize=True)
    t.finish()

    t.start()
    fake_dg.connection.emit_message("second")
    fake_dg.connection.emit_message("", from_finalize=True)
    t.finish()

    # A socket per session, so nothing is billed while idle.
    assert len(fake_dg.connect_kwargs) == 2
    assert fake_dg.contexts[0].exited
    assert fake_dg.contexts[1].exited


def test_the_finalize_reply_ends_the_wait(fake_dg):
    """The wait ends on the marker, not on a fixed timeout."""
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hello")
    fake_dg.connection.emit_message("", from_finalize=True)
    assert t.finish() == "hello"


def test_the_session_ends_even_without_the_marker(fake_dg):
    """A missing marker must not hang the session forever."""
    t = LiveTranscriber()
    t.start()
    fake_dg.connection.emit_message("hello")
    assert t.finish() == "hello"
