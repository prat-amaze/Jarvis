"""Tests for the filesystem tools: open, search, read, close, edit, create, overwrite."""

import os
import time
from types import SimpleNamespace

import graph.filesystem_tools as filesystem_tools_module
from graph.filesystem_tools import (
    close_app, create_file, edit_file, find_files, open_app, read_file, write_file,
)


# ---------------------------------------------------------------- open_app

def test_open_app_calls_startfile_and_confirms(monkeypatch):
    calls = []
    monkeypatch.setattr(filesystem_tools_module.os, "startfile", lambda name: calls.append(name))
    result = open_app.invoke({"name": "notepad.exe"})
    assert calls == ["notepad.exe"]
    assert result == "Opened notepad.exe."


def test_open_app_reports_the_error_when_it_cannot_open(monkeypatch):
    def raise_oserror(name):
        raise OSError("no application associated")

    monkeypatch.setattr(filesystem_tools_module.os, "startfile", raise_oserror)
    result = open_app.invoke({"name": "nope.exe"})
    assert "Could not open nope.exe" in result


# ---------------------------------------------------------------- find_files

def test_find_files_matches_filename_case_insensitively(tmp_path, monkeypatch):
    monkeypatch.setattr(filesystem_tools_module, "SEARCH_ROOTS", [tmp_path])
    (tmp_path / "Resume.pdf").write_text("x")
    (tmp_path / "notes.txt").write_text("x")
    result = find_files.invoke({"query": "resume"})
    assert [p.name for p in result] == ["Resume.pdf"]


def test_find_files_searches_recursively(tmp_path, monkeypatch):
    monkeypatch.setattr(filesystem_tools_module, "SEARCH_ROOTS", [tmp_path])
    nested = tmp_path / "old" / "2023"
    nested.mkdir(parents=True)
    (nested / "resume.pdf").write_text("x")
    result = find_files.invoke({"query": "resume"})
    assert len(result) == 1


def test_find_files_skips_a_missing_root(tmp_path, monkeypatch):
    monkeypatch.setattr(filesystem_tools_module, "SEARCH_ROOTS", [tmp_path / "does-not-exist"])
    assert find_files.invoke({"query": "anything"}) == []


def test_find_files_sorts_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(filesystem_tools_module, "SEARCH_ROOTS", [tmp_path])
    older = tmp_path / "older.txt"
    newer = tmp_path / "newer.txt"
    older.write_text("x")
    newer.write_text("x")
    old_time = time.time() - 100
    os.utime(older, (old_time, old_time))
    result = find_files.invoke({"query": ".txt"})
    assert [p.name for p in result] == ["newer.txt", "older.txt"]


def test_find_files_caps_to_max_results(tmp_path, monkeypatch):
    monkeypatch.setattr(filesystem_tools_module, "SEARCH_ROOTS", [tmp_path])
    monkeypatch.setattr(filesystem_tools_module, "MAX_RESULTS", 2)
    for i in range(3):
        (tmp_path / f"match{i}.txt").write_text("x")
    result = find_files.invoke({"query": "match"})
    assert len(result) == 2


# ---------------------------------------------------------------- read_file

