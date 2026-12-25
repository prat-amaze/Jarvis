"""Bounded in-memory record of recent dictations.

Nothing here touches disk. Dictated text is often confidential and lands in
arbitrary apps, so writing every utterance to a file is a liability rather
than a feature.

The undo stack needs only the last few outputs, which a bounded deque covers.
The audit log and the edit-diff learner need schema that does not exist yet,
so building a disk writer now would pin a shape we would immediately change.

Swapping in a persistent sink later is a wiring change in main.py, not a
change to the pipeline: the session only ever calls append().
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from .window import ActiveWindow

Status = Literal[
    "ok",
    "no_speech",
    "capped",
    "elevated_target",
    "interleaved_typing",
    "window_changed",
    "clipboard_not_restored",
    "paste_failed",
    "stt_dropped",
    "mic_unavailable",
]


class DictationRecord(BaseModel):
    ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    raw: str
    pasted: str
    window: ActiveWindow | None = None
    audio_ms: int = 0
    stt_ms: int = 0
    total_ms: int = 0
    status: Status = "ok"


class History(Protocol):
    def append(self, record: DictationRecord) -> None: ...
    def recent(self, n: int) -> list[DictationRecord]: ...
    def last(self) -> DictationRecord | None: ...


class InMemoryHistory:
    def __init__(self, size: int = 20) -> None:
        self._records: deque[DictationRecord] = deque(maxlen=size)

    def append(self, record: DictationRecord) -> None:
        self._records.append(record)

    def recent(self, n: int) -> list[DictationRecord]:
        return list(self._records)[-n:]

    def last(self) -> DictationRecord | None:
        return self._records[-1] if self._records else None
