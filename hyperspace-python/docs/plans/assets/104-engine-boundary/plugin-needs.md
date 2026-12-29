# What the DAW plugin needs from the engine

For the plugin ([`hyperspace-vst/`](../../../../../hyperspace-vst/README.md), JUCE and C++). This is the engine's
side as built; where it and the code disagree, the code wins
(`hyperspace/surface/`, `hyperspace/surface/wire/`). The protocol facts are
also in ARCHITECTURE's "Control API" row and its `surface/blob.py` and
`surface/wire/` rows.

The protocol is `hyperspace.control/1`. Every message is one JSON object in
one ZeroMQ message part (UTF-8). Everything below is additive to
`hyperspace.control/1`: a client that ignores fields it does not know keeps
working as fields are added.

## 1. Finding the engine

The engine writes a discovery file, `~/.hyperspace/control/control.json`
(the `control` device's `dir`; the folder is mode 0700, the file 0600):

```json
{
 "proto": "hyperspace.control/1",
 "pid": 4989,
 "token": "5f5d2a1b7ff68cd7bfa64d21bbc92475",
 "roles": ["performer", "plugin"],
 "cmd": "ipc:///Users/me/.hyperspace/control/cmd.sock",
 "events": "ipc:///Users/me/.hyperspace/control/events.sock",
 "feed": "ipc:///Users/me/.hyperspace/control/feed.sock"
}
```

- No file, or a `pid` that is not running: no engine. Say "engine not
  running", retry every few seconds, never block.
- The token changes at every engine start. Read the file again after a
  `token` refusal or a lost connection.
- With `transport = "tcp"` the three endpoints are `tcp://127.0.0.1:<port>`.
  Use them as given.

## 2. Sockets and threading

| Socket | Kind | Connect to | What |
|---|---|---|---|
| requests | `DEALER` | `cmd` | `hello`, `snapshot`, `describe`, `subscribe`, `batch`, `ping`, `bye`; each answered once, carrying the `ask` you sent |
| events | `SUB`, subscribe `"E"` | `events` | the event feed: `E` then one JSON object |
| feed | `SUB`, `ZMQ_CONFLATE` 1, subscribe your `topic` | `feed` | your fast feed: your topic then `{"ids": {...}}`, the newest only |

- **Never touch ZeroMQ, JSON or the engine from the audio thread.** Run all
  three sockets on one non-audio thread (the message thread with a
  `juce::Timer` at 20–50 Hz polling with `ZMQ_DONTWAIT`, or a worker thread
  with `zmq::poll`). Hand values to the audio thread through atomics or a
  lock-free FIFO.
- **Never block the host's main thread on the engine.** `getStateInformation`
  is synchronous: answer it from a blob you already hold (§5).
- A request is answered in the engine's next frame or two (a `batch` lands in
  the scene-setter slot). Time out at about 5 s and treat the engine as gone.
- `LINGER` 0 on every socket, so closing never waits.
- A request over the server's `MAX_BYTES` drops your connection: 1 MiB on
  `main` today, 64 KB once the server hardening lands (it then says
  `max_bytes` and `max_commands` in the `welcome`; read them from there). A
  patch blob is at most 60 KB as a request carries it (`blob.PATCH_MAX`:
  the text as a JSON string escaped to ASCII, each character outside ASCII
  six bytes), so a `patch_in` request fits in 64 KB; the largest loadable
  patch in the library is about 11 KB. Send the blob exactly as `patch_out`
  gave it; escaping it to ASCII or not is the plugin's choice, since the
  engine measures the escaped form either way.

## 3. Saying hello

```json
{"op": "hello", "ask": 1, "proto": "hyperspace.control/1", "token": "5f5d…",
 "name": "daw", "role": "plugin", "instance": "main", "wait": true, "refuse_questions": true}
```

```json
{"op": "welcome", "ask": 1, "proto": "hyperspace.control/1", "build": "…",
 "client": "daw", "role": "plugin", "topic": "9a3f0c1b2d4e",
 "events": "ipc://…/events.sock", "feed": "ipc://…/feed.sock"}
```

- `client` is your id for this session (`daw`, or `daw.2` when another
  instance holds `daw`). Every batch names it, and every undo step you make is
  labelled `daw: …`.
