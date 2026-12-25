"""The dictation pipeline: key down to text at the cursor.

The only module that knows the whole flow. Everything it depends on is
injected, so the audio source, the STT client, the paster, and the history
sink can each be swapped for a test double.

Flow: key down -> open the mic, stream PCM to Deepgram -> key up -> flush
and finalize -> paste -> record. The text Deepgram returns goes to the
cursor unchanged; cleanup and rewriting are a later slice.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from typing import Callable, Protocol

from .audio import BLOCK_SIZE, AudioSource, MicSource, WavSource, to_deepgram_format
from .config import Settings, load_settings
from .errors import MicUnavailable, NoSpeechDetected, PasteFailed, SttDisconnected
from .history import DictationRecord, History, InMemoryHistory
from .stt import CannedStream, DeepgramStream
from .window import ActiveWindow, get_active_window

PCM_FLUSH_BYTES = 3200
MIC_RETRY_DELAY = 1.0
STT_RETRY_DELAY = 2.0


class StreamLike(Protocol):
    async def connect(self) -> None: ...
    async def send_audio(self, pcm: bytes) -> None: ...
    async def finalize(self) -> str: ...
    async def close(self) -> None: ...


def paste(text: str, settings: Settings) -> str:
    from .clipboard import paste_text

    return paste_text(
        text,
        settle_ms=settings.paste_settle_ms,
        restore_delay_ms=settings.restore_delay_ms,
        keystroke=settings.paste_keystroke,
    )


class DictationSession:
    def __init__(
        self,
        settings: Settings,
        *,
        source_factory: Callable[[], AudioSource] | None = None,
        stream_factory: Callable[[], StreamLike] | None = None,
        paster: Callable[[str, Settings], str] = paste,
        window_provider: Callable[[], ActiveWindow] = get_active_window,
        history: History | None = None,
        on_status: Callable[[str], None] = print,
    ) -> None:
        self._settings = settings
        self._source_factory = source_factory or MicSource
        self._stream_factory = stream_factory or (lambda: DeepgramStream(settings))
        self._paster = paster
        self._window_provider = window_provider
        self._history = history or InMemoryHistory(settings.history_size)
        self._on_status = on_status

        self._recording = False
        self._stop_requested = asyncio.Event()
        self._interleaved = False
        self._active_window: ActiveWindow | None = None

    @property
    def history(self) -> History:
        return self._history

    # -- trigger callbacks -------------------------------------------------

    def on_key_down(self) -> None:
        if self._recording:
            return
        self._recording = True
        self._interleaved = False
        self._active_window = self._safe_window()

    def on_key_up(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self._stop_requested.set()

    def on_other_key(self) -> None:
        self._interleaved = True

    # -- main loop ---------------------------------------------------------

    async def run_once(self, source: AudioSource) -> DictationRecord:
        """One utterance: key down to pasted text."""
        started = time.monotonic()
        stream = self._stream_factory()
        await stream.connect()

        audio_ms = await self._pump_audio(source, stream)

        stt_started = time.monotonic()
        try:
            raw = await stream.finalize()
        except SttDisconnected:
            return self._record("", started, audio_ms, 0, "stt_dropped")
        finally:
            await stream.close()
        stt_ms = int((time.monotonic() - stt_started) * 1000)

        if not raw:
            return self._record("", started, audio_ms, stt_ms, "no_speech")

        status = self._paster(raw, self._settings)
        return self._record(raw, started, audio_ms, stt_ms, status)

    async def _pump_audio(self, source: AudioSource, stream: StreamLike) -> int:
        """Stream frames until the trigger key is released."""
        started = time.monotonic()
        buffer = b""
        deadline = started + self._settings.max_utterance_seconds
        capped = False

        while not self._stop_requested.is_set():
            if time.monotonic() > deadline:
                capped = True
                break
            if source.exhausted:
                break
            try:
                chunk = await asyncio.to_thread(source.read, BLOCK_SIZE)
            except Exception:
                break
            buffer += to_deepgram_format(
                chunk, source.samplerate, self._settings.target_rate
            )
            if len(buffer) >= PCM_FLUSH_BYTES:
                await stream.send_audio(buffer)
                buffer = b""

        if buffer:
            await stream.send_audio(buffer)

        audio_ms = int((time.monotonic() - started) * 1000)
        if capped:
            self._on_status("hit the utterance length cap")
        return audio_ms

    async def run_forever(self) -> None:
        """Serve utterances until cancelled."""
        while True:
            self._stop_requested.clear()
            self._on_status("ready")
            await self._stop_requested.wait()

            try:
                with self._source_factory() as source:
                    record = await self.run_once(source)
            except MicUnavailable as exc:
                self._on_status(f"microphone unavailable: {exc}")
                await asyncio.sleep(MIC_RETRY_DELAY)
                continue
            except Exception as exc:
                self._on_status(f"dictation failed: {exc}")
                await asyncio.sleep(STT_RETRY_DELAY)
                continue

            self._history.append(record)
            self._on_status(f"[{record.status}] {record.pasted}")

    # -- helpers -----------------------------------------------------------

    def _safe_window(self) -> ActiveWindow | None:
        try:
            return self._window_provider()
        except Exception:
            return None

    def _record(
        self,
        raw: str,
        started: float,
        audio_ms: int,
        stt_ms: int,
        status: str,
    ) -> DictationRecord:
        return DictationRecord(
            raw=raw,
            pasted=raw if status == "ok" else "",
            window=self._active_window,
            audio_ms=audio_ms,
            stt_ms=stt_ms,
            total_ms=int((time.monotonic() - started) * 1000),
            status=status,  # type: ignore[arg-type]
        )


async def _run_wav(settings: Settings, path: str, dry_run: bool) -> None:
    """Exercise the real pipeline from a file, with no mic and no hotkey."""
    session = DictationSession(
        settings,
        paster=(lambda text, _s: "ok") if dry_run else paste,
        history=InMemoryHistory(settings.history_size),
    )
    with WavSource(path, realtime=True) as source:
        record = await session.run_once(source)
    session.history.append(record)
    print(record.model_dump_json(indent=2))


async def _run_fake(settings: Settings, text: str, dry_run: bool) -> None:
    """Fully offline: canned transcript, no network, no key needed."""
    session = DictationSession(
        settings,
        stream_factory=lambda: CannedStream(text),
        paster=(lambda t, _s: "ok") if dry_run else paste,
        history=InMemoryHistory(settings.history_size),
    )

    class _SilentSource:
        samplerate = settings.target_rate

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def read(self, frames):
            import numpy as np

            return np.zeros((frames, 1), dtype=np.float32)

    session.on_key_down()
    session.on_key_up()
    record = await session.run_once(_SilentSource())
    session.history.append(record)
    print(record.model_dump_json(indent=2))


def _run_live(settings: Settings) -> None:
    from .hotkey import PushToTalk

    async def main() -> None:
        loop = asyncio.get_running_loop()
        session = DictationSession(settings)

        ptt = PushToTalk(
            settings.hotkey,
            on_start=session.on_key_down,
            on_stop=session.on_key_up,
            loop=loop,
            on_other_key=session.on_other_key,
        )
        ptt.start()
        print(f"Hold [{settings.hotkey}] to dictate. Ctrl+C to quit.")
        try:
            await session.run_forever()
        finally:
            ptt.stop()

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nbye")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="service.dictation")
    parser.add_argument("--wav", help="replay a WAV file through the real pipeline")
    parser.add_argument("--fake-stt", help="use a canned transcript, fully offline")
    parser.add_argument(
        "--dry-run", action="store_true", help="do not touch the clipboard"
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    try:
        if args.fake_stt is not None:
            asyncio.run(_run_fake(settings, args.fake_stt, args.dry_run))
        elif args.wav:
            asyncio.run(_run_wav(settings, args.wav, args.dry_run))
        else:
            _run_live(settings)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
