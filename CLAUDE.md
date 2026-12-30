# Jarvis

A Windows desktop voice assistant. Speaks to you, understands what you meant in the
context of what you are currently doing, and acts on it.

Full feature list: `project_docs/functional_requirements.txt`.

## Current state

Push-to-talk dictation works end to end. Hold the hotkey (`right ctrl` by default,
`settings.hotkey`), speak, release: Deepgram transcribes you and the text is
pasted at your cursor.

Compose works end to end as well: the router picks it, the model reads memory
through a tool, and the finished text is pasted at the cursor.

Application code:

| Path | Purpose |
|---|---|
| `src/main.py` | Entry point. Owns the capture loop, then invokes the graph |
| `src/graph/state.py` | `JarvisState`, the shared state pool passed between nodes |
| `src/graph/graph.py` | Builds the graph. One file per node |
| `src/graph/router.py` | Picks dictation, compose, or act |
| `src/graph/compose.py` | The compose node, its tool loop, and the memory budget |
| `src/graph/memory_tools.py` | The memory index, the always-on prefix, the `read_memory` tool |
| `src/graph/paste.py` | Pastes the transcript at the cursor, resolving vault references |
| `src/service/stt.py` | Deepgram streaming client |
| `src/service/sd.py` | Mic capture. The callback only enqueues, a consumer thread sends |
| `src/service/hotkey.py` | Global hotkey listener, push-to-talk plus approval |
| `src/service/overlay.py` | Win32 layered window that plays the listening GIF |
| `src/service/selection.py` | Reads the highlighted text via a clipboard round trip |
| `src/memory/memory_schema.py` | Tiers, output models, and the prompts for the memory writer |
| `src/memory/memory_llm.py` | The route and merge calls the memory writer makes |
| `src/memory/memory_files.py` | MemoryFile to and from markdown, and the index writer |
| `src/memory/memory_writer.py` | Wiring: feed exported files through route, merge, apply |
| `src/memory/vault_creation.py` | Creates the link and prompt vaults |
| `src/config.py` | Settings from `.env` |

Data layer, gitignored, created by the memory writer:

| Path | Purpose |
|---|---|
| `Memory/profile/` | Who he is. Always in context, never retrieved |
| `Memory/preference/` | How he wants to be answered. Always in context, never retrieved |
| `Memory/project/` | One file per project or topic. Retrieved by tool |
| `Memory/index.md` | One row per file: key, description, aliases |
| `vault/links.json` | Flat key to URL. The link vault |
| `vault/prompts.json` | Flat key to prompt template |

## Memory model

`Memory/` holds one markdown file per topic. **The folder a file sits in is its
tier**, and the tier decides how the file is used. The filename is the memory's name.
The frontmatter carries `description`, `aliases`, and `updated`.

```
Memory/
  profile/          always in context
    profile.md
  preference/       always in context
    preferences.md
  project/          retrieved only
    sherlock.md
    job-search.md
    about.md
```

Why folder-as-tier rather than a `type:` field: the tier cannot go missing or
disagree with itself, and a plain exported folder that declares no type still sorts
correctly. The tier is chosen per file at import time, not by filename.

The `description` is what the index shows next to a key. It is not a summary for
humans, write it so it reads well when a single line from it is shown next to a
query. Keep it one line, and lead with the subject: "Pratyush's X" is a wasted
prefix, since a term in more than half the files scores zero IDF.

The `aliases` are the other names the user might say for the subject. The writer
reuses an existing file when a description or an alias covers the subject.

Two lifetimes, and the split matters:

- **Permanent**, in `Memory/`. Facts and preferences that outlive the task.
- **Session**, not in `Memory/`. Current topic, people in the thread, in-flight state.

Do not write session state to a memory file. Anything true only for the current
conversation belongs in session context.

### Writing memory

The writer is three calls, all through Gemini, on exported `.md` files:

1. **Route.** Extract durable facts from one exported file and send each to exactly
   one target file. Reuse a name from the index when its description or aliases
   cover the subject. Create a new name only when none does.
2. **Merge.** Write the complete final content of every file that changed. The
   output replaces the file, so a line left out is deleted. Duplicates are kept
   once, a contradicting fact replaces the older one, and every dropped or merged
   line is reported with a reason.
3. **Apply.** Check the merge output against what is on disk, then write it.
   Nothing is written if any check fails.

