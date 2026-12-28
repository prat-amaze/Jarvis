"""File layer of the Jarvis memory writer: MemoryFile <-> markdown on disk."""

from datetime import date
from pathlib import Path

from src.memory.memory_schema import MemoryFile, RouteResult, MergeResult

# ---------------------------------------------------------------- leaf: render


def render(memory: MemoryFile, today: date) -> str:
    text = "---\n"
    text += f"description: {memory.description}\n"
    text += f"aliases: {', '.join(memory.aliases)}\n"
    text += f"updated: {today}\n"
    text += "---\n"
    for line in memory.lines:
        text += f"- {line}\n"
    return text


# ---------------------------------------------------------------- leaf: parse


def parse(path: Path) -> MemoryFile:
    """Tier and name come from the path: <root>/<tier>/<name>.md"""
    parts = path.read_text(encoding="utf-8").split("---\n", 2)
    header = parts[1]
    body = parts[2]

    meta = {}
    for line in header.splitlines():
        key, value = line.split(":", 1)
        meta[key] = value.strip()

    aliases = []
    if meta["aliases"]:
        aliases = meta["aliases"].split(", ")

    lines = []
    for line in body.splitlines():
        lines.append(line.removeprefix("- "))

    return MemoryFile(
        tier=path.parent.name,
        name=path.stem,
        description=meta["description"],
        aliases=aliases,
        lines=lines,
    )

# ---------------------------------------------------------------- dependent: index

def build_index(root: Path) -> None:
    """Rewrite <root>/index.md from the files on disk, one row per file."""
    rows = "| Key  | Description | Aliases |\n"
    rows += "| --- | --- | --- |\n"
    for path in sorted(root.glob("*/*.md")):
        memory = parse(path)
        aliases = ", ".join(memory.aliases)
        rows += f"| {path.parent.name}/{memory.name} | {memory.description} | {aliases} |\n"
    (root / "index.md").write_text(rows, encoding="utf-8")

# ---------------------------------------------------------------- dependent: apply

def apply_merge(root: Path, routes: RouteResult, merged: MergeResult, today: date) -> None:
    """Check the merge output, then write it. Writes nothing if any check fails."""
    sent = ["project/about"]
    for r in routes.routes:
        sent.append(f"{r.tier.value}/{r.name}")

    new_lines = []
    for memory in merged.files:
        new_lines += memory.lines
    removed_lines = []
    for removed in merged.removed:
        removed_lines.append(removed.line)

    problems = []
    for memory in merged.files:
        key = f"{memory.tier.value}/{memory.name}"
        path = root / f"{key}.md"
        if not path.exists():
            continue
        if key not in sent:
            problems.append(f"{key} exists but was never sent to merge")
            continue
        for line in parse(path).lines:
            if line not in new_lines and line not in removed_lines:
                problems.append(f"{key} would lose: {line}")

    if problems:
        raise ValueError("Nothing written:\n" + "\n".join(problems))

    for memory in merged.files:
        path = root / memory.tier.value / f"{memory.name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(memory, today), encoding="utf-8")
    build_index(root)

mem = Path(__file__).resolve().parents[2] / "Memory"
build_index(mem)