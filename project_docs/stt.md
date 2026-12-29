# STT: how your voice becomes text

This is the reference for `src/service/stt.py` (the Deepgram socket) and
`src/service/sd.py` (the microphone capture). Everything here was established by
reading the code, reading the Deepgram and sounddevice SDKs, and measuring.

The short version: the bug that dropped words was never Deepgram. It was a
network send sitting on PortAudio's real-time thread. Everything else in the
design follows from taking that send off that thread.

---

## The path your voice takes

```
mic hardware
  → PortAudio callback  (real-time thread, must never block)
  → BlockQueue          (bounded handoff, drops oldest if full)
  → consumer thread     (slow work happens here)
  → transcriber.push()  (a network send to Deepgram)
  → Deepgram socket
  → transcript text
```

Each arrow is a place audio can be lost. The counters exist so you can tell
which one.

---

## PortAudio and the real-time callback

`sd.InputStream(callback=...)` hands you audio on a thread PortAudio owns. It
gives you a deadline: your callback must return within the time it takes to
capture the next block (50 ms here). If you take longer, PortAudio does not
raise an error and does not queue the audio. It **throws it away**.

### The measurement that found the bug

The old code called `transcriber.push()` (a blocking network send) directly
from the callback. To see what that costs, a callback was made to sleep 200 ms
per block:

- expected: 19 blocks
- actual: **4 blocks**
- 3 of them flagged as overflow
- about **0.8 seconds of speech gone, no exception raised**

The audio vanished silently. That is what "words during speech" was.

### The fix

Split it. The callback does one thing and returns:

```python
def _on_audio(self, indata, frames, time_info, status) -> None:
    self.health.note(status)
    self.blocks.put(indata.tobytes())
```

The consumer thread does the slow part. The callback can no longer overrun its
deadline no matter how slow the network is.

---

## The block queue: producer and consumer

`BlockQueue` is a bounded `queue.Queue` with two rules.

**Rule 1: `put()` never waits.** It uses `put_nowait`. If the queue is full it
drops the **oldest** block and puts the new one. Dropping the oldest keeps the
stream near real time, which is what live transcription needs. Blocking there
would re-create the original bug.

**Rule 2: every drop is counted.** `q.dropped` increments. A nonzero count
means the consumer could not keep up, so audio was lost between capture and the
socket.

`MAX_BLOCKS = 20` blocks of 50 ms is one second of slack between the mic and
the consumer.

---

## The two ways audio dies, and how to tell them apart

| Counter | Meaning | Where it is lost |
|---|---|---|
| `Health.overflows` | PortAudio reported a dropped block | Before this code ever saw the audio |
| `BlockQueue.dropped` | The queue was full and evicted a block | Between capture and the socket |

**Both zero means the audio reached Deepgram whole.** So if a word is wrong, it
is not the pipeline — it is the mic, the room, or Deepgram's model.

`main.py` prints both every session:

```
capture clean: 0 overflows, 0 dropped
```

---

## The numbers

`MicStream(sink=transcriber.push, samplerate=settings.target_rate)` with
`target_rate = 16000`.

| Setting | Value | Meaning |
|---|---|---|
| `samplerate` | 16000 | samples per second |
| `channels` | 1 | mono, downmixed from the stereo mic array |
| `dtype` | int16 | 2 bytes per sample |
| `blocksize` | 800 | samples per callback = 50 ms of audio |
| `device` | None | the system default input at the moment of opening |

The math that follows from 16 kHz mono int16:

- one second of audio = 16000 × 2 = 32000 bytes
- one block = 800 samples = 1600 bytes = 50 ms
- 20 blocks in the queue = 1 second of slack

### Why samplerate has to match Deepgram

The bytes are sent raw (`encoding="linear16"`, no resampling anywhere in the
path). The mic captures at 16 kHz, and `stt.py` tells Deepgram 16 kHz. If those
disagreed, Deepgram would read the audio at the wrong pitch and speed. That is
why there is one setting, `target_rate`, used in both places.

