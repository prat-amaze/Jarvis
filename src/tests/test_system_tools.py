"""Tests for the system control tools: lock, volume, sleep, shutdown, screenshot."""

from datetime import datetime as real_datetime
from types import SimpleNamespace

import graph.system_tools as system_tools_module
from graph.system_tools import (
    lock_screen, mute_volume, set_volume, shutdown_pc, sleep_pc, take_screenshot,
)


# ---------------------------------------------------------------- lock_screen

def test_lock_screen_calls_lock_workstation(monkeypatch):
    calls = []
    fake_windll = SimpleNamespace(user32=SimpleNamespace(LockWorkStation=lambda: calls.append("locked")))
    monkeypatch.setattr(system_tools_module.ctypes, "windll", fake_windll)
    result = lock_screen.invoke({})
    assert calls == ["locked"]
    assert result == "Locked the screen."


# ---------------------------------------------------------------- volume

def test_mute_volume_sends_the_media_key(monkeypatch):
    sent = []
    monkeypatch.setattr(system_tools_module, "keyboard", SimpleNamespace(send=lambda key: sent.append(key)))
    result = mute_volume.invoke({})
    assert sent == ["volume mute"]
    assert result == "Toggled mute."


def test_set_volume_sets_the_level(monkeypatch):
    device = SimpleNamespace(volume_percent=None)
    monkeypatch.setattr(system_tools_module, "AudioUtilities", SimpleNamespace(GetSpeakers=lambda: device))
    result = set_volume.invoke({"level": 42})
    assert device.volume_percent == 42
    assert result == "Volume set to 42."


def test_set_volume_rejects_values_below_range():
    assert "between 1 and 100" in set_volume.invoke({"level": 0})


def test_set_volume_rejects_values_above_range():
    assert "between 1 and 100" in set_volume.invoke({"level": 101})


# ---------------------------------------------------------------- sleep_pc

def test_sleep_pc_calls_set_suspend_state(monkeypatch):
    calls = []
    fake_windll = SimpleNamespace(powrprof=SimpleNamespace(SetSuspendState=lambda *a: calls.append(a)))
    monkeypatch.setattr(system_tools_module.ctypes, "windll", fake_windll)
    result = sleep_pc.invoke({})
    assert calls == [(False, True, False)]
    assert result == "Sleeping."


# ---------------------------------------------------------------- shutdown_pc

def test_shutdown_pc_runs_shutdown_and_confirms(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(system_tools_module.subprocess, "run", fake_run)
    result = shutdown_pc.invoke({})
    assert calls == [["shutdown", "/s", "/t", "0"]]
    assert result == "Shutting down."


def test_shutdown_pc_reports_the_error_on_failure(monkeypatch):
    def fake_run(args, **kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="Access is denied.")

    monkeypatch.setattr(system_tools_module.subprocess, "run", fake_run)
    result = shutdown_pc.invoke({})
    assert "Could not shut down" in result
    assert "Access is denied" in result


# ---------------------------------------------------------------- take_screenshot

def test_take_screenshot_saves_to_the_given_path(tmp_path, monkeypatch):
    saved = []
    monkeypatch.setattr(
        system_tools_module, "ImageGrab",
        SimpleNamespace(grab=lambda: SimpleNamespace(save=lambda path: saved.append(path))),
    )
    target = tmp_path / "shot.png"
    result = take_screenshot.invoke({"path": str(target)})
    assert saved == [str(target)]
    assert result == f"Saved screenshot to {target}."


def test_take_screenshot_creates_missing_parent_folders_for_a_given_path(tmp_path, monkeypatch):
    monkeypatch.setattr(
        system_tools_module, "ImageGrab",
        SimpleNamespace(grab=lambda: SimpleNamespace(save=lambda path: None)),
    )
    target = tmp_path / "shots" / "shot.png"
    take_screenshot.invoke({"path": str(target)})
    assert target.parent.exists()


def test_take_screenshot_defaults_to_a_timestamped_file_under_screenshot_dir(tmp_path, monkeypatch):
    saved = []
    monkeypatch.setattr(system_tools_module, "SCREENSHOT_DIR", tmp_path / "Jarvis Screenshots")
    monkeypatch.setattr(
        system_tools_module, "ImageGrab",
        SimpleNamespace(grab=lambda: SimpleNamespace(save=lambda path: saved.append(path))),
    )

    class FixedDateTime:
        @staticmethod
        def now():
            return real_datetime(2024, 1, 1, 12, 0, 0)

    monkeypatch.setattr(system_tools_module, "datetime", FixedDateTime)
    result = take_screenshot.invoke({})
    expected = str(tmp_path / "Jarvis Screenshots" / "2024-01-01 12-00-00.png")
    assert saved == [expected]
    assert result == f"Saved screenshot to {expected}."
    assert (tmp_path / "Jarvis Screenshots").exists()