The writer keeps the file it read in `done.txt`, so a rerun skips it. A failed
file is not marked done, so a rerun retries it. `removed_log.txt` records every
removed line.

A file holds at most 25 lines. The profile and preference files are never split.
The project tier condenses first, then splits by subtopic if it is still over.

### Retrieval

Retrieval is a tool, not a pre-fetch. `read_memory` takes up to three keys copied
from the index and returns the body of each file. The model decides what to read,
so it pays for context only when the request needs it.

Two files are always in context instead: `profile/profile` and
`preference/preferences`. They are in the system message on every request, so
they are dropped from the index the model sees and refused by `read_memory`. The
model never spends a round trip re-reading what it already has.

The index is rewritten from the files on disk after every write, so there is
nothing to go stale. It is also the input the writer's route and merge prompts
read, which is why it stays complete on disk and is filtered only at read time.
Two consumers, two views of one source of truth.

### First run

`Memory/` does not exist in a fresh clone. Point the writer at an exported memory
folder and run:

```
uv run python -m src.memory.memory_writer
```

Every `.md` under that folder is classified by Gemini into a tier, a kebab-case
name, and a one-line description, then written to `Memory/{tier}/{name}.md` with
`description`, `aliases`, and `updated` frontmatter. The run also creates
`vault/links.json` with empty placeholders and an empty `vault/prompts.json`.

`updated` is always the date of the import. An export that carries its own date
does not keep it. Re-running overwrites the files it writes, so a hand-edited
memory file is replaced on the next import. Both are known gaps, not intended
behavior.


### Rules for editing memory

- One fact per line.
- Append, do not rewrite. If a fact supersedes an older one, keep both and note the
  supersession, so the history stays auditable.
- Date learned facts: `- YYYY-MM-DD: <fact>`
- No speculation, no inferred intent.
- Do not duplicate a fact across files. If it belongs somewhere else, link to it.

## Vaults

`vault/links.json` and `vault/prompts.json` are flat key to value maps, not
nested objects.

On the dictation route, the user says `link <key>` or `prompt <key>` and the
matching key is replaced by its value before the text is pasted. The trigger
picks the vault, so `link` reads the link vault and `prompt` reads the prompt
vault. Keys are spoken, so `_` and `-` are treated as spaces and both sides are
lowercased before matching. A key that does not match is left as it was.

## Architecture

### The graph

`src/graph/` holds one file per node. `state.py` defines `JarvisState`, the shared pool
of information nodes read from and write to. `graph.py` wires the nodes together.

State holds information only, never live objects. Shared services are module-level
singletons that nodes import directly: `settings` in `config.py`, `trigger` in
`hotkey.py`. The trigger must be shared because the keyboard library fires once per
key press, so two instances would never see each other's release.

`messages` is the conversation, reduced by `add_messages`. It is the source of truth
for a turn's history, so recent turns are sliced from it rather than kept in a
second list.

No checkpointer yet.

### Audio capture

`src/service/sd.py` captures, `src/service/stt.py` transcribes. Three rules hold
the design together.

**The PortAudio callback must never block.** It runs on a real-time thread with a
deadline, and if it overruns, PortAudio silently discards the audio. A network
send in the callback was the original bug: words went missing during speech with
no error raised. So the callback only enqueues, and a consumer thread does the
sending.

**The Deepgram socket must not stay open while idle.** Deepgram bills per minute
the socket is open, so there is one socket per session, opened in `start()` and
closed in `finish()`. Do not add a keep-alive loop to hold it open. Keep-alive
exists in the SDK to stop an idle socket dying, but it does not reduce billing.
The mic device is a different case: it stays open between sessions, because
opening it costs 0.9 to 1.2s and pausing and resuming costs 0ms.

**The order in `main.py` is load-bearing.** `mic.resume()` runs before
`transcriber.start()`, so audio spoken during the ~1.2s socket connect is held
and flushed when the socket opens. `mic.drain()` runs before
`transcriber.finish()`, so the last audio reaches Deepgram before the finalize.
Swap either pair and the tail of the sentence is lost.

Two counters say what the capture lost, printed every session. `Health.overflows`
counts PortAudio dropping a block, before this code saw the audio.
`BlockQueue.dropped` counts a full queue, between capture and the socket. Both
zero means the audio reached Deepgram whole, so a misheard word is the mic, the
room, or the model, not the pipeline.