### channels

`channels=1` is mono. Your "Microphone Array (Realtek)" is a stereo device, but
`channels=1` asks PortAudio to downmix it. Two channels would double the bytes
per block and shift all the timing by 2×.

### device

`device=None` means "whatever the system default is **when the stream is
opened**". This is resolved once, in `_get_stream_parameters`
(`sounddevice.py:2733`):

```python
if device is None:
    device = default.device
device = _get_device_id(device, kind, raise_on_error=True)
```

`pause()` and `resume()` only call `Pa_StopStream`/`Pa_StartStream` on the
existing stream, so they never re-resolve. Nothing in the codebase ever passes
a `device`, so it is always the system default.

---

## The Deepgram socket

```python
self._ctx = dg.listen.v1.connect(
    model=settings.model,          # "nova-3"
    language=settings.language,    # "en"
    encoding="linear16",
    sample_rate=str(settings.target_rate),
    channels="1",
    smart_format="true",
    interim_results="true",
    keyterm=list(settings.keyterms) + vault_key_terms(),
)
self._conn = self._ctx.__enter__()
```

The context manager is entered manually so the socket stays open until
`finish()` closes it explicitly.

Events registered on it:

| Event | What it means |
|---|---|
| `EventType.MESSAGE` | A message from Deepgram (results, metadata, the finalize reply) |
| `EventType.CLOSE` | The socket closed and the SDK's receiver thread finished |
| `EventType.ERROR` | Something went wrong |

The SDK's receiver loop (`deepgram/listen/v1/socket_client.py:182-199`):

```python
try:
    for raw_message in self._websocket:
        ...
        self._emit(EventType.MESSAGE, parsed)
except Exception as exc:
    self._emit(EventType.ERROR, exc)
finally:
    self._emit(EventType.CLOSE, None)
```

`CLOSE` is emitted strictly **after** every `MESSAGE`. That ordering is what
makes `_done` useful as a cross-session guard.

### The three methods

| Method | What it does |
|---|---|
| `start()` | Opens the socket, registers the callbacks, starts the receiver thread, flushes any held audio |
| `push(pcm_bytes)` | Sends one block of audio |
| `finish()` | Sends the finalize, waits for the reply, closes the socket, returns the transcript |

### Interim vs final

Deepgram sends rough drafts (`is_final=False`) and locked-in sentences
(`is_final=True`). Only finals are kept:

```python
if text and getattr(msg, "is_final", False):
    self._parts.append(text)
```

The finals are joined with a single space at the end.

### `keyterm`

Vault keys are passed as Deepgram keyterms, so `sherlock demo` is heard as
`sherlock demo` and not `sherlock deno`.

---

## The two races

Both lose the tail of your sentence, and they are different bugs. Confusing
them is how you end up fixing one and still hearing the problem.

### Race A: audio written to the socket AFTER the finalize

TCP preserves order, so the only question that matters is: **was the audio
written to the socket before the finalize was written to the socket?**

Your audio is not in one place at release time. It is either in the queue, or
in the consumer thread's hands mid-send:

```
mic → BlockQueue → consumer thread → send_media() → socket
```

At the moment you release the hotkey, the last word ("script") is usually
still in one of those two places. Without a wait, the timeline is:

| time | what happens |
|---|---|
| 1200 ms | you release the hotkey. Last block ("script") is in the queue. |
| 1201 ms | `mic.pause()` — no new blocks. |
| 1202 ms | `finish()` calls `send_finalize()`. **The finalize goes onto the socket.** |
| 1208 ms | the consumer thread picks up "script" and sends it. |

Deepgram receives:

```
[audio ... write a python][Finalize][audio ... script]
```

The finalize arrives first, so Deepgram finalizes as "write a python" and
"script" is lost.

