"""Exceptions the dictation pipeline branches on."""


class JarvisError(Exception):
    """Base for everything this package raises."""


class MicUnavailable(JarvisError):
    """The input device could not be opened."""


class SttDisconnected(JarvisError):
    """The Deepgram socket died before the utterance was finalized."""


class NoSpeechDetected(JarvisError):
    """Deepgram returned an empty final transcript."""


class ClipboardBusy(JarvisError):
    """Another process is holding the clipboard."""


class PasteFailed(JarvisError):
    """Text could not be delivered to the cursor."""
