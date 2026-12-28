"""LLM layer of the Jarvis memory writer. Call 1: route."""

import sys
from datetime import date
from pathlib import Path

from langchain_google_genai import ChatGoogleGenerativeAI

from src.memory.memory_schema import MERGE_PROMPT, ROUTE_PROMPT, MergeResult, RouteResult
from config import settings

ROUTE_MODEL = "gemini-helium"
MERGE_MODEL = "gemini-helium"

# ---------------------------------------------------------------- leaf: route


def route(text: str, index: str, today: date) -> RouteResult:
    llm = ChatGoogleGenerativeAI(model=ROUTE_MODEL, api_key=settings.gemini_api_key, thinking_level="medium", timeout=150, max_retries=1)
    structured_llm = llm.with_structured_output(RouteResult)
    user_message = f"INDEX:\n{index}\n\nTODAY: {today}\n\nINPUT:\n{text}"
    return structured_llm.invoke([("system", ROUTE_PROMPT), ("user", user_message)])

# ---------------------------------------------------------------- leaf: merge

def merge(routes: RouteResult, root: Path, index: str, today: date) -> MergeResult:
    # Targeted files, plus "about" so overflow never overwrites it unseen.
    targets = {"project/about": []}
    for r in routes.routes:
        key = f"{r.tier.value}/{r.name}"
        targets.setdefault(key, []).extend(r.facts)

    current = ""
    new = ""
    for key, facts in targets.items():
        path = root / f"{key}.md"
        content = path.read_text(encoding="utf-8") if path.exists() else "(empty)\n"
        current += f"### {key}\n{content}\n"
        for fact in facts:
            new += f"{key}: {fact}\n"

    llm = ChatGoogleGenerativeAI(model=MERGE_MODEL, api_key=settings.gemini_api_key, thinking_level="medium", timeout=150, max_retries=1)
    structured_llm = llm.with_structured_output(MergeResult)
    user_message = f"INDEX:\n{index}\n\nTODAY: {today}\n\nCURRENT:\n{current}\nNEW:\n{new}"
    return structured_llm.invoke([("system", MERGE_PROMPT), ("human", user_message)])


# ---------------------------------------------------------------- try it: python memory_llm.py <file.md>

if __name__ == "__main__":
    text = Path(r"C:\Users\praty\Downloads\Memory\areas\darwinbox-assignment.md").read_text(encoding="utf-8")

    index = ""
    index_path = Path("Memory/index.md")
    if index_path.exists():
        index = index_path.read_text(encoding="utf-8")

    result = RouteResult.model_validate_json(Path("darwinbox.txt").read_text(encoding="utf-8-sig"))
    # print(result)

    merged = merge(result, Path("Memory"), index, date.today())
    print(merged.model_dump_json(indent=2))