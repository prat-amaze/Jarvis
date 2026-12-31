import time
import uuid
from pathlib import Path

from config import settings
from graph.graph import build_graph
from service.hotkey import approval, rejection, trigger, wait_for_decision
from service.overlay import ListeningOverlay, load_gif_frames
from service.sd import MicStream
from service.selection import get_selected_text
from service.stt import LiveTranscriber


def build_resume_input(awaiting: str, value) -> dict:
    """The invoke() input that resumes a paused act session. The checkpointer supplies the rest."""
    field = "clarifying_transcript" if awaiting == "clarification" else "approval_response"
    return {field: value}


def capture_utterance(mic, transcriber, overlay) -> str:
    """Records one push-to-talk utterance and returns its transcript."""
    # Start capturing before opening the socket, so connect time costs no words.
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

    # Pause capture, then flush remaining audio before finalizing.
    mic.pause()
    mic.drain()
    print(mic.report())

    transcript = transcriber.finish()
    print(f"📝 Transcript: {transcript}\n")
    return transcript


def run() -> None:
    gif = Path(__file__).resolve().parent / "media" / "jarvis_listening.gif"
    frames, duration_ms = load_gif_frames(gif)
    overlay = ListeningOverlay(frames, duration_ms, scale=0.6)

    app = build_graph()

    # The mic device opens once and stays paused between sessions.
    transcriber = LiveTranscriber()
    mic = MicStream(sink=transcriber.push, samplerate=settings.target_rate)
    mic.start()
    mic.pause()

    trigger.start()
    approval.start()
    rejection.start()
    print(f"Ready! Hold '{settings.hotkey}' to dictate (Ctrl+C in terminal to quit)...")

    # One thread for the whole run: generated once here, never per invoke. The
    # checkpointer keys all persisted state off it, so a fresh process means a
    # fresh thread_id and nothing carries over from before the restart.
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    awaiting = None

    try:
        while True:
            if awaiting == "approval":
                decision = wait_for_decision(approval, rejection)
                final = app.invoke(build_resume_input(awaiting, decision), config)
            else:
                trigger.wait_for_press()
                transcript = capture_utterance(mic, transcriber, overlay)

                # Pause the hotkey so our own paste shortcut doesn't start a new recording.
                trigger.set_paused(True)
                selection = get_selected_text()  # TODO: deselecting before speech ends?

                if awaiting == "clarification":
                    final = app.invoke(build_resume_input(awaiting, transcript), config)
                else:
                    final = app.invoke(
                        {"transcript": transcript, "selection": selection, "model_turns": 0}, config
                    )

                time.sleep(0.1)
                trigger.set_paused(False)

                # Keep the overlay up until the graph finishes.
                overlay.hide()

            # print(f"final state: {final}")
            awaiting = final.get("awaiting")
    finally:
        mic.stop()
        overlay.close()


if __name__ == "__main__":
    run()
