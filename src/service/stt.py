import threading
import time
from deepgram import DeepgramClient
from deepgram.core.events import EventType
from config import settings
from graph.paste import vault_key_terms

# Load .env settings and initialize the Deepgram SDK client once
dg = DeepgramClient(api_key=settings.deepgram_api_key)


class LiveTranscriber:
    """Streams live mic audio to Deepgram and collects finalized sentences."""

    def __init__(self) -> None:
        # Holds locked-in sentences (is_final=True) as you speak
        self._parts: list[str] = []

        # Flips ON when Deepgram confirms the WebSocket connection is closed
        self._done = threading.Event()

        # Holds the active WebSocket context and connection
        self._ctx = None
        self._conn = None

    def start(self) -> None:
        """Opens a live WebSocket to Deepgram and starts listening for transcripts."""
        self._parts.clear()
        self._done.clear()

        # Configure the live stream (16kHz, 1-channel, raw 16-bit PCM audio)
        self._ctx = dg.listen.v1.connect(
            model=settings.model,
            language=settings.language,
            encoding="linear16",
            sample_rate=str(settings.target_rate),
            channels="1",
            smart_format="true",
            interim_results="true",
            keyterm=list(settings.keyterms) + vault_key_terms(),
        )

        # Manually enter the context manager so the connection stays open
        # until we explicitly close it inside finish()
        self._conn = self._ctx.__enter__()

        # Register callbacks for incoming Deepgram events
        self._conn.on(EventType.MESSAGE, self._on_msg)
        self._conn.on(EventType.CLOSE, lambda _: self._done.set())
        self._conn.on(EventType.ERROR, lambda err: print("DG error:", err))

        # Run Deepgram's network receiver loop in a background daemon thread
        threading.Thread(target=self._conn.start_listening, daemon=True).start()

    def _on_msg(self, msg) -> None:
        """Handles every packet Deepgram sends back during the live call."""
        # Safely check if this packet contains transcript channels (skips metadata)
        ch = getattr(msg, "channel", None)
        if not ch or not getattr(ch, "alternatives", None):
            return

        text = (ch.alternatives[0].transcript or "").strip()

        # Ignore interim rough drafts (is_final=False) so we don't duplicate words;
        # only save finalized sentences (is_final=True).
        if text and getattr(msg, "is_final", False):
            self._parts.append(text)

    def push(self, pcm_bytes: bytes) -> None:
        """Ships a raw chunk of microphone audio up the open WebSocket."""
        if self._conn:
            self._conn.send_media(pcm_bytes)

    def finish(self) -> str:
        """Flushes remaining audio, closes the socket, and returns full text."""
        if not self._conn:
            return ""

        # Tell Deepgram to immediately finalize whatever rough draft it's holding
        self._conn.send_finalize()

        # Give _on_msg a brief moment to catch that final sentence
        time.sleep(0.25)

        # Hang up the WebSocket (matching half of __enter__)
        self._ctx.__exit__(None, None, None)

        # Wait up to 2s for EventType.CLOSE to confirm clean shutdown
        self._done.wait(timeout=2.0)
        self._conn = None

        return " ".join(self._parts).strip()
