import time
from pathlib import Path

from config import settings
from graph.graph import build_graph
from service.hotkey import approval, rejection, trigger, wait_for_decision
from service.overlay import ListeningOverlay, load_gif_frames
from service.sd import MicStream
from service.selection import get_selected_text
from service.stt import LiveTranscriber


def build_resume_input(last_state: dict, awaiting: str, value) -> dict:
    """The invoke() input that resumes a paused act session.

    Carries the whole previous state forward: there is no checkpointer, so
    this is the only way the next invoke() call sees the messages and
    resolutions act already built. Adds whichever field act is waiting on:
    clarifying_transcript for a spoken answer, approval_response for a
    hotkey decision.
    """
    field = "clarifying_transcript" if awaiting == "clarification" else "approval_response"
    return {**last_state, field: value}


def append_history(history: list[dict], transcript: str, output: str, limit: int) -> list[dict]:
    """The router's history with this finished task's turns appended, trimmed to limit.

    Only the instruction and the final answer go in, never the tool calls or
    the mid-task clarifying questions in between: output is empty while a
    task is still paused, so this is only meant to be called once it is not.
    """
    entries = [{"role": "human", "text": transcript}]
    if output:
        entries.append({"role": "ai", "text": output})
    return (history + entries)[-limit:]


def capture_utterance(mic, transcriber, overlay) -> str:
    """Records one push-to-talk utterance and returns its transcript."""
    # Start capturing immediately, then open the socket. Audio spoken while it
    # opens is held and sent the moment it is up, so the connect time costs no
    # words.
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

    # Pause the mic, then let the last blocks reach Deepgram, so the finalize
    # happens after the whole sentence has been sent.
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

    # The mic device is opened once, here, and paused between sessions, so a
    # key press starts capturing at once instead of paying for the device to
    # open. The Deepgram socket is NOT kept open: it is billed per minute, so
    # it is opened per session and closed at the end of it.
    transcriber = LiveTranscriber()
    mic = MicStream(sink=transcriber.push, samplerate=settings.target_rate)
    mic.start()
    mic.pause()

    trigger.start()
    approval.start()
    rejection.start()
    print(f"Ready! Hold '{settings.hotkey}' to dictate (Ctrl+C in terminal to quit)...")

    # No checkpointer yet, so the last invoke() result is kept here by hand.
    # awaiting says what act is paused on, and so which channel to wait on
    # next: None means the next press starts a fresh task. history is
    # separate from that: it survives across finished tasks, not just within
    # one, so the router can place a follow-up like "tighten it".
    last_state: dict = {}
    awaiting = None
    history: list[dict] = []

    try:
        while True:
            if awaiting == "approval":
                decision = wait_for_decision(approval, rejection)
                final = app.invoke(build_resume_input(last_state, awaiting, decision))
            else:
                trigger.wait_for_press()
                transcript = capture_utterance(mic, transcriber, overlay)

                # Pause the hotkey so our own paste shortcut doesn't start a new recording.
                trigger.set_paused(True)
                selection = get_selected_text() #what happens if user deselects text before speaking ends

                if awaiting == "clarification":
                    final = app.invoke(build_resume_input(last_state, awaiting, transcript))
                else:
                    final = app.invoke({"transcript": transcript, "selection": selection, "history": history})

                time.sleep(0.1)
                trigger.set_paused(False)

                # Hide only once the graph is done, so the overlay stays up as a
                # "still working" signal.
                overlay.hide()

            # print(f"final state: {final}")
            last_state = final
            awaiting = final.get("awaiting")
            if not awaiting:
                history = append_history(
                    history, final.get("transcript", ""), final.get("output", ""), settings.router_history_turns
                )
    finally:
        mic.stop()
        overlay.close()


if __name__ == "__main__":
    run()