- `instance` (**required of the plugin**): an id of 1 to 32 letters, digits,
  `_` or `-`, the same at every run. The plugin's lanes are named by it (see
  the host's lanes, below). Hyperspace's own plugin always says `main`, so a
  patch saved with its slots mapped finds them from any project; the same
  instance saying hello again ends its older session, so one drives at a time. A bad one is refused (`bad-value`).
- `wait: true`: this hello ends nobody's session. While a live session has the
  instance it is refused (`held`): say so, and ask again now and then. Leave
  it out only when the person asked for this plugin to take over.
- `refuse_questions: true`: where a command would ask the person a question
  (a Replace/Keep), it is refused instead. The plugin has no sheet to ask
  with.
- A refusal is `{"op": "refusal", "ask": 1, "refusal": {"code": …, "words": …}}`.
  Codes here: `protocol` (update the plugin), `token` (read the file again),
  `role`.
- The engine sends `{"op": "here"}` about once a second. Ignore it; it is how
  the engine notices you have gone.
- Send `{"op": "bye", "ask": n}` when the plugin is destroyed.

The role `plugin` may `set`, `nudge`, `press`, `ramp`, `cancel`, `undo`,
`redo`, `select`, `patch_out` and `patch_in`, and writes only a loadable
patch's params, less the knobs that can cost a frame. It may also `route` and
`unroute` from its own lanes (`control:<prefix>.<n>`) into any param a route
may drive: `modulatable`, of the `part` `patch`, no `alias`. Anything else is refused
in words (`role`, `meta`, `cost`, `outside`, `alias`). R7, never driven
without a token, is the token above.

## 4. What the plugin draws (R1), from events

Read a **snapshot** once after hello, and again when an event says the
patch changed (`patch`, `edited`, `table`, `graph`, `params`) or a `gap`.
Never poll it: the engine refuses a second snapshot within 0.25 s (`busy`).

```json
{"op": "snapshot", "ask": 2}
```

The answer's `snapshot` holds (among the values, routes and graph a
language client uses) what the plugin's window draws:

```json
{
 "seq": 41, "run": "c692c905cf99", "epoch": 7, "deck": "the deck",
 "loaded": {"name": "kinetic/kinetic-tunnel", "dirty": false, "unsaved": false,
            "on_air": true, "status": "patch: kinetic/kinetic-tunnel",
            "warning": "", "said": {"status": 3}},
 "lanes": {
   "lfo": [{"label": "LFO 1", "to": []}, {"label": "LFO 2", "to": []}],
   "host": [{"label": "Hyperspace 1", "to": []},
            {"label": "Hyperspace 2",
             "to": [{"id": "shape.1.bright", "op": "push", "enabled": true}]}]
 },
 "values": {"columns": ["id", "base", "norm", "text", "value", "owner",
                        "owner_words", "writable", "learning"], "rows": [...]}
}
```

- **Patch name, dirty, status line:** `loaded`. `status` is the library's
  last line, `warning` its warning; `said` counts how many times each was
  said, so the same words said again are news again.
- **Lane labels:** `lanes` has every lane scheme the engine's router names,
  each lane's label and the params it is routed to. It is read from the
  deck's live routing table, never a file. A lane is read only by routes,
  and a route is the loaded patch's: a slot's mapping travels with the
  patch, and no row of the meta controller's desk (`meta.desk`) reads a
  lane. The plugin's own lanes are in the `control` scheme (R3, below),
  labelled by their names (`daw.1`); a slot the plugin has not yet fed has
  no lane, so draw it unlabelled.
- **`seq` and `run`:** the event feed's place when the snapshot was built.
  Drop events with `seq` ≤ it.

**The events.** Each is `E` then
`{"run": …, "seq": n, "kind": …, …}`. If `seq` is not your last plus one, or
`run` changed (the engine restarted), you missed some: read a snapshot.
The ones the plugin cares about:

| `kind` | Fields | What to do |
|---|---|---|
| `edited` | `deck`, `name`, `dirty` | the patch was edited (R8): mark the host project dirty if `dirty`, and refresh the held blob (§5) |
| `patch` | `deck`, `name` | a patch loaded or was saved: read a snapshot, refresh the blob |
| `table` | `deck` | routes changed: lane labels may have changed; read a snapshot |
| `graph`, `params` | `deck` | params came or went: read a snapshot and describe again |
| `written` | `by`, `deck`, `ids` | someone wrote these params |
| `client` | `id`, `role`, `here` | a client came or went |
| `gap` | | read a snapshot |