**What decided this:** thread scheduling, not design. The main thread does not
have to wake up from a queue `get()`, so it usually wins the race.

**The fix is `drain()`**, which waits for the queue to be empty **and**
`_in_flight == 0` (no block claimed by the consumer but not yet sent). Then the
wire order is guaranteed:

```
[audio ... write a python][audio ... script][Finalize]
```

Note `drain()` does **not** wait for Deepgram to acknowledge the audio. It only
waits for our own thread to finish writing. Because TCP preserves order,
"written first" is enough — no network round trip, no waiting on Deepgram.

### Race B: the socket closed before Deepgram's final result came back

The old code did `time.sleep(0.25)` after the finalize and hoped. Deepgram
replies to a finalize with a message marked `from_finalize`, and it arrives
after every result of the session, so it is an exact boundary rather than a
guess:

```python
if getattr(msg, "from_finalize", False):
    self._session_done.set()
```

`finish()` waits on that event, with a hard ceiling of `FINALIZE_TIMEOUT = 3.0`
seconds so a missing marker can never hang the session.

Both fixes are needed. `drain()` alone would still close the socket on a guess.

---

## `_done` vs `_session_done`

They look redundant and are not.

| | Set by | Means | Used for |
|---|---|---|---|
| `_session_done` | the `from_finalize` reply | Deepgram has handed over the last transcript of this session | Waiting for the text. This is what makes the output correct. |
| `_done` | `EventType.CLOSE` | The socket is closed and the SDK's receiver thread has finished | The cross-session guard. |

`_session_done` cannot cover the cross-session window. It only proves Deepgram
sent the finalize reply. It does not prove the receiver thread is finished. So
if a late `Results` message from the previous socket landed after `start()`
cleared `_parts` for the next session, you would get one stray sentence from
the previous dictation pasted into the current one.

`_done` closes that window, because `CLOSE` is emitted strictly after every
`MESSAGE` (see the SDK loop above). Waiting on it guarantees the old session's
thread can never deliver another message.

Two notes on `_done`:

