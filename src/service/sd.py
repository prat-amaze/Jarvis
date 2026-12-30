"""Mic capture: a non-blocking callback handing blocks to a consumer thread."""
import queue
import threading
import time

import sounddevice as sd

# 20 blocks of 50ms = 1 second of slack between the mic and the consumer.
MAX_BLOCKS = 20

# Poll interval while waiting on an empty queue.
POLL_SECONDS = 0.1


# ---------------------------------------------------------------- leaf: the handoff

class BlockQueue:
    """A bounded handoff from the audio callback to the consumer; drops the oldest block when full."""

    def __init__(self, max_blocks: int = MAX_BLOCKS) -> None:
        self._blocks: queue.Queue[bytes] = queue.Queue(maxsize=max_blocks)
        self.dropped = 0

    def put(self, block: bytes) -> None:
        """Enqueue a block. Never waits. Evicts the oldest when full."""
        try:
            self._blocks.put_nowait(block)
        except queue.Full:
            self._blocks.get_nowait()
            self._blocks.put_nowait(block)
            self.dropped += 1

    def get(self, timeout: float | None = None) -> bytes:
        """Take the oldest block, waiting up to timeout for one to arrive."""
        return self._blocks.get(timeout=timeout)

    def empty(self) -> bool:
        """True when no blocks are waiting."""
        return self._blocks.empty()

    def clear(self) -> None:
        """Throws away anything still queued."""
        while not self._blocks.empty():
            try:
                self._blocks.get_nowait()
            except queue.Empty:
                break


# ---------------------------------------------------------------- leaf: the health flags

class Health:
    """Counts PortAudio overflow flags reported by the callback over a session."""

    def __init__(self) -> None:
        self.overflows = 0

    def note(self, status) -> None:
        """Called from the callback with its status flags. Counts overflows."""
        if status and status.input_overflow:
            self.overflows += 1


# ---------------------------------------------------------------- dependent: the stream

class MicStream:
    """Opens the mic and feeds every captured block to a sink on a consumer thread."""

    def __init__(self, sink, samplerate: int, channels: int = 1,
                 blocksize: int = 800, device=None) -> None:
        self._sink = sink                    # where the audio goes, here the send to Deepgram
        self._samplerate = samplerate        # samples per second, 16000
        self._channels = channels            # 1 is mono, which is what Deepgram is told
        self._blocksize = blocksize          # samples per callback, 800 is 50ms at 16kHz
        self._device = device                # which input device, None means the system default

        self.blocks = BlockQueue()           # the handoff from the callback to the consumer
        self.health = Health()               # counts the PortAudio overflows

        self._stream = None                  # the PortAudio stream handle
        self._consumer: threading.Thread | None = None  # the thread that drains the queue
        self._running = threading.Event()    # tells the consumer thread to keep going

        self._in_flight = 0                  # blocks taken off the queue but not yet sent
        self._flight_lock = threading.Lock() # guards that counter against the drain reader

    def _on_audio(self, indata, frames, time_info, status) -> None:
        """PortAudio's real-time callback: enqueue and return, nothing else."""
        self.health.note(status)
        self.blocks.put(indata.tobytes())

    def _consume(self) -> None:
        """Drains the queue into the sink, on its own thread, until the stream is stopped."""
        while self._running.is_set() or not self.blocks.empty():
            try:
                block = self.blocks.get(timeout=POLL_SECONDS)
            except queue.Empty:
                continue
            with self._flight_lock:
                self._in_flight += 1
            try:
                self._sink(block)
            finally:
                with self._flight_lock:
                    self._in_flight -= 1

    def start(self) -> None:
        """Opens the mic and starts the consumer thread."""
        self._running.set()
        self._consumer = threading.Thread(target=self._consume, daemon=True)
        self._consumer.start()

        self._stream = sd.InputStream(
            samplerate=self._samplerate,
            channels=self._channels,
            dtype="int16",
            blocksize=self._blocksize,
            device=self._device,
            callback=self._on_audio,
        )
        self._stream.start()

    def pause(self) -> None:
        """Stops the capture without closing the device."""
        if self._stream is not None:
            self._stream.stop()

    def resume(self) -> None:
        """Starts the capture again on the already-open device."""
        if self._stream is not None:
            self._stream.start()

    def drain(self, timeout: float = 2.0) -> None:
        """Waits until every captured block has been handed to the sink, including one in flight."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self._flight_lock:
                in_flight = self._in_flight
            if in_flight == 0 and self.blocks.empty():
                return
            time.sleep(0.005)

    def reset(self) -> None:
        """Clears the counters and the queue, for the start of a session."""
        self.blocks.clear()
        self.health.overflows = 0
        self.blocks.dropped = 0

    def stop(self) -> None:
        """Closes the mic, drains what is left, and stops the consumer."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        self._running.clear()
        if self._consumer is not None:
            self._consumer.join(timeout=2.0)
            self._consumer = None

    def report(self) -> str:
        """One line on what the capture lost, or that it lost nothing."""
        if not self.blocks.dropped and not self.health.overflows:
            return "capture clean: 0 overflows, 0 dropped"
        return (f"capture loss: {self.health.overflows} PortAudio overflow(s), "
                f"{self.blocks.dropped} dropped block(s)")


