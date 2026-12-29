"""Pastes the transcript wherever your cursor is, resolving vault references on the way."""
import json
import string
import time
from pathlib import Path

import keyboard
import pyperclip

from config import settings
from graph.state import JarvisState

VAULT_DIR = Path(__file__).resolve().parents[2] / "vault"

LINK_TRIGGER = "link"
PROMPT_TRIGGER = "prompt"


# ---------------------------------------------------------------- leaf: matching

def comparable(word: str) -> str:
    """A word reduced to what matching cares about: no punctuation, no case."""
    return word.strip(string.punctuation).lower()


def key_words(key: str) -> list[str]:
    """The words of a vault key: lowercase, with underscores and hyphens as spaces.

    A key written as sherlock_demo is spoken as sherlock demo, so both sides
    are reduced to the same list of words before they are compared.
    """
    return comparable(key).replace("_", " ").replace("-", " ").split()


def load_vault(path: Path) -> dict[str, str]:
    """One vault file as a lookup table.

    Keys become lowercase words, so a key written as sherlock_demo is looked up
    as sherlock demo. The longest key comes first, so a key whose words start
    with another key's words still wins.
    """
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    table = {" ".join(key_words(key)): value for key, value in raw.items()}
    return dict(sorted(table.items(), key=lambda item: len(item[0].split()), reverse=True))


LINKS = load_vault(VAULT_DIR / "links.json")
PROMPTS = load_vault(VAULT_DIR / "prompts.json")


def vault_key_terms() -> list[str]:
    """The vault keys as phrases, so the names are heard the way they are written."""
    terms = set()
    for table in (LINKS, PROMPTS):
        terms.update(table.keys())
    return sorted(terms)


# ---------------------------------------------------------------- dependent: resolve

def _word_count(key: str) -> int:
    """How many words a normalized key is made of."""
    return len(key.split(" "))


def _match(words: list[str], index: int, table: dict[str, str]):
    """The value for a trigger at index, and how many words it spans."""
    # Longest key first, so a key whose words start with another key's words
    # still wins, whatever order the table is in.
    for key, value in sorted(table.items(), key=lambda item: _word_count(item[0]), reverse=True):
        span = words[index + 1:index + 1 + _word_count(key)]
        if len(span) != _word_count(key):
            continue
        if [comparable(word) for word in span] == key.split(" "):
            return value, _word_count(key)
    return None


def resolve(text: str, links: dict[str, str], prompts: dict[str, str]) -> str:
    """Replaces "link <key>" and "prompt <key>" with the value from the vault.

    A trigger word that no key follows is left as it was, and so is every word
    that is not part of a match.
    """
    tables = {LINK_TRIGGER: links, PROMPT_TRIGGER: prompts}
    words = text.split(" ")
    out: list[str] = []
    index = 0
    while index < len(words):
        table = tables.get(comparable(words[index]))
        found = _match(words, index, table) if table is not None else None
        if found is None:
            out.append(words[index])
            index += 1
            continue
        value, span = found
        out.append(value)
        index += 1 + span
    return " ".join(out)


# ---------------------------------------------------------------- dependent: node

def paste(state: JarvisState) -> JarvisState:
    """Copies the text to the clipboard and pastes it at the cursor."""
    text = state.get("final_text") or state.get("transcript", "")
    if not text:
        return {}

    # Only dictation runs the vault lookup. Compose writes its own text.
    if state.get("route") == "dictation":
        text = resolve(text, LINKS, PROMPTS)

    pyperclip.copy(text)
    time.sleep(settings.paste_settle_ms / 1000)
    keyboard.send(settings.paste_keystroke)
    return {}


if __name__ == "__main__":
    import sys

    sample = " ".join(sys.argv[1:]) or "Just thinking of testing this entire refactored Jarvis' Deepgram layer and sound device layer including capture and also the Deepgram itself. And how the audio is being right now summarized. We'll also try a few things like link linkedin, link Gmail, link phone number, Link my name."
    print(resolve(sample, LINKS, PROMPTS))
