"""Tests for src.service.hotkey."""

from service.hotkey import (
    ApprovalHotkey,
    PushToTalkTrigger,
    approval,
    trigger,
    wait_for_decision,
    wait_for_press_or_cancel,
)


def _press(t):
    t._on_press(None)


def _release(t):
    t._on_release(None)


def test_press_sets_the_switch():
    t = PushToTalkTrigger("right ctrl")
    assert not t.is_held()
    _press(t)
    assert t.is_held()


def test_release_clears_the_switch():
    t = PushToTalkTrigger("right ctrl")
    _press(t)
    _release(t)
    assert not t.is_held()


def test_wait_for_press_returns_once_pressed():
    t = PushToTalkTrigger("right ctrl")
    _press(t)
    t.wait_for_press()
    assert t.is_held()


def test_pause_ignores_presses():
    t = PushToTalkTrigger("right ctrl")
    t.set_paused(True)
    _press(t)
    assert not t.is_held()


def test_unpause_resumes_presses():
    t = PushToTalkTrigger("right ctrl")
    t.set_paused(True)
    _press(t)
    t.set_paused(False)
    _press(t)
    assert t.is_held()


def test_pause_clears_an_already_held_switch():
    t = PushToTalkTrigger("right ctrl")
    _press(t)
    t.set_paused(True)
    assert not t.is_held()


def test_release_still_clears_while_paused():
    """The paste shortcut must not leave the switch stuck on."""
    t = PushToTalkTrigger("right ctrl")
    _press(t)
    t.set_paused(True)
    _release(t)
    assert not t.is_held()


def test_force_release_clears_the_switch():
    t = PushToTalkTrigger("right ctrl")
    _press(t)
    t.force_release()
    assert not t.is_held()


def test_start_registers_both_callbacks(fake_keyboard):
    t = PushToTalkTrigger("right ctrl")
    t.start()
    assert fake_keyboard.calls == [
        ("press", "right ctrl"),
        ("release", "right ctrl"),
    ]


def test_module_level_trigger_is_shared():
    from service import hotkey

    assert hotkey.trigger is hotkey.trigger
    assert isinstance(trigger, PushToTalkTrigger)


def test_approval_waits_then_clears_for_the_next_ask():
    a = ApprovalHotkey("right alt")
    a._on_press(None)
    assert a.wait_for_approval() is True
    assert a.was_pressed() is False


def test_approval_was_pressed_is_non_blocking_and_clears():
    a = ApprovalHotkey("right alt")
    assert a.was_pressed() is False
    a._on_press(None)
    assert a.was_pressed() is True
    assert a.was_pressed() is False


def test_approval_start_registers_only_a_press_callback(fake_keyboard):
    ApprovalHotkey("right alt").start()
    assert fake_keyboard.calls == [("press", "right alt")]


def test_module_level_approval_is_shared():
    from service import hotkey

    assert hotkey.approval is hotkey.approval
    assert isinstance(approval, ApprovalHotkey)


def test_wait_for_decision_returns_approved():
    a, r, c = ApprovalHotkey("right alt"), ApprovalHotkey("left alt"), ApprovalHotkey("esc")
    a._on_press(None)
    assert wait_for_decision(a, r, c) == "approved"


def test_wait_for_decision_returns_rejected():
    a, r, c = ApprovalHotkey("right alt"), ApprovalHotkey("left alt"), ApprovalHotkey("esc")
    r._on_press(None)
    assert wait_for_decision(a, r, c) == "rejected"


def test_wait_for_decision_returns_cancelled():
    a, r, c = ApprovalHotkey("right alt"), ApprovalHotkey("left alt"), ApprovalHotkey("esc")
    c._on_press(None)
    assert wait_for_decision(a, r, c) == "cancelled"


def test_wait_for_press_or_cancel_returns_true_when_hotkey_pressed():
    t = PushToTalkTrigger("right ctrl")
    c = ApprovalHotkey("esc")
    _press(t)
    assert wait_for_press_or_cancel(t, c) is True


def test_wait_for_press_or_cancel_returns_false_when_cancelled():
    t = PushToTalkTrigger("right ctrl")
    c = ApprovalHotkey("esc")
    c._on_press(None)
    assert wait_for_press_or_cancel(t, c) is False
