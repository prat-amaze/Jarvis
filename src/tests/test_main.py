"""Tests for the pure helpers main.py's loop uses to carry state between invoke() calls."""

from main import append_history, build_resume_input


def test_append_history_adds_the_instruction_and_the_answer():
    result = append_history([], "write an email", "the email text", limit=10)
    assert result == [
        {"role": "human", "text": "write an email"},
        {"role": "ai", "text": "the email text"},
    ]


def test_append_history_omits_the_ai_turn_when_there_is_no_output():
    # Dictation never sets output: nothing was generated, only pasted.
    result = append_history([], "the deployment finished", "", limit=10)
    assert result == [{"role": "human", "text": "the deployment finished"}]


def test_append_history_trims_to_the_limit():
    history = [{"role": "human", "text": "old turn"}]
    result = append_history(history, "new instruction", "new answer", limit=2)
    assert result == [
        {"role": "human", "text": "new instruction"},
        {"role": "ai", "text": "new answer"},
    ]


def test_append_history_keeps_old_turns_that_still_fit():
    history = [{"role": "human", "text": "turn one"}, {"role": "ai", "text": "answer one"}]
    result = append_history(history, "turn two", "answer two", limit=4)
    assert result == [
        {"role": "human", "text": "turn one"},
        {"role": "ai", "text": "answer one"},
        {"role": "human", "text": "turn two"},
        {"role": "ai", "text": "answer two"},
    ]


def test_build_resume_input_adds_the_clarifying_answer():
    last_state = {"transcript": "email the team", "messages": ["m1"]}
    result = build_resume_input(last_state, "clarification", "the Sherlock project")
    assert result == {"transcript": "email the team", "messages": ["m1"], "clarifying_transcript": "the Sherlock project"}


def test_build_resume_input_adds_the_approval_decision():
    last_state = {"transcript": "delete the file"}
    result = build_resume_input(last_state, "approval", True)
    assert result == {"transcript": "delete the file", "approval_response": True}