- `self._ctx.__exit__()` already blocks until the TCP connection terminates
  (`websockets`' `close()` waits for the closing handshake), so by the time we
  reach `self._done.wait(timeout=2.0)` the socket is already down and the event
  is normally already set. The wait is belt-and-braces and returns instantly in
  practice.
- Its return value is ignored, so it cannot fail the session. If the socket
  dies badly and `CLOSE` never fires, you wait 2 s and carry on with whatever
  text arrived.

---

## The pending buffer

Opening the socket takes about 1.2 s. The mic is resumed **before** the socket
is opened, so audio starts flowing immediately, and whatever is spoken during
the connect is held and flushed the moment the socket is up:

```python
def push(self, pcm_bytes: bytes) -> None:
    if self._conn:
        self._conn.send_media(pcm_bytes)
    else:
        self._pending.append(pcm_bytes)
```

`start()` flushes it after the connection is live:

```python
for block in self._pending:
    self._conn.send_media(block)
self._pending.clear()
```

**Careful:** `start()` must not clear `_pending` before this flush. It once did,
and every word spoken during the connect was silently dropped. The flush is
what clears it.

---

## Cost

Deepgram bills **per minute while the socket is open**. So:

- an idle socket held open between sessions is billed for every minute it sits there
- `send_keep_alive()` exists to stop Deepgram killing an idle connection after ~30 s of silence, but it does not reduce billing

**Therefore: one socket per session.** Opened in `start()`, closed in
`finish()`. Billing tracks speech rather than uptime.

This is the reason the socket is not kept warm, unlike the mic.

---

## Latency

| Thing | Cold | Warm |
|---|---|---|
| Mic device | 0.9 – 1.2 s to open | 0 ms to pause/resume |
| Deepgram socket | ~1.2 s to connect | not applicable, per session |

The mic stays open between sessions so a key press starts capturing at once.
The socket cannot do the same, because of the billing above. Instead the
connect time is hidden behind the user's speech using the pending buffer.

The order in `main.py` matters:

```python
mic.reset()
mic.resume()          # capture starts now
transcriber.start()   # socket opens now, ~1.2s, audio is held meanwhile
```

---

## The warm mic, and what it costs

Holding the device open buys the 0 ms start. It also **freezes which device it
is**, because the device is resolved once at open (see `device` above).

| Scenario | What happens |
|---|---|
| Plug in output-only headphones | Default input unchanged, Jarvis keeps using the laptop mic. Fine. |
| Plug in a headset with its own mic | Default input usually changes, **Jarvis does not follow**. |
| Unplug the mic it is bound to | The device vanishes, the stream is dead. No recovery path. |

Nothing detects this. `Health.overflows` counts buffer overflows only, so it
stays at zero through a device swap and the report still says "capture clean"
while nothing is being captured.

The fix would be a device-list check on `resume()` that reopens the stream when
the default has changed. That keeps the instant start in the common case and
pays the cold open only on the sessions where something actually changed. Not
built yet.

---

## `_in_flight` and `_flight_lock`

`_in_flight` counts blocks that the consumer has taken off the queue but has
not yet handed to the sink. It is what lets `drain()` know that an empty queue
is not enough.

`_flight_lock` guards that counter, because the consumer writes it and
`drain()` reads it. `self._in_flight += 1` is three bytecodes, not one atomic
operation, and the lock also gives the reader a happens-before edge.

The lock must **never** be taken on the callback thread. A lock can block, and
a blocking callback is the original bug this whole module exists to fix. That
is why the counter is incremented on the consumer side, not in `_on_audio`.

### A race that is still open

There is a narrow window in `_consume`:

```python
block = self.blocks.get(timeout=POLL_SECONDS)   # block leaves the queue
...
with self._flight_lock:
    self._in_flight += 1                         # only now it is counted
```

In that window the block is **neither** in the queue **nor** counted as in
flight. If `drain()` samples there, it sees `in_flight == 0` and
`blocks.empty() == True` and returns early — and the last block gets sent
after the finalize, which is exactly the failure `drain()` exists to prevent.

The window is microseconds wide and the existing test passes because the
consumer thread gets a head start, but the sampling is most likely to land
there exactly when it matters: the last block of a session.

The fix is to claim the block *before* removing it from the queue:

```python
with self._flight_lock:
    self._in_flight += 1
    try:
        block = self.blocks.get(timeout=POLL_SECONDS)
    except queue.Empty:
        self._in_flight -= 1
        continue
```

Not done yet.

---

## Deepgram was cleared first

Before any of this was blamed on the capture path, Deepgram was tested on its
own:

- generated speech samples, replayed through both the batch (`transcribe_file`)
  and the live streaming path
- a 166-word continuous utterance came back word-for-word in count through the
  streaming path
- a chunk-size sweep (10 ms to 300 ms blocks) made no difference

Deepgram does not drop words from clean streaming input. That is why the
debugging went into the capture path.

---

## Open problems

| Problem | State |
|---|---|
| `leetcode` is heard as `leak`, with and without the keyterm | Open. That key is not earning its place. Keyterms like `darwinbox` and `sherlock demo` only help because they are in the list at all. |
| The mic does not follow a device change | Open. See the warm-mic trade-off above. |
| The `_in_flight` window in `drain()` | Open. See above. |
| The Deepgram socket leaks if an exception fires between `transcriber.start()` and `transcriber.finish()` | Open. `main.py` has no `finally` around the transcriber. `mic.stop()` is in a `finally`, the socket is not. |
| `MicStream.stop()` has no test | Open. It is the shutdown path and the one that releases the device handle. |
| The `_pending` clear bug that dropped connect-time audio | Fixed. `start()` no longer clears the buffer before the flush. |
