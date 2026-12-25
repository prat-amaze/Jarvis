# Jarvis

A Windows desktop voice assistant. Speaks to you, understands what you meant in the
context of what you are currently doing, and acts on it.

Full feature list: `functional_requirements.txt`.

## Current state

Data layer only. No application code yet, `src/main.py` is still a hello-world.

What exists:

| Path | Purpose |
|---|---|
| `src/Memory/` | Persistent memory, one markdown file per topic |
| `src/Memory/index.md` | Index of every memory file |
| `src/Memory/profile.md` | Who Pratyush is: employment, location, technical background |
| `src/Memory/preferences.md` | How he wants the assistant to respond, channel rules, dictation cleanup |
| `src/Memory/areas/*.md` | One file per project or topic (sherlock, job-search, loki, darwinbox-assignment, ...) |
| `src/links.json` | Flat key to URL. The link vault |
| `src/prompts.json` | Flat key to prompt template |

## Memory model

Claude Code style. `src/Memory/` holds one markdown file per topic, each with
YAML frontmatter carrying `name` and `description`.

The `description` is what a retrieval step matches against to decide which files are
relevant. It is not a summary for humans, write it so it reads well when a single line
from it is shown next to a query. Keep it one line.

Two tiers, and the split matters:

- **Permanent**, in `src/Memory/`. Facts and preferences that outlive the task.
- **Session**, not in `src/Memory/`. Current topic, people in the thread, in-flight state.

Do not write session state to a memory file. Anything true only for the current
conversation belongs in session context.

Files use `[[relative/path]]` wiki-style links to reference each other, for example
`[[areas/sherlock]]` from `profile.md`.

### Rules for editing memory

- One fact per line.
- Append, do not rewrite. If a fact supersedes an older one, keep both and note the
  supersession, so the history stays auditable.
- Date learned facts: `- YYYY-MM-DD: <fact>`
- No speculation, no inferred intent.
- Do not duplicate a fact across files. If it belongs somewhere else, link to it.

## Vaults

`src/links.json` and `src/prompts.json` are flat key to value maps, not nested objects.

A prompt template may contain `{{slot}}` placeholders. Two kinds:

- Vault slots resolve from `src/links.json`, for example `{{sherlock_demo}}`.
- Runtime slots come from the utterance, for example `{{topic}}`.

## Style

Pratyush's own rules live in `src/Memory/preferences.md`. The short version, also
worth applying to your own output and code:

- Direct. Low tolerance for padding, caveats, filler phrasing.
- Concise and high-signal.
- **No em-dashes. Use commas.**
- Casual but intellectually engaged.
- He asks for confirmation before code is written or tools are used, to avoid token spend.
- Wants to be grilled on technical topics, calibrated to AI engineering depth rather than
  traditional backend engineering depth.

## Conventions

- Python 3.11, `uv` for dependencies and the virtualenv. Run things with `uv run`.
- `src/` holds everything. Data files live alongside code, not at the repo root.
- Prefer small modules with one responsibility over large files.
- Pydantic for typed state, matching the Darwinbox project conventions.
- `uv` for dependency management, `pydantic` for all state.

## Working agreements

- Make the change that was asked for. Do not widen scope, add extra sections, or
  restructure files that were not mentioned.
- If you spot something wrong or inconsistent, say so and let him decide. Do not fix it
  unprompted.
- Do not add placeholder sections or scaffolding that was not requested. If a field is
  unknown, leave it absent rather than writing a TODO.
