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
| `src/service/memory.py` | Creates the memory store: tiers, vaults |
| `src/service/index.py` | The BM25 index over that store, and retrieval |
| `src/config.py` | Settings from `.env` |

Data layer, gitignored, created by `memory.py` on first run:

| Path | Purpose |
|---|---|
| `src/Memory/user/` | Who he is. Always in context, never retrieved |
| `src/Memory/preference/` | How he wants to be answered. Always in context, never retrieved |
| `src/Memory/project/` | One file per project or topic. Retrieved by BM25 |
| `src/Memory/activity/` | One file per activity or event. Retrieved by BM25 |
| `src/Memory/links.json` | Flat key to URL. The link vault |
| `src/Memory/prompts.json` | Flat key to prompt template |

## Memory model

`src/Memory/` holds one markdown file per topic. **The folder a file sits in is its
tier**, and the tier decides how the file is used. The filename is the memory's name.
The frontmatter carries `description` and `updated`.

```
src/Memory/
  user/             always in context
    user-profile.md
  preference/       always in context
    communication-and-response-style.md
  project/          retrieved only
    sherlock.md
    job-search.md
  activity/         retrieved only
    interview-with-acme.md
```

Why folder-as-tier rather than a `type:` field: the tier cannot go missing or
disagree with itself, and a plain exported folder that declares no type still sorts
correctly. The tier is chosen per file at import time, not by filename.

The `description` is what retrieval matches against. It is not a summary for humans,
write it so it reads well when a single line from it is shown next to a query. Keep it
one line, and lead with the subject: "Pratyush's X" is a wasted prefix, since a term in
more than half the files scores zero IDF.

Two lifetimes, and the split matters:

- **Permanent**, in `src/Memory/`. Facts and preferences that outlive the task.
- **Session**, not in `src/Memory/`. Current topic, people in the thread, in-flight state.

Do not write session state to a memory file. Anything true only for the current
conversation belongs in session context.

Files use `[[relative/path]]` wiki-style links to reference each other, for example
`[[project/sherlock]]` from `user/user-profile.md`.

### Retrieval

Designed, not built. `src/service/index.py` today only parses the frontmatter and
loads every file; there is no ranking and no `search` yet. The design is:

BM25 over three fields, weights name 3, description 3, body 1, with per-field length
normalization. This mirrors Claude Code's own memory search, so the exported files
keep working. A term in the name or description counts triple the same term buried in
a body, which is what lets a one-line description carry a whole file.

Tokenization lowercases, drops stopwords, and strips a conservative set of suffixes so
word forms collapse (`move`/`moving`, `apartment`/`apartments`, `build`/`building`).
Terms in more than half the files are dropped as noise rather than scored.

`search` ranks the `project` and `activity` tiers. `user` and `preference` are always
in context, so ranking them would only let a profile that mentions a word outrank the
file about it.

The index is built at startup and lives in memory. There is no index file on disk, so
there is nothing to go stale. Writing a memory file rebuilds that file's postings.

At this size, around a dozen files, ranking is not load-bearing: loading every body
is about 10K tokens. It becomes the right mechanism as the store grows.

### First run

`src/Memory/` does not exist in a fresh clone. The first thing a user does is point
Jarvis at an exported memory folder, by setting `external_memory` in `.env` (it
defaults to the Downloads folder) and running:

```
uv run python -m src.service.memory
```

Every `.md` under that folder is classified by Gemini into a tier, a kebab-case name,
and a one-line description, then written to `src/Memory/{tier}/{name}.md` with
`description` and `updated` frontmatter. The run also creates `links.json` with empty
placeholders and an empty `prompts.json`.

`updated` is always the date of the import. An export that carries its own date does
not keep it. Re-running overwrites the files it writes, so a hand-edited memory file
is replaced on the next import. Both are known gaps, not intended behavior.


### Rules for editing memory

- One fact per line.
- Append, do not rewrite. If a fact supersedes an older one, keep both and note the
  supersession, so the history stays auditable.
- Date learned facts: `- YYYY-MM-DD: <fact>`
- No speculation, no inferred intent.
- Do not duplicate a fact across files. If it belongs somewhere else, link to it.

## Vaults

`src/Memory/links.json` and `src/Memory/prompts.json` are flat key to value maps, not
nested objects.

A prompt template may contain `{{slot}}` placeholders. Two kinds:

- Vault slots resolve from `src/Memory/links.json`, for example `{{sherlock_demo}}`.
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

Both compose and act reach memory through `src/service/memory.py`. What each passes as
the retrieval query is decided when that node is built, not by the retrieval layer.
Compose may call memory as a tool rather than resolving it before its first call; the
one-call budget in the latency section is about the model round trip, not about how
many local reads precede it.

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

Pratyush's own rules live in `src/Memory/preference/`. The short version, also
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
