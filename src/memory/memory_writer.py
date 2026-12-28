"""Wiring: feed every exported .md file through route -> merge -> apply.

Usage: python memory_writer.py <export-folder>
"""

import sys
import time
from datetime import date
from pathlib import Path

from src.memory.memory_files import apply_merge
from src.memory.memory_llm import merge, route

from src.memory.vault_creation import create_links_json, create_prompts_json

ROOT = Path(__file__).resolve().parents[2]   # ...\Jarvis
MEMORY = ROOT / "Memory"
DONE = ROOT / "done.txt"
REMOVED_LOG = ROOT / "removed_log.txt"
WAIT_SECONDS = 5  # stays under 5 requests per minute


def update_memory(file: Path) -> None:
    text = file.read_text(encoding="utf-8-sig")
    index = ""
    if (MEMORY / "index.md").exists():
        index = (MEMORY / "index.md").read_text(encoding="utf-8")

    routes = route(text, index, date.today())
    if not routes.routes:  # nothing worth keeping, so skip the merge request
        return

    merged = merge(routes, MEMORY, index, date.today())
    apply_merge(MEMORY, routes, merged, date.today())

    with REMOVED_LOG.open("a", encoding="utf-8") as log:
        for removed in merged.removed:
            log.write(f"{file} | {removed.reason} | {removed.line}\n")


if __name__ == "__main__":
    done = []
    if DONE.exists():
        done = DONE.read_text(encoding="utf-8").splitlines()

    # An error stops the loop. The failed file is not marked done, so a rerun retries it.
    external_memory= r"C:\Users\praty\Downloads\Memory"
    for file in Path(external_memory).rglob("*.md"):
        if str(file) in done:
            continue
        print("processing", file)
        update_memory(file)
        with DONE.open("a", encoding="utf-8") as f:
            f.write(f"{file}\n")
        time.sleep(WAIT_SECONDS)

    links_path = ROOT / "vault" / "links.json"
    if not links_path.exists(): create_links_json()

    prompts_path= ROOT / "vault" / "prompts.json"
    if not prompts_path.exists(): create_prompts_json()
    
