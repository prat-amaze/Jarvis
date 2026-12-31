import threading
import time

import keyboard

from config import settings


class PushToTalkTrigger:
    """Listens globally for a hotkey and exposes a thread-safe ON/OFF switch."""

    def __init__(self, hotkey: str) -> None:
        self._hotkey = hotkey
        self._pressed = threading.Event()  # Set while the hotkey is held.
        self._paused = False  # True while the hotkey should be ignored, e.g. during our own paste.

    def start(self) -> None:
        """Starts the background OS keyboard listener."""
        keyboard.on_press_key(self._hotkey, self._on_press)
        keyboard.on_release_key(self._hotkey, self._on_release)

    def _on_press(self, event) -> None:
        """Runs on keyboard's background thread when the hotkey goes down."""
        if not self._paused:  # Ignore while paused, e.g. during our own paste.
            self._pressed.set()

    def _on_release(self, event) -> None:
        """Runs when the hotkey is released; always turns the switch OFF."""
        self._pressed.clear()

    def set_paused(self, paused: bool) -> None:
        """Temporarily disables the trigger while pasting text."""
        self._paused = paused
        if paused:
            self._pressed.clear()

    def wait_for_press(self) -> None:
        """Freezes the calling thread (0% CPU) until the switch flips ON."""
        self._pressed.wait()

    def is_held(self) -> bool:
        """Returns True as long as the hotkey remains held down."""
        return self._pressed.is_set()

    def force_release(self) -> None:
        """Releases the hotkey programmatically, without a physical key release."""
        self._pressed.clear()


class ApprovalHotkey:
    """Listens for a one-shot approval key and exposes whether it was pressed.

    Separate from the push-to-talk trigger: a misheard "yes" must not approve a tool.
    """

    def __init__(self, hotkey: str) -> None:
        self._hotkey = hotkey
        self._pressed = threading.Event()

    def start(self) -> None:
        """Starts the background OS keyboard listener."""
        keyboard.on_press_key(self._hotkey, self._on_press)

    def _on_press(self, _event) -> None:
        """Runs on keyboard's background thread whenever the key goes down."""
        self._pressed.set()

    def wait_for_approval(self) -> bool:
        """Freezes until the approval key is pressed, then clears for the next ask."""
        self._pressed.wait()
        self._pressed.clear()
        return True

    def was_pressed(self) -> bool:
        """True if the key was pressed since the last check, without blocking."""
        pressed = self._pressed.is_set()
        if pressed:
            self._pressed.clear()
        return pressed


def wait_for_decision(approval: ApprovalHotkey, rejection: ApprovalHotkey, cancel: ApprovalHotkey) -> str:
    """Blocks until one of the three keys is pressed: "approved", "rejected", or "cancelled"."""
    while True:
        if approval.was_pressed():
            return "approved"
        if rejection.was_pressed():
            return "rejected"
        if cancel.was_pressed():
            return "cancelled"
        time.sleep(0.05)


def wait_for_press_or_cancel(trigger: PushToTalkTrigger, cancel: ApprovalHotkey) -> bool:
    """Blocks until the push-to-talk hotkey is held or the cancel key is pressed.

    True for the hotkey. Serves both the idle wait for the next utterance and the
    wait for a clarifying answer, since both are the same call site in main.py.
    """
    while True:
        if trigger.is_held():
            return True
        if cancel.was_pressed():
            return False
        time.sleep(0.05)


# Shared instances: the keyboard library fires once per key press.
trigger = PushToTalkTrigger(settings.hotkey)

# Read by tools that need a human before they run.
approval = ApprovalHotkey(settings.approval_hotkey)
rejection = ApprovalHotkey(settings.rejection_hotkey)

# Stops the current task. Checked both mid-run (between chunks and tool calls)
# and during the approval/clarification waits.
cancel = ApprovalHotkey(settings.cancel_hotkey)
