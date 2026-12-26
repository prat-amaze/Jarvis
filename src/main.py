import time
from pathlib import Path

import sounddevice as sd

from config import settings
from graph.graph import build_graph
from service.hotkey import trigger
from service.overlay import ListeningOverlay, load_gif_frames
from service.selection import get_selected_text
from service.stt import LiveTranscriber


def run() -> None:
    gif = Path(__file__).resolve().parent / "media" / "jarvis_listening.gif"
    frames, duration_ms = load_gif_frames(gif)
    overlay = ListeningOverlay(frames, duration_ms, scale=0.6)

    app = build_graph()

    trigger.start()
    print(f"Ready! Hold '{settings.hotkey}' to dictate (Ctrl+C in terminal to quit)...")

    try:
        while True:
            trigger.wait_for_press()
            overlay.show()

            transcriber = LiveTranscriber()
            transcriber.start()

            def mic_cb(indata, frames, t, status):
                transcriber.push(indata.tobytes())

            started_at = time.monotonic()
            with sd.InputStream(
                samplerate=settings.target_rate,
                channels=1,
                dtype="int16",
                callback=mic_cb,
            ):
                while trigger.is_held():
                    if time.monotonic() - started_at >= settings.max_utterance_seconds:
                        trigger.force_release()
                        break
                    time.sleep(0.05)

            transcript = transcriber.finish()
            print(f"📝 Transcript: {transcript}\n")

            # Pause the hotkey so our own paste shortcut doesn't start a new recording.
            trigger.set_paused(True)
            selection = get_selected_text() #what happens if user deselects text before speaking ends
            final= app.invoke({"transcript": transcript, "selection": selection})
            time.sleep(0.1)
            trigger.set_paused(False)

            # Hide only once the graph is done, so the overlay stays up as a
            # "still working" signal.
            overlay.hide()
            print(f"final state: {final}")
    finally:
        overlay.close()


if __name__ == "__main__":
    run()
