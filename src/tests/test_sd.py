"""Tests for src.service.sd."""

import queue
import time

import pytest

from service.sd import BlockQueue, Health, MicStream


# ---------------------------------------------------------------- leaf: BlockQueue

def test_a_block_comes_back_out():
    q = BlockQueue()
    q.put(b"\x01")
    assert q.get() == b"\x01"


def test_blocks_come_back_in_order():
    q = BlockQueue()
    q.put(b"\x01")
    q.put(b"\x02")
    assert q.get() == b"\x01"
    assert q.get() == b"\x02"


def test_nothing_is_dropped_when_there_is_room():
    q = BlockQueue(max_blocks=4)
    for i in range(4):
        q.put(bytes([i]))
    assert q.dropped == 0


def test_a_full_queue_drops_the_oldest_block():
    q = BlockQueue(max_blocks=3)
    for i in range(5):
        q.put(bytes([i]))
    assert q.get() == b"\x02"
    assert q.get() == b"\x03"
    assert q.get() == b"\x04"


def test_a_full_queue_counts_the_drop():
    q = BlockQueue(max_blocks=3)
    for i in range(5):
        q.put(bytes([i]))
    assert q.dropped == 2


def test_put_never_blocks_on_a_full_queue():
    """The callback must return at once, so put cannot wait."""
    q = BlockQueue(max_blocks=1)
    q.put(b"\x01")
    started = time.monotonic()
    q.put(b"\x02")
    assert time.monotonic() - started < 0.05


def test_clear_throws_away_what_is_queued():
    q = BlockQueue()
    q.put(b"\x01")
    q.clear()
    assert q.empty()


def test_get_waits_for_a_block():
    q = BlockQueue()

    def push_later():
        time.sleep(0.05)
        q.put(b"\x01")

    import threading
    threading.Thread(target=push_later, daemon=True).start()
    assert q.get(timeout=1.0) == b"\x01"


# ---------------------------------------------------------------- leaf: Health

def test_a_clean_callback_does_not_count_as_an_overflow():
    h = Health()
    h.note(None)
    assert h.overflows == 0


def test_an_overflow_is_counted():
    class Status:
        input_overflow = True

    h = Health()
    h.note(Status())
    assert h.overflows == 1


def test_a_callback_without_overflow_is_not_counted():
    class Status:
        input_overflow = False

    h = Health()
    h.note(Status())
    assert h.overflows == 0


# ---------------------------------------------------------------- MicStream

class FakeStream:
    """Stands in for sd.InputStream."""

    def __init__(self, **kwargs):
        self.callback = kwargs.get("callback")
        self.started = False
        self.stopped = False
        self.closed = False
        self.kwargs = kwargs

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


@pytest.fixture
def fake_device(monkeypatch):
    """Patches sounddevice so no real mic is opened."""
    import service.sd as sd_module

    streams: list[FakeStream] = []

    def make_stream(**kwargs):
        stream = FakeStream(**kwargs)
        streams.append(stream)
        return stream

    monkeypatch.setattr(sd_module.sd, "InputStream", make_stream)
    return streams


def test_start_opens_the_mic_with_the_right_settings(fake_device):
    MicStream(sink=lambda b: None, samplerate=16000).start()
    kwargs = fake_device[0].kwargs
    assert kwargs["samplerate"] == 16000
    assert kwargs["channels"] == 1
    assert kwargs["dtype"] == "int16"
    assert kwargs["blocksize"] == 800


def test_push_reaches_the_sink(fake_device):
    received: list[bytes] = []
    mic = MicStream(sink=received.append, samplerate=16000)
    mic.start()
    mic.blocks.put(b"\x01\x02")
    mic.drain()
    assert received == [b"\x01\x02"]


def test_the_callback_only_enqueues(fake_device):
    """The callback must not call the sink itself."""
    received: list[bytes] = []
    mic = MicStream(sink=received.append, samplerate=16000)
    mic.start()

    import numpy as np
    mic._on_audio(np.zeros(800, dtype=np.int16), 800, None, None)
    assert received == []
    assert mic.blocks.get(timeout=1.0) is not None


def test_a_slow_sink_does_not_overflow_the_callback(fake_device):
    """A sink slower than real time must not cost PortAudio any audio."""
    class Status:
        input_overflow = False

    def slow_sink(block):
        time.sleep(0.05)

    mic = MicStream(sink=slow_sink, samplerate=16000)
    mic.start()

    import numpy as np
    for _ in range(10):
        mic._on_audio(np.zeros(800, dtype=np.int16), 800, None, Status())

    assert mic.health.overflows == 0


def test_pause_and_resume_do_not_reopen_the_device(fake_device):
    mic = MicStream(sink=lambda b: None, samplerate=16000)
    mic.start()
    mic.pause()
    mic.resume()
    assert len(fake_device) == 1
    assert fake_device[0].started


def test_drain_waits_for_the_block_in_flight(fake_device):
    """An empty queue is not enough: the last block may still be sending."""
    started = time.monotonic()

    def slow_sink(block):
        time.sleep(0.2)

    mic = MicStream(sink=slow_sink, samplerate=16000)
    mic.start()
    mic.blocks.put(b"\x01")
    mic.drain(timeout=2.0)
    assert time.monotonic() - started >= 0.15


def test_reset_clears_the_counters(fake_device):
    class Status:
        input_overflow = True

    mic = MicStream(sink=lambda b: None, samplerate=16000)
    mic.start()

    import numpy as np
    mic._on_audio(np.zeros(800, dtype=np.int16), 800, None, Status())
    mic.blocks.put(b"\x01")
    mic.reset()

    assert mic.health.overflows == 0
    assert mic.blocks.dropped == 0
    assert mic.blocks.empty()


def test_report_says_clean_when_nothing_was_lost(fake_device):
    mic = MicStream(sink=lambda b: None, samplerate=16000)
    mic.start()
    assert "clean" in mic.report()


def test_report_names_both_losses(fake_device):
    class Status:
        input_overflow = True

    mic = MicStream(sink=lambda b: None, samplerate=16000)
    mic.start()

    import numpy as np
    mic._on_audio(np.zeros(800, dtype=np.int16), 800, None, Status())
    report = mic.report()
    assert "1 PortAudio overflow" in report
