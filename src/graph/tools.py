"""The tool registry act exposes to the model.

Each tool is a plain function plus an OpenAI-style schema. Registration is where a
capability is added: no new router label, no new graph edge. Tools are declared in
one stable order and the list is never rebuilt per turn, because the schemas are
the cached prefix and per-turn state injected there would invalidate the cache.

Writes are flagged so the loop can gate them. Reads are never gated.
"""
import subprocess

from graph.state import JarvisState

READ = "read"
WRITE = "write"


class Tool:
    """One entry in the act registry: a schema the model sees, a function it calls."""

    def __init__(self, name, description, parameters, function, access=READ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.function = function
        self.access = access

    @property
    def schema(self):
        """The OpenAI-style function schema the model reads."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def call(self, args: dict):
        return self.function(**(args or {}))


def _open_shell(command: str) -> str:
    """Runs one allowlisted command through the shell."""
    allowed = {
        "outlook", "chrome", "notepad", "explorer",
    }
    name = command.strip().split()[0].lower() if command.strip() else ""
    if name not in allowed:
        return f"not allowlisted: {command}"
    subprocess.Popen([name], shell=True)
    return f"opened {name}"


def _list_directory(path: str) -> str:
    import os

    if not os.path.isdir(path):
        return f"not a directory: {path}"
    return "\n".join(sorted(os.listdir(path)))


def _read_file(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _write_file(path: str, content: str) -> str:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return f"wrote {path}"


def _compose(text: str) -> str:
    """Rewrites or drafts text. Placeholder until the compose node is callable."""
    return text


# Stable order, built once. Add a capability by appending here.
TOOLS = [
    Tool(
        "open_shell",
        "Open an app from the allowlist: outlook, chrome, notepad, explorer.",
        {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
        _open_shell,
        WRITE,
    ),
    Tool(
        "list_directory",
        "List the entries of a folder.",
        {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        _list_directory,
    ),
    Tool(
        "read_file",
        "Read a file from disk.",
        {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        _read_file,
    ),
    Tool(
        "write_file",
        "Write content to a file, overwriting it.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
        _write_file,
        WRITE,
    ),
    Tool(
        "compose",
        "Draft or rewrite text. Reuses the compose node, so act can produce the "
        "same kind of output as the compose route.",
        {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        _compose,
    ),
]

SCHEMAS = [tool.schema for tool in TOOLS]

BY_NAME = {tool.name: tool for tool in TOOLS}


def execute_tool_calls(tool_calls: list[dict]) -> list[dict]:
    """Runs each requested tool and returns one result per call, in order."""
    results = []
    for call in tool_calls:
        name = call.get("name")
        tool = BY_NAME.get(name)
        if tool is None:
            results.append({"name": name, "result": f"unknown tool: {name}"})
            continue
        results.append({"name": name, "result": tool.call(call.get("args", {}))})
    return results


def is_write(call: dict) -> bool:
    """True when the tool touches the machine or the filesystem."""
    tool = BY_NAME.get(call.get("name"))
    return bool(tool) and tool.access == WRITE


def run(state: JarvisState) -> JarvisState:
    """Executes the tool calls the model requested and records the results."""
    tool_calls = state.get("tool_calls") or []
    results = execute_tool_calls(tool_calls)
    return {"tool_results": results}
