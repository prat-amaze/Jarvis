### current stt is not good enough and misses or misunderstands lot of words

### memory retrieval with 5 direct files feed 2000+ tokens since some memory files are very big diluting the actual context required to answer
- **Capped file size at write time:** every file holds at most 25 lines. When one overflows, the merge LLM condenses it or splits it by subtopic (e.g. `darwinbox-assignment` and `darwinbox-assignment-agents`).
- **Replaced word-match top 5 with LLM selection:** compose sees `index.md` (key, description, aliases) and picks files through the `read_memory` tool.
- **No forced quota:** compose reads nothing if nothing in the index fits, at most 3 files per turn, normally over 2 turns.
- **Guarded the tool:** only keys listed in `index.md` are accepted. An unknown key returns the list of valid ones, so the model can retry.
- **Bounded the read loop:** after 2 turns a nudge tells the model to answer. If it keeps asking, the 6th turn runs with no tools bound, so it always ends in text.
- **Kept the essentials always loaded:** the memory prefix (profile, preferences, index) sits in the system message, so those never cost a tool call.
- **Kept the prompt cacheable:** the same tools and system message are used on every turn except the hard-stop one.
- **Trade-off:** reading memory costs one extra LLM call, which adds latency to a voice assistant.

### Dictated text should resolve vault references before it is pasted
Links and prompts live in `vault/links.json` and `vault/prompts.json`, keyed by short names like `sherlock_demo` or `linkedin outreach`. The user should be able to say the name and have the real value pasted in place of it.
- **Two triggers, two vaults:** the user says `link <key>` or `prompt <key>`. `link` reads the link vault, `prompt` reads the prompt vault, so the same word can exist in both without colliding.
- **Keys are spoken, so both sides are normalized:** a key written `sherlock_demo` is matched as `sherlock demo`. Underscores and hyphens become spaces and both sides are lowercased before comparison.
- **Casing is never restored because it is never lost:** the original word is kept as spoken and only a lowercase copy is used for comparison. The vault value arrives correctly cased from the JSON, so there is no re-casing step.
- **Punctuation is stripped for comparison only:** smart formatting puts a period on the last word, so `link LinkedIn.` still has to match the key `linkedin`. A word that does not match keeps its punctuation and is pasted as spoken.
- **Longest key wins:** `linkedin outreach` is tried before `linkedin`, so a key that is a prefix of another does not strand the leftover word in the output.
- **Unknown keys are left alone:** `send link calendly to them` pastes verbatim. Nothing is silently dropped.
- **Only dictation resolves:** the lookup runs when `route == "dictation"`, so compose output is untouched.
- **Vault keys are keyterms for the STT:** every key is passed to Deepgram as a phrase, so `sherlock demo` is heard as `sherlock demo` and not `sherlock deno`.

### currently gemini calls are very slow and take a lot of time

### with free tier both Judge and compose RPM and RPD model limits are getting in way of prompt enhancer