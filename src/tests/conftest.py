"""Shared fixtures. Also puts src/ on sys.path so `import graph.*`, `import
service.*` and `import config` work no matter how pytest was invoked."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from deepgram.core.events import EventType

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeTime:
    """Stands in for the time module so tests do not actually sleep."""

    def __init__(self) -> None:
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def monotonic(self) -> float:
        return 0.0


@pytest.fixture
def fake_time():
    return FakeTime()


@pytest.fixture
def fake_keyboard(monkeypatch):
    """Patches the keyboard module so no real key events are needed."""
    import service.hotkey as hotkey_module

    calls: list[tuple[str, str]] = []

    class FakeKeyboard:
        @staticmethod
        def on_press_key(key, callback):
            calls.append(("press", key))
            FakeKeyboard.press = callback

        @staticmethod
        def on_release_key(key, callback):
            calls.append(("release", key))
            FakeKeyboard.release = callback

        @staticmethod
        def send(keys):
            calls.append(("send", keys))

    monkeypatch.setattr(hotkey_module, "keyboard", FakeKeyboard)
    return SimpleNamespace(calls=calls, module=FakeKeyboard)


@pytest.fixture
def fake_clipboard(monkeypatch):
    """Patches pyperclip and keyboard.send used by the paste node."""
    import graph.paste as paste_module

    copied: list[str] = []
    sent: list[str] = []

    class FakePyperclip:
        @staticmethod
        def copy(text):
            copied.append(text)

    class FakeKeyboard:
        @staticmethod
        def send(keys):
            sent.append(keys)

    monkeypatch.setattr(paste_module, "pyperclip", FakePyperclip)
    monkeypatch.setattr(paste_module, "keyboard", FakeKeyboard)
    fake_time = FakeTime()
    monkeypatch.setattr(paste_module, "time", fake_time)
    return SimpleNamespace(copied=copied, sent=sent, time=fake_time)


@pytest.fixture(scope="session")
def gif_frames():
    """Decodes the real GIF once, it takes a couple of seconds."""
    from pathlib import Path

    from service.overlay import load_gif_frames

    return load_gif_frames(Path("src/media/jarvis_listening.gif"))


class FakeDeepgramConnection:
    """Records what was sent and lets a test fire messages back."""

    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.finalized = False
        self.listening = False
        self.handlers: dict[str, list] = {}

    def on(self, event, callback) -> None:
        self.handlers.setdefault(str(event), []).append(callback)

    def send_media(self, data: bytes) -> None:
        self.sent.append(data)

    def send_finalize(self) -> None:
        self.finalized = True

    def start_listening(self) -> None:
        self.listening = True

    def emit_message(self, text: str, is_final: bool = True,
                     from_finalize: bool = False) -> None:
        """Feeds a transcript message back through the registered callback."""
        message = SimpleNamespace(
            channel=SimpleNamespace(alternatives=[SimpleNamespace(transcript=text)]),
            is_final=is_final,
            from_finalize=from_finalize,
        )
        for callback in self.handlers.get(str(EventType.MESSAGE), []):
            callback(message)

    def emit_metadata(self) -> None:
        """Feeds a message with no transcript channel, which must be ignored."""
        for callback in self.handlers.get(str(EventType.MESSAGE), []):
            callback(SimpleNamespace())


class FakeDeepgramContext:
    """Stands in for the connect() context manager."""

    def __init__(self, connection: FakeDeepgramConnection) -> None:
        self.connection = connection
        self.entered = False
        self.exited = False

    def __enter__(self) -> FakeDeepgramConnection:
        self.entered = True
        return self.connection

    def __exit__(self, *args) -> None:
        self.exited = True


class FakeDeepgramClient:
    """Stands in for DeepgramClient, recording the connect() arguments.

    Each connect() call makes a new connection, the way the real client does.
    """

    def __init__(self) -> None:
        self.connect_kwargs: list[dict] = []
        self.connections: list[FakeDeepgramConnection] = []
        self.contexts: list[FakeDeepgramContext] = []
        self.listen = SimpleNamespace(v1=SimpleNamespace(connect=self._connect))

    def _connect(self, **kwargs):
        self.connect_kwargs.append(kwargs)
        connection = FakeDeepgramConnection()
        context = FakeDeepgramContext(connection)
        self.connections.append(connection)
        self.contexts.append(context)
        return context

    @property
    def connection(self) -> FakeDeepgramConnection:
        """The most recent connection."""
        return self.connections[-1]

    @property
    def context(self) -> FakeDeepgramContext:
        """The most recent context."""
        return self.contexts[-1]


@pytest.fixture
def fake_dg(monkeypatch):
    """Patches the Deepgram client used by src.service.stt."""
    import service.stt as stt_module

    client = FakeDeepgramClient()
    monkeypatch.setattr(stt_module, "dg", client)
    return client
