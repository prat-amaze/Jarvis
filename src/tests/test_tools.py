"""Tests for the act tool registry."""

from types import SimpleNamespace

import pytest

from graph import tools
from graph.tools import (
    BY_NAME,
    SCHEMAS,
    TOOLS,
    execute_tool_calls,
    is_write,
    run,
)


class FakeTool:
    """Records that it was called, so tests never touch the machine."""

    def __init__(self, name, access=tools.READ, result="done"):
        self.name = name
        self.access = access
        self.result = result
        self.calls = []

    def call(self, args):
        self.calls.append(args)
        return self.result

    @property
    def schema(self):
        return {"type": "function", "function": {"name": self.name}}


@pytest.fixture
def registry(monkeypatch):
    """Swaps the real registry for two fake tools, one read and one write."""
    read_tool = FakeTool("read_thing")
    write_tool = FakeTool("write_thing", tools.WRITE)
    monkeypatch.setattr(tools, "TOOLS", [read_tool, write_tool])
    monkeypatch.setattr(
        tools, "BY_NAME", {read_tool.name: read_tool, write_tool.name: write_tool}
    )
    return SimpleNamespace(read=read_tool, write=write_tool)


def test_every_tool_exposes_a_schema_with_name_and_parameters():
    for tool in TOOLS:
        assert tool.schema["type"] == "function"
        function = tool.schema["function"]
        assert function["name"] == tool.name
        assert function["description"]
        assert "properties" in function["parameters"]


def test_schemas_are_built_once_in_a_stable_order():
    names = [schema["function"]["name"] for schema in SCHEMAS]
    assert names == [tool.name for tool in TOOLS]
    assert names == sorted(names, key=names.index)


def test_by_name_covers_every_registered_tool():
    assert set(BY_NAME) == {tool.name for tool in TOOLS}


def test_writes_are_flagged_and_reads_are_not():
    assert is_write({"name": "open_shell", "args": {}}) is True
    assert is_write({"name": "write_file", "args": {}}) is True
    assert is_write({"name": "read_file", "args": {}}) is False
    assert is_write({"name": "list_directory", "args": {}}) is False


def test_unknown_tool_is_not_a_write():
    assert is_write({"name": "nope", "args": {}}) is False


def test_execute_tool_calls_returns_one_result_per_call(registry):
    results = execute_tool_calls(
        [
            {"name": "read_thing", "args": {"path": "a"}},
            {"name": "write_thing", "args": {"path": "b", "content": "c"}},
            {"name": "missing", "args": {}},
        ]
    )
    assert [r["name"] for r in results] == ["read_thing", "write_thing", "missing"]
    assert results[0]["result"] == "done"
    assert "unknown tool: missing" in results[2]["result"]
    assert registry.read.calls == [{"path": "a"}]
    assert registry.write.calls == [{"path": "b", "content": "c"}]


def test_run_executes_the_requested_calls_and_records_them(registry):
    state = {"tool_calls": [{"name": "read_thing", "args": {"path": "a"}}]}
    assert run(state) == {
        "tool_results": [{"name": "read_thing", "result": "done"}]
    }
    assert registry.read.calls == [{"path": "a"}]


def test_run_with_no_tool_calls_records_nothing(registry):
    assert run({}) == {"tool_results": []}
    assert registry.read.calls == []
    assert registry.write.calls == []


def test_open_shell_rejects_a_command_outside_the_allowlist(monkeypatch):
    import subprocess

    launched = []
    monkeypatch.setattr(
        tools.subprocess, "Popen", lambda *a, **k: launched.append(a)
    )
    assert "not allowlisted" in tools._open_shell("rm -rf build")
    assert launched == []


def test_open_shell_runs_an_allowlisted_app(monkeypatch):
    launched = []
    monkeypatch.setattr(tools.subprocess, "Popen", lambda *a, **k: launched.append(a))
    assert tools._open_shell("outlook") == "opened outlook"
    assert len(launched) == 1


def test_open_shell_handles_an_empty_command(monkeypatch):
    assert "not allowlisted" in tools._open_shell("")


def test_compose_is_registered_so_act_can_reuse_the_compose_path():
    assert "compose" in BY_NAME
    assert BY_NAME["compose"].access == tools.READ
