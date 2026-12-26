# Jarvis

A Windows desktop voice assistant. Speaks to you, understands what you meant in the
context of what you are currently doing, and acts on it.

Full feature list: `functional_requirements.txt`.

## Current state

Push-to-talk dictation works end to end. Hold right ctrl, speak, release: Deepgram
transcribes you and the text is pasted at your cursor.

Application code:

| Path | Purpose |
|---|---|
| `src/main.py` | Entry point. Owns the capture loop, then invokes the graph |
| `src/graph/state.py` | `JarvisState`, the shared state pool passed between nodes |
| `src/graph/graph.py` | Builds the graph. One file per node |
| `src/graph/paste.py` | Pastes the transcript at the cursor |
| `src/service/stt.py` | Deepgram streaming client |
| `src/service/hotkey.py` | Global hotkey listener, push-to-talk plus approval |
| `src/service/overlay.py` | Win32 layered window that plays the listening GIF |
| `src/service/config.py` | Settings from `.env` |

Data layer, gitignored:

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

## Architecture

### The graph

`src/graph/` holds one file per node. `state.py` defines `JarvisState`, the shared pool
of information nodes read from and write to. `graph.py` wires the nodes together.

State holds information only, never live objects. Shared services are module-level
singletons that nodes import directly: `settings` in `config.py`, `trigger` in
`hotkey.py`. The trigger must be shared because the keyboard library fires once per
key press, so two instances would never see each other's release.

No checkpointer yet.

### Routing and the act loop

Three labels, one LLM call, no supervisor tier above the loop:

| Label | Meaning | Does |
|---|---|---|
| `dictation` | The transcript is the payload | Paste it verbatim |
| `compose` | The transcript is an instruction to write | Paste generated text |
| `act` | The transcript needs a tool the loop owns | Run the agent loop |

`answer` is not a label. A question either needs no tool, which is `compose`, or it
needs one, which is `act`. "Can this be produced from what is already in context"
is the boundary, not "is this a question."

`compose` covers both rewriting a selection and writing from scratch. The only
difference is whether a selection exists, so they should not be separate labels.

`act` is one agent with a tool registry, built like Claude Code: the model's tool
choice is the step, the loop repeats until it stops calling tools. Subagents are a
tool inside that registry, not a layer above it. A subtask becomes a subagent when
it needs its own permission scope, its schemas are too large to keep resident, or
its intermediate output would flood the parent's context. Google Workspace is all
three. Web search is not, so it starts as a plain tool and is promoted only if it
earns it.

The router also runs before an act session starts. While a session is active, an
incoming transcript is the next turn of that session, not a new routing decision.
This is what keeps "which startup?" followed by "Anthropic" from being classified
as dictation.

### Latency and efficiency

Two budgets, not one. dictation and compose stay at one LLM call and paste within
about a second. act is allowed multiple loop turns because the user can leave the
keyboard once they stop talking, and the paste lands wherever the cursor is when
the loop finishes.

- Prompt caching on the stable prefix: system prompt plus tool schemas plus the
  bounded history window. Measured 400ms warm against 2.7s cold, and cold after
  idle is the worst place for the slowest response. Tool schemas must be
  byte-stable, no per-turn state injected into the prefix or the cache misses.
- Bounded history. Two windows, because two different consumers need different
  amounts. The router gets `router_history_turns`, a couple of turns, enough to
  place an elliptical follow-up and no more. The executor gets `history_size`,
  the act loop's session context. Every write to history goes through
  `trim_history`, or the bound is only on paper.
- Lazy tool loading for large servers, the way Claude Code defers MCP tools.
- Parallel tool calls in one turn. Free, it is an API property, and it is the
  whole fan-out story.
- Model tiering only if a measurement says so. Fast small model for tool
  selection, larger model for compose.

### Approvals

Jarvis is interactive, so destructive tools ask before they run. The approval
channel is a separate hotkey, not the transcript, because a misheard "yes" must
not be able to approve a git push. For irreversible operations, push and delete,
the tool reads back the exact command and waits for the approval hotkey. Reads are
never gated.

Fallback on a low-confidence router is `dictation`. This is known-unsafe: it pastes
the literal sentence into whatever window has focus. The fix is a clarify step,
which does not exist yet. Flagged, not fixed.

### Memory node

Memory is not a router label. It is a final node that runs after the task completes
and reviews the whole session, writing anything worth keeping to `src/Memory/`.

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
- One file per node in `src/graph/`.
- Pydantic for typed state, matching the Darwinbox project conventions.
- `uv` for dependency management, `pydantic` for all state.

## Working agreements

- Make the change that was asked for. Do not widen scope, add extra sections, or
  restructure files that were not mentioned.
- If you spot something wrong or inconsistent, say so and let him decide. Do not fix it
  unprompted.
- Do not add placeholder sections or scaffolding that was not requested. If a field is
  unknown, leave it absent rather than writing a TODO.
