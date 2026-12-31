"""Tests for the pure helpers main.py's loop uses to resume a paused act session."""

from main import build_resume_input


def test_build_resume_input_adds_the_clarifying_answer():
    result = build_resume_input("clarification", "the Sherlock project")
    assert result == {"clarifying_transcript": "the Sherlock project"}


def test_build_resume_input_adds_the_approval_decision():
    result = build_resume_input("approval", True)
    assert result == {"approval_response": True}
