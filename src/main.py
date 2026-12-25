import time
import sounddevice as sd
from pathlib import Path

from src.service.config import load_settings
from src.service.hotkey import PushToTalkTrigger
from src.service.stt import LiveTranscriber
from src.service.paste import paste_text
from src.service.overlay import ListeningOverlay, load_gif_frames


def run() -> None:
    # 1. Load settings (.env + defaults) and initialize core components
    settings = load_settings()
    trigger = PushToTalkTrigger(settings.hotkey)
    transcriber = LiveTranscriber()

    # 2. Load the Jarvis listening GIF relative to this file (src/media/jarvis_listening.gif)
    #    and initialize the floating screen overlay
    gif = Path(__file__).resolve().parent / "media" / "jarvis_listening.gif"
    frames, duration_ms = load_gif_frames(gif)
    overlay = ListeningOverlay(frames, duration_ms, scale=0.6)

    # 3. Start listening globally for the hotkey in the background
    trigger.start()
    print(f"Ready! Hold '{settings.hotkey}' to dictate (Ctrl+C in terminal to quit)...")

    # Wrap the main loop in try...finally so the floating overlay window
    # always shuts down cleanly when you exit with Ctrl+C
    try:
        while True:
            # 4. Sleep at 0% CPU until Right Ctrl is pressed
            trigger.wait_for_press()

            # 5. Show the floating Jarvis animation and open the Deepgram WebSocket
            overlay.show()
            print("🎙️ Listening...")

            transcriber.start()
            started_at = time.monotonic()

            # 6. Audio callback: sounddevice runs this automatically every few milliseconds
            #    with a NumPy array (indata) of recorded samples -> converts to raw bytes -> streams to Deepgram
            def mic_cb(indata, frames, t, status):
                transcriber.push(indata.tobytes())

            # 7. Open the microphone and keep streaming while Right Ctrl remains held down
            with sd.InputStream(
                samplerate=settings.target_rate,
                channels=1,
                dtype="int16",
                callback=mic_cb,
            ):
                while trigger.is_held():
                    # Safety cap: automatically stop if held longer than max_utterance_seconds (120s)
                    if time.monotonic() - started_at >= settings.max_utterance_seconds:
                        trigger.force_release()
                        break
                    time.sleep(0.05)

            # 8. Hide the floating animation as soon as you release the hotkey
            overlay.hide()

            # 9. Flush remaining audio on Deepgram, close the socket, and get the final transcript
            text = transcriber.finish()
            print(f"📝 Transcript: {text}\n")

            # 10. Pause the hotkey listener while sending 'ctrl+v' so our own
            #     paste shortcut doesn't accidentally trigger another recording
            trigger.set_paused(True)
            paste_text(text, settings)
            time.sleep(0.1)
            trigger.set_paused(False)
    finally:
        # Guarantees the overlay window/thread is destroyed even if an error or Ctrl+C occurs
        overlay.close()


if __name__ == "__main__":
    run()
