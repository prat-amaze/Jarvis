### 1. current stt is not good enough and misses or misunderstands lot of words

### 2. memory retrieval with 5 direct files feed 2000+ tokens since some memory files are very big diluting the actual context required to answer
- **Capped file size at write time:** every file holds at most 25 lines. When one overflows, the merge LLM condenses it or splits it by subtopic (e.g. `darwinbox-assignment` and `darwinbox-assignment-agents`).
- **Replaced word-match top 5 with LLM selection:** compose sees `index.md` (key, description, aliases) and picks files through the `read_memory` tool.
- **No forced quota:** compose reads nothing if nothing in the index fits, at most 3 files per turn, normally over 2 turns.
- **Guarded the tool:** only keys listed in `index.md` are accepted. An unknown key returns the list of valid ones, so the model can retry.
- **Trade-off:** reading memory costs one extra LLM call, which adds latency to a voice assistant.
- **Bounded the read loop:** after 2 turns a nudge tells the model to answer. If it keeps asking, the 6th turn runs with no tools bound, so it always ends in text.
- **Kept the essentials always loaded:** the memory prefix (profile, preferences, index) sits in the system message, so those never cost a tool call.
- **Kept the prompt cacheable:** the same tools and system message are used on every turn except the hard-stop one.
- **Still open:** the cap counts lines, not tokens, and the model packs several facts into one line. Fix: limit words per line in the route and merge prompts, or cap tokens in code.

### 3. with free tier both Judge and compose RPM and RPD model limits are getting in way of prompt enhancer