"""Global push-to-talk trigger.

A single keyboard.hook() drives a small state machine. hook() rather than
add_hotkey(trigger_on_release=True) because it delivers every key event to
one callback, which is what lets us notice the user typing mid-utterance
without a second listener.

The state machine lives in handle_event() and takes a plain event object,
so it is testable without a keyboard attached. The hook is a thin adapter
over it.
"""

from __future__ import annotations

import asyncio
from typing import Callable, Literal

import keyboard

State = Literal["idle", "recording", "finalizing", "pasting"]

_MODIFIERS = {
    "ctrl",
    "right ctrl",
    "left ctrl",
    "alt",
    "right alt",
    "left alt",
    "shift",
    "right shift",
    "left shift",
    "windows",
    "cmd",
}


class PushToTalk:
    def __init__(
        self,
        key: str,
        on_start: Callable[[], None],
        on_stop: Callable[[], None],
        loop: asyncio.AbstractEventLoop,
        on_other_key: Callable[[], None] | None = None,
    ) -> None:
        self._key = key.lower()
        self._on_start = on_start
        self._on_stop = on_stop
        self._on_other_key = on_other_key
        self._loop = loop
        self._state: State = "idle"
        self._hook = None

    @property
    def state(self) -> State:
        return self._state

    def set_state(self, state: State) -> None:
        """Set by the orchestrator so our own injected paste keystroke is
        not mistaken for the user typing."""
        self._state = state

    def start(self) -> None:
        self._hook = keyboard.hook(self._dispatch)

    def stop(self) -> None:
        if self._hook is not None:
            self._hook()
            self._hook = None

    def handle_event(self, event) -> None:
        name = (getattr(event, "name", "") or "").lower()
        event_type = getattr(event, "event_type", "")

        if name == self._key:
            if event_type == "down" and self._state == "idle":
                self._state = "recording"
                self._on_start()
            elif event_type == "up" and self._state == "recording":
                self._state = "finalizing"
                self._on_stop()
            return

        # Any non-modifier key while recording means the paste will land
        # mid-word. Worth recording, not worth cancelling over.
        if (
            self._state == "recording"
            and event_type == "down"
            and name not in _MODIFIERS
            and self._on_other_key is not None
        ):
            self._on_other_key()

    def _dispatch(self, event) -> None:
        """Runs on the keyboard listener thread. Must never block."""
        self._loop.call_soon_threadsafe(self.handle_event, event)
