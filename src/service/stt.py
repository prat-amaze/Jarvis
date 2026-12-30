import threading
from deepgram import DeepgramClient
from deepgram.core.events import EventType
from config import settings
from graph.paste import vault_key_terms

dg = DeepgramClient(api_key=settings.deepgram_api_key)  # Shared Deepgram client.

# Ceiling on waiting for the finalize reply.
FINALIZE_TIMEOUT = 3.0


class LiveTranscriber:
    """Streams live mic audio to Deepgram and collects finalized sentences."""

    def __init__(self) -> None:
        self._parts: list[str] = []  # Finalized sentences collected so far.
        self._pending: list[bytes] = []  # Audio captured before the socket opened.
        self._done = threading.Event()  # Set when the WebSocket closes.
        self._session_done = threading.Event()  # Set when Deepgram replies to a finalize.
        self._ctx = None
        self._conn = None

    def start(self) -> None:
        """Opens a live WebSocket to Deepgram and starts listening for transcripts."""
        self._parts.clear()
        self._done.clear()
        self._session_done.clear()

        # 16kHz, 1-channel, raw PCM.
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

        # Entered manually; closed explicitly in finish().
        self._conn = self._ctx.__enter__()

        # Callbacks for incoming Deepgram events.
        self._conn.on(EventType.MESSAGE, self._on_msg)
        self._conn.on(EventType.CLOSE, lambda _: self._done.set())
        self._conn.on(EventType.ERROR, lambda err: print("DG error:", err))

        threading.Thread(target=self._conn.start_listening, daemon=True).start()  # Deepgram's receive loop.

        for block in self._pending:  # Flush audio captured while the socket was opening.
            self._conn.send_media(block)
        self._pending.clear()

    def _on_msg(self, msg) -> None:
        """Handles every packet Deepgram sends back during the live call."""
        ch = getattr(msg, "channel", None)  # None for packets with no transcript.
        text = ""
        if ch and getattr(ch, "alternatives", None):
            text = (ch.alternatives[0].transcript or "").strip()

        if text and getattr(msg, "is_final", False):  # Skip interim results.
            self._parts.append(text)

        if getattr(msg, "from_finalize", False):  # Marks the end of the session.
            self._session_done.set()

    def push(self, pcm_bytes: bytes) -> None:
        """Sends one chunk of mic audio, or holds it if the socket is not open yet."""
        if self._conn:
            self._conn.send_media(pcm_bytes)
        else:
            self._pending.append(pcm_bytes)

    def finish(self) -> str:
        """Flushes remaining audio, closes the socket, and returns full text."""
        if not self._conn:
            return ""

        self._conn.send_finalize()  # Ask Deepgram to finalize the in-progress sentence.
        self._session_done.wait(timeout=FINALIZE_TIMEOUT)

        self._ctx.__exit__(None, None, None)  # Hang up the WebSocket.
        self._done.wait(timeout=2.0)  # Wait for confirmation of clean shutdown.
        self._conn = None

        return " ".join(self._parts).strip()