def test_read_file_returns_the_text_content(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("hello world", encoding="utf-8")
    assert read_file.invoke({"path": str(f)}) == "hello world"


def test_read_file_refuses_env_files(tmp_path):
    f = tmp_path / ".env"
    f.write_text("SECRET=1", encoding="utf-8")
    assert "Refusing" in read_file.invoke({"path": str(f)})


def test_read_file_refuses_env_variant_files(tmp_path):
    f = tmp_path / ".env.production"
    f.write_text("SECRET=1", encoding="utf-8")
    assert "Refusing" in read_file.invoke({"path": str(f)})


def test_read_file_reports_a_missing_file(tmp_path):
    missing = tmp_path / "missing.txt"
    assert "No such file" in read_file.invoke({"path": str(missing)})


def test_read_file_reports_a_non_text_file(tmp_path):
    f = tmp_path / "binary.dat"
    f.write_bytes(b"\xff\xfe\x00\x01")
    assert "isn't a text file" in read_file.invoke({"path": str(f)})


# ---------------------------------------------------------------- close_app

def test_close_app_runs_taskkill_and_confirms(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(filesystem_tools_module.subprocess, "run", fake_run)
    result = close_app.invoke({"name": "notepad.exe"})
    assert calls == [["taskkill", "/IM", "notepad.exe"]]
    assert result == "Closed notepad.exe."


def test_close_app_reports_the_error_on_failure(monkeypatch):
    def fake_run(args, **kwargs):
        return SimpleNamespace(returncode=128, stdout="", stderr='ERROR: The process "x.exe" not found.')

    monkeypatch.setattr(filesystem_tools_module.subprocess, "run", fake_run)
    result = close_app.invoke({"name": "x.exe"})
    assert "Could not close x.exe" in result
    assert "not found" in result


# ---------------------------------------------------------------- edit_file

def test_edit_file_replaces_every_occurrence(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("todo: a\ntodo: a\n", encoding="utf-8")
    result = edit_file.invoke({"path": str(f), "old_text": "todo: a", "new_text": "todo: b"})
    assert result == f"Updated {f}."
    assert f.read_text(encoding="utf-8") == "todo: b\ntodo: b\n"


def test_edit_file_reports_when_the_text_is_not_found(tmp_path):
    f = tmp_path / "notes.txt"
    f.write_text("hello", encoding="utf-8")
    result = edit_file.invoke({"path": str(f), "old_text": "missing", "new_text": "x"})
    assert "Could not find" in result
    assert f.read_text(encoding="utf-8") == "hello"  # untouched


def test_edit_file_refuses_env_files(tmp_path):
    f = tmp_path / ".env"
    f.write_text("SECRET=1", encoding="utf-8")
    result = edit_file.invoke({"path": str(f), "old_text": "SECRET=1", "new_text": "SECRET=2"})
    assert "Refusing" in result


def test_edit_file_reports_a_missing_file(tmp_path):
    missing = tmp_path / "missing.txt"
    result = edit_file.invoke({"path": str(missing), "old_text": "a", "new_text": "b"})
    assert "No such file" in result


# ---------------------------------------------------------------- create_file

def test_create_file_writes_new_content(tmp_path):
    f = tmp_path / "todo.txt"
    result = create_file.invoke({"path": str(f), "content": "buy milk"})
    assert result == f"Created {f}."
    assert f.read_text(encoding="utf-8") == "buy milk"


def test_create_file_refuses_to_overwrite(tmp_path):
    f = tmp_path / "todo.txt"
    f.write_text("existing", encoding="utf-8")
    result = create_file.invoke({"path": str(f), "content": "new"})
    assert "already exists" in result
    assert f.read_text(encoding="utf-8") == "existing"  # untouched


def test_create_file_creates_missing_parent_folders(tmp_path):
    f = tmp_path / "notes" / "todo.txt"
    create_file.invoke({"path": str(f), "content": "buy milk"})
    assert f.read_text(encoding="utf-8") == "buy milk"


# ---------------------------------------------------------------- write_file

def test_write_file_overwrites_existing_content(tmp_path):
    f = tmp_path / "todo.txt"
    f.write_text("old", encoding="utf-8")
    result = write_file.invoke({"path": str(f), "content": "new"})
    assert result == f"Wrote {f}."
    assert f.read_text(encoding="utf-8") == "new"


def test_write_file_creates_a_new_file(tmp_path):
    f = tmp_path / "todo.txt"
    write_file.invoke({"path": str(f), "content": "buy milk"})
    assert f.read_text(encoding="utf-8") == "buy milk"


def test_write_file_creates_missing_parent_folders(tmp_path):
    f = tmp_path / "notes" / "todo.txt"
    write_file.invoke({"path": str(f), "content": "buy milk"})
    assert f.read_text(encoding="utf-8") == "buy milk"
