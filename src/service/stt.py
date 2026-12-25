"""Deepgram streaming client over a raw websocket.

Raw websockets rather than the vendor SDK: the SDK is a thin wrapper over
this same protocol, and the predecessor project proved this exact call shape
on Windows.
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import urlencode

import websockets
from pydantic import BaseModel

from .config import Settings
from .errors import SttDisconnected

ENDPOINT = "wss://api.deepgram.com/v1/listen"


class TranscriptEvent(BaseModel):
    text: str
    is_final: bool = False


def build_listen_url(settings: Settings) -> str:
    params: list[tuple[str, str]] = [
        ("encoding", "linear16"),
        ("sample_rate", str(settings.target_rate)),
        ("channels", "1"),
        ("model", settings.model),
        ("language", settings.language),
        ("interim_results", "true"),
        ("punctuate", "true"),
        ("smart_format", "true"),
        # Kept as a safety net only. Push-to-talk release is what actually
        # ends an utterance, so these never gate the paste.
        ("endpointing", "1000"),
        ("utterance_end_ms", "2500"),
    ]
    params.extend(("keyterm", term) for term in settings.keyterms)
    return f"{ENDPOINT}?{urlencode(params)}"


class DeepgramStream:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._ws: websockets.ClientConnection | None = None
        self._receiver: asyncio.Task[None] | None = None
        self._parts: list[str] = []
        self._error: Exception | None = None

    async def connect(self) -> None:
        url = build_listen_url(self._settings)
        try:
            self._ws = await websockets.connect(
                url,
                additional_headers={
                    "Authorization": f"Token {self._settings.deepgram_api_key}"
                },
            )
        except Exception as exc:
            raise SttDisconnected(f"could not reach Deepgram: {exc}") from exc
        self._receiver = asyncio.create_task(self._collect())

    async def send_audio(self, pcm: bytes) -> None:
        if self._ws is None:
            raise SttDisconnected("send_audio() before connect()")
        try:
            await self._ws.send(pcm)
        except websockets.ConnectionClosed as exc:
            raise SttDisconnected("socket closed while streaming") from exc

    async def finalize(self) -> str:
        """Ask Deepgram to flush, then return the full utterance text.

        Release of the trigger key drives this, so there is no waiting on
        silence detection.
        """
        if self._ws is None:
            raise SttDisconnected("finalize() before connect()")
        try:
            await self._ws.send(json.dumps({"type": "CloseStream"}))
        except websockets.ConnectionClosed:
            pass

        if self._receiver is not None:
            try:
                await asyncio.wait_for(self._receiver, timeout=10.0)
            except asyncio.TimeoutError:
                self._receiver.cancel()

        if self._error is not None and not self._parts:
            raise SttDisconnected(str(self._error))
        return " ".join(self._parts).strip()

    async def close(self) -> None:
        if self._receiver is not None and not self._receiver.done():
            self._receiver.cancel()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None

    async def _collect(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                try:
                    message = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if message.get("type") != "Results":
                    continue
                alternatives = message.get("channel", {}).get("alternatives") or []
                if not alternatives:
                    continue
                text = (alternatives[0].get("transcript") or "").strip()
                # Only final segments accumulate. Interim results would
                # duplicate and overwrite the same words.
                if text and message.get("is_final"):
                    self._parts.append(text)
        except websockets.ConnectionClosed:
            pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._error = exc


class CannedStream:
    """Offline stand-in for Deepgram, for exercising the pipeline with no key."""

    def __init__(self, text: str):
        self._text = text
        self._sent = 0

    async def connect(self) -> None:
        pass

    async def send_audio(self, pcm: bytes) -> None:
        self._sent += len(pcm)

    async def finalize(self) -> str:
        return self._text

    async def close(self) -> None:
        pass
