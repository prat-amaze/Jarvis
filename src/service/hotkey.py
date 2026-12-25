import threading
import keyboard

from src.service.config import load_settings


class PushToTalkTrigger:
    """Listens globally for a hotkey and exposes a thread-safe ON/OFF switch."""

    def __init__(self, hotkey: str) -> None:
        self._hotkey = hotkey

        # Shared light switch across threads:
        # False (OFF) by default -> .set() turns ON -> .clear() turns OFF
        self._pressed = threading.Event()

        # Used to ignore our own simulated 'ctrl+v' paste keystrokes
        self._paused = False

    def start(self) -> None:
        """Starts the background OS keyboard listener."""
        keyboard.on_press_key(self._hotkey, self._on_press)
        keyboard.on_release_key(self._hotkey, self._on_release)

    def _on_press(self, event) -> None:
        """Runs on keyboard's background thread whenever the hotkey goes down."""
        # 'keyboard' passes an 'event' object we don't need.
        # Only flip the switch ON if we aren't currently pasting.
        if not self._paused:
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
        """Allows main.py to stop recording early (e.g., max duration timeout)."""
        self._pressed.clear()


# The one shared trigger. The keyboard library fires once per key press, so
# main and the graph nodes have to read the same instance.
trigger = PushToTalkTrigger(load_settings().hotkey)
