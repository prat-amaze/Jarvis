import time
from pathlib import Path

from config import settings
from graph.graph import build_graph
from service.hotkey import trigger
from service.overlay import ListeningOverlay, load_gif_frames
from service.sd import MicStream
from service.selection import get_selected_text
from service.stt import LiveTranscriber


def run() -> None:
    gif = Path(__file__).resolve().parent / "media" / "jarvis_listening.gif"
    frames, duration_ms = load_gif_frames(gif)
    overlay = ListeningOverlay(frames, duration_ms, scale=0.6)

    app = build_graph()

    # The mic device is opened once, here, and paused between sessions, so a
    # key press starts capturing at once instead of paying for the device to
    # open. The Deepgram socket is NOT kept open: it is billed per minute, so
    # it is opened per session and closed at the end of it.
    transcriber = LiveTranscriber()
    mic = MicStream(sink=transcriber.push, samplerate=settings.target_rate)
    mic.start()
    mic.pause()

    trigger.start()
    print(f"Ready! Hold '{settings.hotkey}' to dictate (Ctrl+C in terminal to quit)...")

    try:
        while True:
            trigger.wait_for_press()

            # Start capturing immediately, then open the socket. Audio spoken
            # while it opens is held and sent the moment it is up, so the
            # connect time costs no words.
            mic.reset()
            mic.resume()

            overlay.show()

            transcriber.start()

            # started_at = time.monotonic()
            while trigger.is_held():
                # if time.monotonic() - started_at >= settings.max_utterance_seconds:
                #     trigger.force_release()
                #     break
                time.sleep(0.05)

            # Pause the mic, then let the last blocks reach Deepgram, so the
            # finalize happens after the whole sentence has been sent.
            mic.pause()
            mic.drain()
            print(mic.report())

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
        mic.stop()
        overlay.close()


if __name__ == "__main__":
    run()
