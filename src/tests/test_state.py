"""Tests for the bounded history window."""

from graph.state import trim_history


def _turns(count):
    return [{"role": "user", "text": f"turn {index}"} for index in range(count)]


def test_trim_history_keeps_the_newest_turns():
    trimmed = trim_history(_turns(10), 3)
    assert [turn["text"] for turn in trimmed] == ["turn 7", "turn 8", "turn 9"]


def test_trim_history_leaves_a_short_history_alone():
    trimmed = trim_history(_turns(2), 5)
    assert len(trimmed) == 2


def test_trim_history_handles_an_empty_history():
    assert trim_history([], 5) == []


def test_trim_history_with_a_zero_limit_drops_everything():
    assert trim_history(_turns(10), 0) == []


def test_trim_history_does_not_mutate_the_input():
    history = _turns(10)
    trim_history(history, 3)
    assert len(history) == 10
