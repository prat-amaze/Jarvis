"""Deepgram TTS: turns text into speech and plays it through the speakers.

One REST call per utterance, not a socket: Deepgram's speak API takes the
complete text and returns the complete audio, so there is no session to open
and close the way stt.py has to.
"""
import numpy as np
import sounddevice as sd
from deepgram import DeepgramClient

from config import settings

dg = DeepgramClient(api_key=settings.deepgram_api_key)

MODEL = "flux-rufus-en"
# Reuses the mic's rate, so there is only one sample rate to keep in sync
# across capture and playback instead of two.
SAMPLE_RATE = settings.target_rate


def speak(text: str) -> None:
    """Synthesizes text and plays it, blocking until playback finishes."""
    if not text:
        return

    # Flux models only exist on the v2 speak endpoint, not v1.
    audio = b"".join(dg.speak.v2.audio.generate(
        text=text,
        model=MODEL,
        encoding="linear16",
        sample_rate=SAMPLE_RATE,
        container="none",
    ))
    samples = np.frombuffer(audio, dtype=np.int16)
    sd.play(samples, SAMPLE_RATE)
    sd.wait()


if __name__ == "__main__":
    import sys

    speak(" ".join(sys.argv[1:]) or "Hello, I am Jarvis.")