`edited` is said at most once a second while the patch is being edited,
again when a save or an undo makes it clean, and only while a client other
than the panel is connected (so it costs nothing without the plugin). A node
dragged on GRAPH is noticed within about five seconds. The event names the
deck in words; with two decks, compare it to the snapshot's `deck`.

## 5. The patch blob (R6)

The host saves the plugin's state inside the DAW project. The plugin keeps
**the current patch as one opaque blob** and hands it back when the project
reopens.

**Out.** A batch of one command (refresh it on `edited` and `patch`, at
most once a second; keep the last one in memory for `getStateInformation`):

```json
{"op": "batch", "ask": 3,
 "batch": {"client": "daw", "label": "", "commands": [{"verb": "patch_out", "id": ""}]}}
```

```json
{"op": "reply", "ask": 3, "reply": {"ok": true, "deck": "the deck", "epoch": 7, "serial": 567,
 "results": [{"verb": "patch_out", "id": "", "schema": "hyperspace.loadable/28",
              "name": "kinetic/kinetic-tunnel",
              "patch": "{\n \"schema\": \"hyperspace.loadable/28\",\n \"name\": …}",
              "dirty": false, "unsaved": false, "deck": "the deck", "loads": 4}]}}
```

- `patch` is text: exactly what a save of the patch writes to its file.
  Store it as it is (it is valid JSON, but the plugin never needs to parse
  it). Store `schema` beside it if the host's state has room.
- It writes nothing and is no undo step.
- `load` is a number naming the load the patch on the deck came from;
  `patch_in`'s result says it too. The same number is the patch you last
  read, edited or saved since; another is another load, which may be the
  library's file of the same name. An undo across a load puts its number back.
