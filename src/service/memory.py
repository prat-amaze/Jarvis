from datetime import date
from pathlib import Path
from typing import Literal
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from src.config import settings
import json

Tier = Literal["user", "preference", "project", "activity"]

LINK_PLACEHOLDERS = {
    "portfolio": "",
    "email": "",
    "linkedin": "",
    "github": "",
    "leetcode": "",
    "blogspace": "",
}

external_memory = settings.external_memory
project_root = Path(__file__).resolve().parents[2]
memory_root = project_root / "src" / "Memory"


def create_links_json(links: dict[str, str] = LINK_PLACEHOLDERS) -> Path:
    target_path = memory_root / "links.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(links, indent=4), encoding="utf-8")
    return target_path


def create_prompts_json() -> Path:
    target_path = memory_root / "prompts.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps({}, indent=4), encoding="utf-8")
    return target_path


class MemoryMeta(BaseModel):
    tier: Tier = Field(
        description=(
            "Category folder. user: stable facts about the person. "
            "preference: how the assistant should behave. "
            "project: a body of work that persists, with artifacts behind it. "
            "activity: an episode in a running timeline, the person doing "
            "something over time."
        )
    )
    name: str = Field(description="Short kebab-case filename without .md (e.g., job-search).")
    description: str = Field(description="One-sentence summary of what this memory file contains.")


SYSTEM_PROMPT = """You classify personal notes into exactly one of four memory tiers for a personal AI assistant.

THE FOUR TIERS

user
  Stable facts about the person: identity, employer, location, education, technical background, career history.
  Test: would this note still be true and useful a year from now?

preference
  Rules about how the assistant should behave and how output should be shaped: tone, formatting bans, confirmation requirements, document conventions.
  Test: does this tell the assistant HOW to do something, rather than what is true?

project
  A body of work that persists and has artifacts behind it: a codebase, a system, a product, an assignment with an architecture and a build status.
  Test: is there something being BUILT or MAINTAINED, with design, code, or a spec behind it?

activity
  An episode in a running timeline: a move, a lease, an interview loop, a job search campaign, a decision made along the way.
  Test: is this the person DOING something over time, a dated sequence of occurrences, rather than a thing being built?

THE DECISIVE TEST

Ask: is this a thing being built, or the person doing something over time?

  Built thing -> project.  Person doing something over time -> activity.

A job search is an activity, not a project: nothing is being built, only a sequence of applications, interviews, outreach, and decisions.
An apartment move is an activity: a lease and a set of steps, not a codebase.
A system you built at work is a project: it has an architecture and code behind it.

A note that logs dated happenings, interview rounds, applications, or a chain of events belongs in activity even when the events are substantial.

THE NAME

A short kebab-case slug of the subject: no extension, no dates, no filler words.
Keep the source filename when it is already a clean slug (job-search.md -> job-search).
Prefer the specific subject over a generic label: a note about one named system takes that system's name, not "work-project".
Never prefix with the person's name.

THE DESCRIPTION

One sentence, on one line.
Lead with the subject, not the person: "Pratyush's X" wastes the prefix, because a term in most files scores nothing.
Say what the note holds, not what the person wants from it.
"""


llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    api_key=settings.gemini_api_key,
).with_structured_output(MemoryMeta)


def classify_markdown(content: str, source_name: str = "") -> MemoryMeta:
    """Sends raw markdown to Gemini and returns structured tier, name, and description."""
    parts = []
    if source_name:
        parts.append(f"Source file: {source_name}")
    parts.append("Note content:")
    parts.append(content)
    return llm.invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content="\n\n".join(parts)),
        ]
    )


def save_memory_file(meta: MemoryMeta, body: str, root: Path = memory_root) -> Path:
    """Writes src/Memory/{tier}/{name}.md with YAML frontmatter and original body."""
    target = root / meta.tier / f"{meta.name}.md"
    target.parent.mkdir(parents=True, exist_ok=True)

    today = date.today().isoformat()
    formatted = (
        "---\n"
        f"description: {json.dumps(meta.description)}\n"
        f"updated: {today}\n"
        "---\n\n"
        f"{body.strip()}\n"
    )
    target.write_text(formatted, encoding="utf-8")
    return target


def ingest_external_memory(source_dir: Path = external_memory, dry_run: bool = False) -> None:
    """Finds all .md files recursively, classifies each with Gemini, and saves to src/Memory/{tier}/."""
    md_files = list(source_dir.rglob("*.md"))
    print(f"Found {len(md_files)} markdown files in {source_dir}\n")

    for md_file in md_files:
        content = md_file.read_text(encoding="utf-8").strip()
        if not content:
            continue

        meta = classify_markdown(content, source_name=md_file.name)
        print(f"📄 {md_file.name}  -->  {meta.tier}/{meta.name}.md")
        print(f"   Description: {meta.description}")

        if not dry_run:
            saved = save_memory_file(meta, content)
            print(f"   ✅ Saved to {saved}\n")


if __name__ == "__main__":
    # Run with dry_run=True first to preview classifications without writing files
    ingest_external_memory(dry_run=False)
    create_links_json(LINK_PLACEHOLDERS)
    create_prompts_json()