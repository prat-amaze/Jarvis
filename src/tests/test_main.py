"""Tests for the pure helpers main.py's loop uses to carry state between invoke() calls."""

from main import build_resume_input


def test_build_resume_input_adds_the_clarifying_answer():
    last_state = {"transcript": "email the team", "messages": ["m1"]}
    result = build_resume_input(last_state, "clarification", "the Sherlock project")
    assert result == {"transcript": "email the team", "messages": ["m1"], "clarifying_transcript": "the Sherlock project"}


def test_build_resume_input_adds_the_approval_decision():
    last_state = {"transcript": "delete the file"}
    result = build_resume_input(last_state, "approval", True)
    assert result == {"transcript": "delete the file", "approval_response": True}