- A patch over 60 KB as a request carries it is refused `bad-value`
  ("patch_out: the patch is N KB as a request carries it; a blob is 60 KB at
  most…"): it could not come back in. Say the words and keep the last blob that fitted.

**In.** When the project reopens (`setStateInformation`), after hello:

```json
{"op": "batch", "ask": 4,
 "batch": {"client": "daw", "label": "", "commands":
   [{"verb": "patch_in", "id": "", "patch": "<the stored text>", "air": true}]}}
```

- It loads as **one undo step** on the patch's side (the deck's stack;
  nothing lands on the meta controller's), labelled `daw: patch_in <name>`,
  so the plugin's own `undo` takes it back:
  `{"verb": "undo", "id": ""}` in a batch of its own.
- **Off air unless `air`.** On a deck that is on air (with one deck, the
  one deck always is) it is refused `refused` unless the command says
  `air: true`. Whether to say `air` is a product decision for the plugin:
  loading a patch onto the deck on air replaces what the room sees.
- **Refused whole, in words, with nothing written:** text that is not a JSON
  object or names no patch (`bad-value`); a blob from a newer build
  ("…was saved by a newer build…: update"); a blob from an older build (it
  names `tools/migrate_library.py`, `refused`); text over 60 KB as
  a request carries it (`bad-value`). Say the words; keep the blob as it is.
- The patch lands under its own name, clean, and **unsaved**: the panel's
  Save is refused and Save As names a file, so a project's copy never writes
  over the library's file of the same name.
- It may not join a batch with other commands, nor a gesture.

## 6. The plugin's window: which description drives which widget

The window is generic (DECISIONS: "The DAW plugin's window is a generic
control surface in JUCE components"). It draws what the engine describes and
knows no particular param. Ask for the params it draws (the lanes' targets,
or a list the person picks) by id:

```json
{"op": "describe", "ask": 5, "ids": ["shape.1.bright", "shape.1.form", "shape.1.points"]}
```

The answer's `describe` maps each id to its record (an id the deck lacks is
left out). Ask again after a `graph` or `params` event.

| Record | JUCE widget | Fields that drive it |
|---|---|---|
| `kind: "continuous"` | `juce::Slider` (rotary when `widget` is `"knob"`, else linear) | `lo`, `hi`, `curve` (`linear`, `log`, `taper`), `taper.at` (norm×100 → value) and `detents` (the value at each step), `steps`, `integer`, `wrap`, `marks` (`polarity`, `origin`, `detent`, `notches`: where the fill starts and the detents), `readout.lo`/`hi`, `widest` (the readout's widest text, for its width) |
| `kind: "toggle"` | `juce::ToggleButton` | `label` |
| `kind: "enum"` | `juce::ComboBox` | `choices` (by name); `choices_live` true: the list can change, so describe again on `params` |
| `kind: "trigger"` | `juce::TextButton` | `label`; send `{"verb": "press", "id": …}` |
| `kind: "text"` | not drawn | text is the panel's alone |
| the status line | `juce::Label` | the snapshot's `loaded` |

Every record also has `label`, `tip` (tooltip), `group`, `node` and
`node_kind` (for grouping on screen), `writable` (false: draw it read-only)
and `modulatable`.

**Values.** Send `set` with `norm` (0–1 along the taper) for a knob, `on`
for a toggle, `choice` (by name) for a choice. Follow a value with the fast
feed:

```json
{"op": "subscribe", "ask": 6, "ids": ["shape.1.bright", "shape.1.form"]}
```

Then the feed socket carries `<topic>{"ids": {"shape.1.bright": {"norm": 0.6,
"value": 1.0, "eff": 0.62, "modulated": true, "owned": false,
"learning": false, "text": "1.00×", "eff_text": "1.05×"}}}`, every watched
id as last read, newest only. Draw `norm` as the knob, `eff` as the moving
ring while `modulated`, `text` as its readout. A drag is a gesture: the
first batch says `"gesture": "<id>", "phase": "begin"`, the moves `perform`,
the release `end`, so the drag is one undo step.

## The host's lanes (R3)

The DAW's automation reaches the engine as **ingest**, a performer's input,
never a command: it feeds a lane, and a route on that lane (the patch's,
made by the plugin's `route`, a Learn on the panel or by hand) makes it a param's performer, as an
OSC lane is. It never writes a base and is never an undo step. The lane
itself is never saved.

- **Where to send.** The `welcome` of a `plugin` (or `performer`) session
  carries `ingest` (the endpoint of a ZeroMQ `PULL`), `ingest_key` (32 hex
  characters, this session's alone), `scheme` (`control`), `prefix` (what
  its lanes are named under), `max_lanes` and
  `clock` (the engine's monotonic clock when it said welcome).
- **What to send.** Open one `PUSH` with `ZMQ_CONFLATE` set, connected to
  `ingest`. Once a host tick (60–120 Hz) send one message: the key's 32
  bytes, then `{"lanes": {"1": [v, at], "2": [v, at], …}}`, every slot the
  plugin has fed, each `v` on 0–1, or null to let the lane go (its rows stop
  acting and their params are back on their bases until its next value), and `at` the time it was read on the
  machine's monotonic clock in seconds (see the clock, below). CONFLATE
  keeps only the newest message unsent, and since each message carries
  every slot, no slot's value is lost. Sending never waits.
- **The lanes.** Each slot `n` is the lane `control:<prefix>.<n>`
  (`control:daw-main.1`), `<prefix>` the welcome's: `<name>-<instance>`.
  A client that says no instance is named by its hello's name, or by its
  session id when another live session holds that name, so its saved routes
  may follow another instance next run. A lane is
  made by its first value, holds its last until the session ends, and feeds
  every deck. An older `at` never replaces a newer one.
- **With a patch.** Send the lanes the patch you hand in should start with as
  `lanes` on the `patch_in` request itself, beside `batch`, in the same form:
  they are read before the patch lands. The ingest socket is another socket,
  and nothing orders the two.
- **The clock.** macOS has monotonic clocks that do and do not count the
  Mac's sleep, so the engine's (Python's `time.monotonic()`) and the
  plugin's may not agree. Compare the welcome's `clock` with your own at
  hello and keep the difference, rather than assuming they match; check it
  again after a sleep.

## 7. What is not on the engine side yet

- **R4, audio from the host** into the engine's analyzers: not built and not
  in this phase.
- **The "Open the panel" button** (plan 104 §3.12, D): needs the panel as its
  own process (Phase 3).
- **Several plugins:** Hyperspace's own say one instance, so one is connected
  at a time, on the deck the panel was on when it said hello; the plugin
  cannot move its deck.