Full reference, including the byte math and the two session-boundary races:
`project_docs/stt.md`.

### Routing and the act loop

Three labels, one LLM call, no supervisor tier above the loop:

| Label | Meaning | Does |
|---|---|---|
| `dictation` | The transcript is the payload | Paste it verbatim |
| `compose` | The transcript is an instruction to write | Paste generated text |
| `act` | The transcript needs a tool the loop owns | Run the agent loop |

**Planned: compose is being folded into act.** Only `dictation` and `act` will
survive as routes. The router keeps producing `compose` as a label, but both
`compose` and `act` get sent to the same act agent; the label is kept only to
decide how the finished output is delivered: `compose` writes it (pastes, like
today), `act` speaks it (TTS, once that exists). Not built yet. The compose
node, the compose loop section below, and the table in Current state still
describe the current code, not this plan.

`answer` is not a label. A question either needs no tool, which is `compose`, or it
needs one, which is `act`. "Can this be produced from what is already in context"
is the boundary, not "is this a question."

`compose` covers both rewriting a selection and writing from scratch. The only
difference is whether a selection exists, so they should not be separate labels.

Compose reaches memory through the `read_memory` tool in `src/graph/memory_tools.py`,
not by resolving context before the first call. The retrieval query is whatever the
model decides it needs.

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

### The compose loop

Compose is a cycle in the graph, not a Python loop:

```
compose -> memory_tools -> compose -> ... -> finish -> paste
```

`compose` takes one model turn. `should_continue` sends the turn to the tools while
the model is still asking for them, and to `finish` once it stops. `finish` reads
the last message and sets `final_text` for the paste node.

The tools are bound on every turn, so the cached prefix never changes. Ending the
reading is the job of a nudge, not of the binding. The system prompt states the
budget, and once it is spent the nudge goes out as a human message that restates
the instruction, because by then it is several turns up the history, behind the
tool results.

The budget is soft. A model that ignores the nudge would loop forever, so there is
a hard cap as well, and the last permitted turn runs with no tools bound.

### Latency and efficiency

Two budgets, not one. dictation is one LLM call, the router, and it pastes within
about a second. compose is one LLM call more for every memory read, so a turn that
reads memory takes two or three model calls instead of one. act is allowed multiple
loop turns because the user can leave the keyboard once they stop talking, and the
paste lands wherever the cursor is when the loop finishes.

- Prompt caching on the stable prefix: system prompt plus tool schemas. Measured
  400ms warm against 2.7s cold, and cold after idle is the worst place for the
  slowest response. Tool schemas must be byte-stable, no per-turn state injected
  into the prefix or the cache misses. This is why the tools stay bound on every
  turn and the nudge is a message rather than a change to the request config.
- Bounded history. Recent turns are sliced from `messages` when a consumer needs
  them, so the bound is enforced where the read happens.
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
and reviews the whole session, writing anything worth keeping to `Memory/`.

## Conventions

- Python 3.11, `uv` for dependencies and the virtualenv. Run things with `uv run`.
- `src/` holds everything. Data files live alongside code, not at the repo root.
- Prefer small modules with one responsibility over large files.
- One file per node in `src/graph/`.
- Pydantic for typed state, matching the Darwinbox project conventions.
- `uv` for dependency management, `pydantic` for all state.
- Tests live in `src/tests/`. Run them with `uv run pytest src/tests -q`, or
  `uv run python src/tests/run_all.py` for the verbose summary.
- `project_docs/` holds the written references: `functional_requirements.txt`,
  `problems.md` (what is broken and what was done about it), and `stt.md` (how
  audio becomes text).

## Working agreements

- Make the change that was asked for. Do not widen scope, add extra sections, or
  restructure files that were not mentioned.
- If you spot something wrong or inconsistent, say so and let him decide. Do not fix it
  unprompted.
- Do not add placeholder sections or scaffolding that was not requested. If a field is
  unknown, leave it absent rather than writing a TODO.
- Build with the incremental-co-building skill: one layer at a time, leaves before
  dependents, and stop after every step for review.
- Do not run the whole test suite. Print the command and let him run it and paste the
  output. Running it yourself burns tokens for no gain.
- Do not make live Deepgram calls while testing. It bills per minute and a stray
  replay loop is expensive. Use the fakes in `src/tests/conftest.py`.
