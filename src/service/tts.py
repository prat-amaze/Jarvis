"""Deepgram TTS: turns text into speech and plays it through the speakers."""
import numpy as np
import sounddevice as sd
from deepgram import DeepgramClient

from config import settings

dg = DeepgramClient(api_key=settings.deepgram_api_key)

MODEL = "flux-rufus-en"
# Reuses the mic's sample rate.
SAMPLE_RATE = settings.target_rate


def speak(text: str) -> None:
    """Synthesizes text and plays it, blocking until playback finishes."""
    if not text:
        return

    # Only the v2 endpoint supports Flux models.
    audio = b"".join(dg.speak.v2.audio.generate(
        text=text,
        model=MODEL,
        encoding="linear16",
        sample_rate=SAMPLE_RATE,
        container="none",
        speed=0.85,
        expressivity=1,
    ))
    samples = np.frombuffer(audio, dtype=np.int16)
    sd.play(samples, SAMPLE_RATE)
    sd.wait()


if __name__ == "__main__":
    import sys

    speak(" ".join(sys.argv[1:]) or "Hello, I am Jarvis.")
