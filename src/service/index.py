from pathlib import Path
from pydantic import BaseModel
import re
import json

MEMORY_ROOT = Path(__file__).resolve().parents[2] / "src" / "Memory"
MEDIA_ROOT = Path(__file__).resolve().parents[2] / "src" / "media"

TIER_ORDER = ("user", "preference", "project", "activity")

##Load
class Memory(BaseModel):
    tier: str          # e.g., "user", "preference", "project", "activity"
    name: str          # e.g., "jarvis-architecture"
    description: str   # from YAML frontmatter
    updated: str       # from YAML frontmatter, the date the file entered the store
    body: str          # everything below the frontmatter

def parse_memory_file(md_file: Path, root: Path = MEMORY_ROOT) -> Memory:
    """Reads one .md file and splits its frontmatter description from its body."""
    raw = md_file.read_text(encoding="utf-8")
    tier = md_file.parent.name
    name = md_file.stem

    description = ""
    updated = ""
    body = raw

    # Split YAML frontmatter if the file starts with '---'
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            frontmatter, body = parts[1], parts[2].strip()
            for line in frontmatter.splitlines():
                if line.startswith("description:"):
                    description = line.split(":", 1)[1].strip().strip('"')
                elif line.startswith("updated:"):
                    updated = line.split(":", 1)[1].strip().strip('"')

    return Memory(tier=tier, name=name, description=description, updated=updated, body=body)

def load_memories(root: Path = MEMORY_ROOT) -> list[Memory]:
    """Loads every .md file inside src/Memory/{tier}/."""
    return [parse_memory_file(f, root) for f in root.rglob("*.md")]

## Tokenize and score
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "has", "have", "how", "i", "in", "is", "it", "my", "of", "on", "or",
    "that", "the", "this", "to", "was", "what", "when", "where", "which",
    "who", "why", "with", "you", "your",
}

def normalize(word: str) -> str:
    """Strips basic suffixes so 'databricks'/'databrick' and 'projects'/'project' match."""
    if len(word) <= 4:
        return word
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word

def tokenize(text: str) -> set[str]:
    """Lowercases text, extracts words, and drops common filler stopwords."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {normalize(w) for w in words if w not in STOPWORDS and len(w) > 1}

def get_always_loaded(memories: list[Memory]) -> list[Memory]:
    """Returns 'user' and 'preference' memories that go into every prompt automatically."""
    return [m for m in memories if m.tier in ("user", "preference")]

def search_memories(
    memories: list[Memory],
    query: str,
    limit: int = 3,
    tiers: tuple[str, ...] = ("project", "activity"),
) -> list[Memory]:
    """Scores searchable memories by matching query words in name (3x), description (3x), and body (1x)."""
    query_words = tokenize(query)
    if not query_words:
        return []

    scored: list[tuple[int, Memory]] = []
    for m in memories:
        if m.tier not in tiers:
            continue

        name_hits = len(query_words & tokenize(m.name))
        desc_hits = len(query_words & tokenize(m.description))
        body_hits = len(query_words & tokenize(m.body))

        score = (name_hits * 3) + (desc_hits * 3) + (body_hits * 1)
        if score > 0:
            scored.append((score, m))

    # Sort highest score first
    scored.sort(key=lambda item: item[0], reverse=True)
    return [m for _, m in scored[:limit]]

## Build Memory context
def build_memory_context(query: str, root: Path = MEMORY_ROOT) -> str:
    """Builds a formatted memory block ready to inject into Gemini's system prompt."""
    memories = load_memories(root)
    always = get_always_loaded(memories)
    relevant = search_memories(memories, query, limit=3)

    sections: list[str] = []

    for m in always + relevant:
        sections.append(f"### [{m.tier.upper()}] {m.name}\n{m.body}")

    return "\n\n".join(sections)

##Creating index.md
def build_index_markdown(root: Path = MEMORY_ROOT) -> str:
    """Renders the store as a markdown table, one row per memory file."""
    memories = load_memories(root)

    rows = []
    for tier in TIER_ORDER:
        for m in sorted(
            (m for m in memories if m.tier == tier),
            key=lambda m: m.name,
        ):
            link = f"{tier}/{m.name}.md"
            rows.append(f"| [{link}]({link}) | {m.description} | {m.updated} |")

    header = "| File | What it holds | Updated |\n|---|---|---|"
    return f"# Memory Index\n\n{header}\n" + "\n".join(rows) + "\n"

def create_index_md(target: Path = MEDIA_ROOT / "index.md", root: Path = MEMORY_ROOT) -> Path:
    """Writes the index of every memory file to target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_index_markdown(root), encoding="utf-8")
    return target

if __name__ == "__main__":
    # test_query = "Write a short intro about my Sherlock project and share my demo link"
    # print(build_memory_context(test_query))

    create_index_md()