"""The retrieval layer for compose and act: the index, the always-on memory, and the read tool."""

from pathlib import Path

from langchain_core.tools import tool

MEMORY = Path(__file__).resolve().parents[2] / "Memory"
MAX_KEYS = 3

# These two are in the system message on every request, so they are never
# listed in the index and never read back.
ALWAYS_ON = ("profile/profile", "preference/preferences")

INDEX_HEADER = "| Key  | Description | Aliases |"
INDEX_DIVIDER = "| --- | --- | --- |"


# ---------------------------------------------------------------- leaf: read

def _body(text: str) -> str:
    """The content of a memory file, without its frontmatter block."""
    if text.startswith("---\n"):
        parts = text.split("---\n", 2)
        if len(parts) == 3:
            return parts[2].strip()
    return text.strip()


def read_memory_file(key: str) -> str:
    """The body of one memory file, given its index key."""
    path = MEMORY / f"{key}.md"
    return _body(path.read_text(encoding="utf-8"))


def index_rows() -> list[str]:
    """The index rows that can be retrieved, always-on files excluded."""
    index_path = MEMORY / "index.md"
    if not index_path.exists():
        return []
    rows = index_path.read_text(encoding="utf-8").splitlines()[2:]  # skip header and divider
    kept = []
    for row in rows:
        parts = row.split("|")
        if len(parts) < 2:
            continue
        key = parts[1].strip()
        if key and key not in ALWAYS_ON:
            kept.append(row)
    return kept


# ---------------------------------------------------------------- dependent: prefix

def load_memory_prefix() -> str:
    """The memory that is always in context: the index, then the always-on files.

    The index goes in so the model knows which keys it can ask for with
    read_memory. The always-on files go in whole, because asking for them
    would cost a round trip for content the model already has.
    """
    parts = []

    rows = index_rows()
    if rows:
        table = "\n".join([INDEX_HEADER, INDEX_DIVIDER] + rows)
        parts.append(
            "## Memory index\n\n"
            "Call read_memory with keys copied from this index to load more about the user.\n\n"
            f"{table}"
        )

    for key in ALWAYS_ON:
        path = MEMORY / f"{key}.md"
        if path.exists():
            parts.append(f"## {key}\n\n{read_memory_file(key)}")

    return "\n\n".join(parts)


# ---------------------------------------------------------------- dependent: tool

@tool
def read_memory(keys: list[str]) -> str:
    """Read up to 3 memory files about the user.

    keys: entries copied exactly from the memory index in the system prompt,
    e.g. ["project/about", "project/Sherlock"]. Only call this when a description or alias in the
    index fits the request.
    """
    if len(keys) > MAX_KEYS:
        return f"Too many keys. Pick at most {MAX_KEYS}."

    valid = [row.split("|")[1].strip() for row in index_rows()]

    result = ""
    invalid_keys = []
    for key in keys:
        if key not in valid:
            invalid_keys.append(key)
            continue
        result += f"### {key}\n{read_memory_file(key)}\n"

    if invalid_keys:
        result += f"\nNo such keys: {', '.join(invalid_keys)}. Here's a list of valid keys: {', '.join(valid)}\n"
    return result
