"""Microphone capture and conversion to the PCM16 the STT layer wants.

Adapted from a working predecessor project of Pratyush's. One thing that
carried over verbatim, because it cost real debugging time: capture goes
through sounddevice (PortAudio), never soundcard. soundcard's WASAPI binding
hard-asserts on the mix format some microphones report, which makes its
recorder() raise on every open for those devices.
"""

from __future__ import annotations

import time
import wave
from pathlib import Path
from typing import Protocol

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

BLOCK_SIZE = 1024

# Prefer a native 16 kHz stream so the resampler is a no-op. Not every device
# can do it, and the same physical mic can differ per host API, so the rate is
# negotiated per open rather than assumed.
_CANDIDATE_RATES = (16000, 48000, 44100)


class AudioSource(Protocol):
    """Blocking frame reader. One instance per utterance."""

    samplerate: int
    # True once the source is exhausted. A microphone never sets this; a
    # file does, which is how the WAV path knows to stop.
    exhausted: bool

    def __enter__(self) -> "AudioSource": ...
    def __exit__(self, *exc_info: object) -> None: ...
    def read(self, frames: int) -> np.ndarray: ...


def negotiate_samplerate(device: int | str | None = None) -> int:
    for rate in _CANDIDATE_RATES:
        try:
            sd.check_input_settings(
                device=device, channels=1, dtype="float32", samplerate=rate
            )
            return rate
        except Exception:
            continue
    index = device if device is not None else sd.default.device[0]
    return int(sd.query_devices(index)["default_samplerate"])


def to_deepgram_format(
    chunk: np.ndarray, source_rate: int, target_rate: int
) -> bytes:
    """Downmix, resample, and encode a block of float32 frames as PCM16."""
    mono = chunk.mean(axis=1) if chunk.ndim > 1 else chunk
    if source_rate != target_rate:
        mono = resample_poly(mono, target_rate, source_rate)
    pcm16 = (np.clip(mono, -1.0, 1.0) * 32767).astype(np.int16)
    return pcm16.tobytes()


class MicSource:
    exhausted = False

    def __init__(self, device: int | str | None = None, samplerate: int | None = None):
        self._device = device
        self.samplerate = samplerate or negotiate_samplerate(device)
        self._stream: sd.InputStream | None = None

    def __enter__(self) -> "MicSource":
        self._stream = sd.InputStream(
            device=self._device,
            samplerate=self.samplerate,
            channels=1,
            dtype="float32",
        )
        self._stream.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def read(self, frames: int) -> np.ndarray:
        assert self._stream is not None, "read() outside the context manager"
        data, _ = self._stream.read(frames)
        return data


class WavSource:
    """Replays a WAV file at real-time pace.

    This is the test seam. It reports its own samplerate, so a fixture
    recorded at 44.1 kHz exercises the real resampler and the real network
    path rather than a stubbed one.
    """

    def __init__(self, path: str | Path, realtime: bool = True):
        self._path = Path(path)
        self._realtime = realtime
        self._frames: np.ndarray | None = None
        self._offset = 0
        self._cursor = 0.0
        self._t0: float | None = None
        self.samplerate = 0
        self.exhausted = False

    def __enter__(self) -> "WavSource":
        with wave.open(str(self._path), "rb") as w:
            self.samplerate = w.getframerate()
            channels = w.getnchannels()
            width = w.getsampwidth()
            raw = w.readframes(w.getnframes())

        if width != 2:
            raise ValueError(f"expected 16-bit PCM, got {width * 8}-bit")

        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32767.0
        if channels > 1:
            samples = samples.reshape(-1, channels)
        self._frames = samples
        self._offset = 0
        self._cursor = 0.0
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._frames = None

    def read(self, frames: int) -> np.ndarray:
        assert self._frames is not None, "read() outside the context manager"
        if self._t0 is None:
            self._t0 = time.monotonic()

        if self._realtime:
            # Pace the file so the pipeline sees realistic timing.
            self._cursor += frames / self.samplerate
            delay = self._cursor - (time.monotonic() - self._t0)
            if delay > 0:
                time.sleep(delay)

        block = self._frames[self._offset : self._offset + frames]
        self._offset += frames
        if len(block) < frames:
            # End of file. Pad the final partial block and mark the source
            # exhausted so the pump loop stops.
            self.exhausted = True
            if len(block):
                pad = np.zeros(
                    (frames - len(block),) + self._frames.shape[1:], dtype=np.float32
                )
                block = np.concatenate([block, pad])
            else:
                block = np.zeros((frames,) + self._frames.shape[1:], dtype=np.float32)
        return block


